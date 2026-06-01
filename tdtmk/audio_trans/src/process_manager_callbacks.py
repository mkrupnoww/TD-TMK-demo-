#!/usr/bin/env python3

# nano /opt/tdtmk/audio_trans/src/process_manager_callbacks.py

import json
import os
import re
from pathlib import Path

import psycopg
import requests
from dotenv import load_dotenv
from openai import OpenAI


BASE_DIR = Path("/opt/tdtmk/audio_trans")

MANAGER_BOT_CODE = "tmk_manager_001_bot"
TRAINER_BOT_CODE = "tmk_trainer_001_bot"


SYSTEM_PROMPT = """
Ты AI-агент: тренер продавцов отдела мясопродуктов.

Твоя задача — создать короткую индивидуальную тренировку на 3 вопроса
по результатам анализа проблемного диалога продавца с покупателем.

Продавец — женщина. Все формулировки обратной связи и обращений должны учитывать женский род:
"ты сказала", "ты предложила", "ты могла", "ты признала".

Верни строго JSON без markdown.

Формат:
{
  "training_goal": "...",
  "questions": [
    {
      "question_number": 1,
      "question_text": "...",
      "expected_answer_hint": "...",
      "source_turn_number": 1
    }
  ]
}

Требования:
- Ровно 3 вопроса.
- Вопросы должны быть разными по смыслу.
- Не повторяй один и тот же навык в разных вопросах.
- Вопрос 1: первая правильная фраза продавца при жалобе клиента.
- Вопрос 2: управляемый следующий шаг без спора и обвинения клиента.
- Вопрос 3: замена конкретной плохой фразы продавца на хорошую.
- Вопросы должны быть короткими и удобными для ответа в Telegram.
- expected_answer_hint должен объяснять, каким должен быть хороший ответ.
- Не проси повторно выяснять то, что уже известно из диалога.
"""


USER_TEMPLATE = """
Сценарий: {scenario_code}
Продавец: {seller_id}
Пол продавца: {seller_gender}

Оценка продавца: {seller_score}/100
Риск: {risk_level}

Краткий вывод AI-анализа:
{seller_error_summary}

Сигнал клиента:
{customer_signal}

Рекомендация продавцу:
{recommendation_to_seller}

Ключевые моменты:
{key_moments_json}

Реплики диалога:
{dialog_turns}
"""


def db_connect():
    return psycopg.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "db_tdtmk"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
    )


def extract_json(text: str) -> dict:
    text = text.strip()

    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text, flags=re.IGNORECASE).strip()
        text = re.sub(r"```$", "", text).strip()

    start = text.find("{")
    end = text.rfind("}")

    if start == -1 or end == -1 or end <= start:
        raise ValueError(f"Cannot find JSON object in response: {text[:500]}")

    return json.loads(text[start:end + 1])


def get_manager_bot_token() -> str:
    token = os.getenv("MANAGER_BOT_TOKEN")
    if not token:
        raise RuntimeError("MANAGER_BOT_TOKEN is not set in .env")
    return token


def get_last_update_id(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT last_update_id
            FROM audio_trans.telegram_bot_state
            WHERE telegram_bot_code = %s;
            """,
            (MANAGER_BOT_CODE,),
        )
        row = cur.fetchone()
        return int(row[0]) if row and row[0] is not None else 0


def set_last_update_id(conn, update_id: int):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audio_trans.telegram_bot_state (
                telegram_bot_code,
                last_update_id,
                updated_at
            )
            VALUES (%s, %s, now())
            ON CONFLICT (telegram_bot_code)
            DO UPDATE SET
                last_update_id = EXCLUDED.last_update_id,
                updated_at = now();
            """,
            (MANAGER_BOT_CODE, update_id),
        )


def fetch_updates(bot_token: str, last_update_id: int) -> list[dict]:
    response = requests.get(
        f"https://api.telegram.org/bot{bot_token}/getUpdates",
        params={
            "offset": last_update_id + 1,
            "timeout": 5,
            "allowed_updates": json.dumps(["callback_query"], ensure_ascii=False),
        },
        timeout=15,
    )

    data = response.json()

    if not response.ok or not data.get("ok"):
        raise RuntimeError(f"Telegram getUpdates failed: {data}")

    return data.get("result") or []


def answer_callback(bot_token: str, callback_query_id: str, text: str):
    """
    Telegram callback_query нужно подтверждать быстро.
    Если callback уже устарел, не валим весь процесс:
    тренировку все равно можно создать и отправить продавцу.
    """
    response = requests.post(
        f"https://api.telegram.org/bot{bot_token}/answerCallbackQuery",
        json={
            "callback_query_id": callback_query_id,
            "text": text,
            "show_alert": False,
        },
        timeout=15,
    )

    try:
        data = response.json()
    except Exception:
        data = {
            "ok": False,
            "description": response.text,
        }

    if not response.ok or not data.get("ok"):
        print(f"WARNING: answerCallbackQuery failed but ignored: {data}")
        return

    print("Callback answered OK")


def parse_callback_data(data: str) -> dict:
    """
    Ожидаем:
    start_training:dialog_id=3:seller_id=seller_001
    """
    parts = data.split(":")
    action = parts[0]

    result = {"action": action}

    for part in parts[1:]:
        if "=" in part:
            key, value = part.split("=", 1)
            result[key] = value

    return result


def fetch_training_context(conn, dialog_id: int, seller_id: str) -> dict:
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(
            """
            SELECT
                d.dialog_id,
                d.scenario_code,
                d.scenario_title,
                d.scenario_type,
                d.seller_id,
                coalesce(s.seller_gender, 'unknown') AS seller_gender,
                a.analysis_id,
                a.risk_level,
                a.seller_score,
                a.customer_signal,
                a.seller_error_summary,
                a.recommendation_to_seller,
                a.raw_response
            FROM audio_trans.dialogs d
            JOIN audio_trans.dialog_analysis a
                ON a.dialog_id = d.dialog_id
            LEFT JOIN audio_trans.sellers s
                ON s.seller_id = d.seller_id
            WHERE d.dialog_id = %s
              AND d.seller_id = %s
              AND a.analysis_type = 'sales_coach_analysis'
            ORDER BY a.analysis_id DESC
            LIMIT 1;
            """,
            (dialog_id, seller_id),
        )
        row = cur.fetchone()

    if not row:
        raise RuntimeError(
            f"No analysis found for dialog_id={dialog_id}, seller_id={seller_id}"
        )

    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(
            """
            SELECT
                turn_number,
                speaker_role,
                speaker_label,
                emotion_label,
                text
            FROM audio_trans.dialog_turns
            WHERE dialog_id = %s
            ORDER BY turn_number;
            """,
            (dialog_id,),
        )
        turns = cur.fetchall()

    dialog_turns = "\n".join(
        [
            f"{t['turn_number']}. {t['speaker_label']} "
            f"({t['speaker_role']}, {t['emotion_label']}): {t['text']}"
            for t in turns
        ]
    )

    raw = row["raw_response"] or {}
    key_moments = raw.get("key_moments") or []

    result = dict(row)
    result["dialog_turns"] = dialog_turns
    result["key_moments_json"] = json.dumps(
        key_moments,
        ensure_ascii=False,
        indent=2,
    )
    return result


def generate_training_questions(client: OpenAI, model_name: str, ctx: dict) -> dict:
    user_prompt = USER_TEMPLATE.format(
        scenario_code=ctx["scenario_code"],
        seller_id=ctx["seller_id"],
        seller_gender=ctx["seller_gender"],
        seller_score=ctx["seller_score"],
        risk_level=ctx["risk_level"],
        seller_error_summary=ctx["seller_error_summary"] or "",
        customer_signal=ctx["customer_signal"] or "",
        recommendation_to_seller=ctx["recommendation_to_seller"] or "",
        key_moments_json=ctx["key_moments_json"],
        dialog_turns=ctx["dialog_turns"],
    )

    response = client.responses.create(
        model=model_name,
        input=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    )

    data = extract_json(response.output_text)

    questions = data.get("questions") or []
    if len(questions) != 3:
        raise RuntimeError(f"Expected exactly 3 questions, got {len(questions)}")

    return data


def create_training_session(conn, ctx: dict, training_data: dict) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audio_trans.training_sessions (
                dialog_id,
                analysis_id,
                seller_id,
                trainer_bot_code,
                training_status,
                training_goal,
                risk_level,
                seller_score,
                started_at
            )
            VALUES (%s, %s, %s, %s, 'in_progress', %s, %s, %s, now())
            RETURNING training_session_id;
            """,
            (
                ctx["dialog_id"],
                ctx["analysis_id"],
                ctx["seller_id"],
                TRAINER_BOT_CODE,
                training_data.get("training_goal"),
                ctx["risk_level"],
                ctx["seller_score"],
            ),
        )
        training_session_id = cur.fetchone()[0]

        for i, q in enumerate(training_data["questions"], start=1):
            cur.execute(
                """
                INSERT INTO audio_trans.training_questions (
                    training_session_id,
                    question_number,
                    question_text,
                    expected_answer_hint,
                    source_turn_number,
                    status
                )
                VALUES (%s, %s, %s, %s, %s, 'pending');
                """,
                (
                    training_session_id,
                    int(q.get("question_number") or i),
                    q["question_text"],
                    q.get("expected_answer_hint"),
                    q.get("source_turn_number"),
                ),
            )

    return training_session_id


def fetch_question(conn, training_session_id: int, question_number: int) -> dict:
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(
            """
            SELECT
                training_question_id,
                training_session_id,
                question_number,
                question_text,
                expected_answer_hint
            FROM audio_trans.training_questions
            WHERE training_session_id = %s
              AND question_number = %s;
            """,
            (training_session_id, question_number),
        )
        row = cur.fetchone()

    if not row:
        raise RuntimeError(
            f"No question_number={question_number} for session={training_session_id}"
        )

    return row


def mark_question_sent(conn, training_question_id: int):
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE audio_trans.training_questions
            SET
                status = 'sent',
                sent_at = now()
            WHERE training_question_id = %s;
            """,
            (training_question_id,),
        )


def enqueue_first_question(conn, ctx: dict, training_session_id: int, q1: dict) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audio_trans.telegram_outbox (
                dialog_id,
                analysis_id,
                recipient_type,
                recipient_code,
                telegram_bot_code,
                telegram_chat_id,
                message_text,
                status
            )
            SELECT
                %s,
                %s,
                'trainer',
                %s,
                %s,
                r.telegram_chat_id,
                %s,
                'pending'
            FROM audio_trans.telegram_recipients r
            WHERE r.recipient_type = 'trainer'
              AND r.recipient_code = %s
              AND r.telegram_bot_code = %s
              AND r.is_active = true
            RETURNING message_id;
            """,
            (
                ctx["dialog_id"],
                ctx["analysis_id"],
                ctx["seller_id"],
                TRAINER_BOT_CODE,
                "\n\n".join(
                    [
                        "🎓 Тренер 001 — короткая тренировка",
                        f"Тема: {ctx['scenario_code']}",
                        f"Цель: {ctx.get('training_goal', '')}",
                        "Вопрос 1 из 3:",
                        q1["question_text"],
                        "Ответь одним коротким сообщением.",
                    ]
                ),
                ctx["seller_id"],
                TRAINER_BOT_CODE,
            ),
        )
        row = cur.fetchone()

    if not row:
        raise RuntimeError(f"No trainer recipient for seller_id={ctx['seller_id']}")

    return row[0]


def process_callback(conn, client: OpenAI, model_name: str, bot_token: str, update: dict):
    update_id = int(update["update_id"])
    callback = update.get("callback_query") or {}

    callback_id = callback.get("id")
    data = callback.get("data") or ""

    print(f"\nupdate_id={update_id} callback_data={data!r}")

    parsed = parse_callback_data(data)

    if parsed.get("action") != "start_training":
        print("SKIP: unknown action")
        return

    dialog_id = int(parsed["dialog_id"])
    seller_id = parsed["seller_id"]

    ctx = fetch_training_context(conn, dialog_id, seller_id)

    training_data = generate_training_questions(
        client=client,
        model_name=model_name,
        ctx=ctx,
    )

    ctx["training_goal"] = training_data.get("training_goal")

    training_session_id = create_training_session(conn, ctx, training_data)

    q1 = fetch_question(conn, training_session_id, 1)
    mark_question_sent(conn, q1["training_question_id"])

    outbox_id = enqueue_first_question(
        conn=conn,
        ctx=ctx,
        training_session_id=training_session_id,
        q1=q1,
    )

    answer_callback(
        bot_token=bot_token,
        callback_query_id=callback_id,
        text="Тренировка назначена",
    )

    print(
        f"OK: training_session_id={training_session_id}; "
        f"outbox_id={outbox_id}"
    )


def main():
    load_dotenv(BASE_DIR / ".env")

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set in .env")

    model_name = os.getenv("TRAINING_GENERATOR_MODEL", "gpt-4o-mini")

    bot_token = get_manager_bot_token()
    client = OpenAI(api_key=api_key)

    with db_connect() as conn:
        last_update_id = get_last_update_id(conn)

        print(f"Manager bot: {MANAGER_BOT_CODE}")
        print(f"Last update id: {last_update_id}")
        print(f"Training generator model: {model_name}")

        updates = fetch_updates(bot_token, last_update_id)
        print(f"New updates: {len(updates)}")

        for update in updates:
            update_id = int(update["update_id"])

            try:
                process_callback(conn, client, model_name, bot_token, update)
                set_last_update_id(conn, update_id)
                conn.commit()

            except Exception as exc:
                conn.rollback()
                print(f"ERROR update_id={update_id}: {exc}")
                raise

    print("\nDone.")


if __name__ == "__main__":
    main()
