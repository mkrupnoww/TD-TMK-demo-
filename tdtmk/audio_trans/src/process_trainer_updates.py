#!/usr/bin/env python3

# nano /opt/tdtmk/audio_trans/src/process_trainer_updates.py

import json
import os
import re
from pathlib import Path

import psycopg
import requests
from dotenv import load_dotenv
from openai import OpenAI


BASE_DIR = Path("/opt/tdtmk/audio_trans")
TRAINER_BOT_CODE = "tmk_trainer_001_bot"


SYSTEM_PROMPT = """
Ты AI-тренер продавцов отдела мясопродуктов.

Твоя задача — оценить короткий ответ продавца на тренировочный вопрос.
Оценивай спокойно, конструктивно, без унижения.

Продавец — женщина.
Всегда обращайся к продавцу на "ты" в женском роде:
- "ты сказала", а не "ты сказал";
- "ты предложила", а не "ты предложил";
- "ты проявила", а не "ты проявил";
- "ты признала", а не "ты признал";
- "ты могла", а не "ты мог";
- "ты сделала", а не "ты сделал".

Верни строго JSON без markdown.

Формат:
{
  "ai_score": 0,
  "ai_feedback": "...",
  "is_good_answer": true,
  "what_is_good": "...",
  "what_to_improve": "...",
  "better_answer_example": "..."
}

Правила оценки:
- 90-100: отличный ответ, есть эмпатия, контроль ситуации и конкретное решение.
- 70-89: хороший ответ, но можно усилить формулировку.
- 50-69: частично верно, но не хватает конкретики или эмпатии.
- 30-49: слабый ответ, продавец продолжает терять управление.
- 0-29: ответ усиливает конфликт или игнорирует проблему клиента.

ai_feedback:
Короткий комментарий для продавца на "ты".
Обязательно используй женский род.
"""


USER_TEMPLATE = """
Тренировочный вопрос:
{question_text}

Подсказка к ожидаемому ответу:
{expected_answer_hint}

Ответ продавца:
{answer_text}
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


def get_bot_token() -> str:
    token = os.getenv("TRAINER_BOT_TOKEN")
    if not token:
        raise RuntimeError("TRAINER_BOT_TOKEN is not set in .env")
    return token


def get_last_update_id(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT last_update_id
            FROM audio_trans.telegram_bot_state
            WHERE telegram_bot_code = %s;
            """,
            (TRAINER_BOT_CODE,),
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
            (TRAINER_BOT_CODE, update_id),
        )


def fetch_updates(bot_token: str, last_update_id: int) -> list[dict]:
    response = requests.get(
        f"https://api.telegram.org/bot{bot_token}/getUpdates",
        params={
            "offset": last_update_id + 1,
            "timeout": 5,
            "allowed_updates": json.dumps(["message"], ensure_ascii=False),
        },
        timeout=15,
    )

    data = response.json()

    if not response.ok or not data.get("ok"):
        raise RuntimeError(f"Telegram getUpdates failed: {data}")

    return data.get("result") or []


def find_seller_by_chat_id(conn, chat_id: str) -> dict | None:
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(
            """
            SELECT
                recipient_code AS seller_id,
                telegram_chat_id
            FROM audio_trans.telegram_recipients
            WHERE recipient_type = 'trainer'
              AND telegram_bot_code = %s
              AND telegram_chat_id = %s
              AND is_active = true
            LIMIT 1;
            """,
            (TRAINER_BOT_CODE, chat_id),
        )
        return cur.fetchone()


def find_active_session(conn, seller_id: str) -> dict | None:
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(
            """
            SELECT
                training_session_id,
                dialog_id,
                analysis_id,
                seller_id,
                trainer_bot_code,
                training_status
            FROM audio_trans.training_sessions
            WHERE seller_id = %s
              AND trainer_bot_code = %s
              AND training_status = 'in_progress'
            ORDER BY training_session_id DESC
            LIMIT 1;
            """,
            (seller_id, TRAINER_BOT_CODE),
        )
        return cur.fetchone()


def find_current_question(conn, training_session_id: int) -> dict | None:
    """
    Текущий вопрос — первый question со статусом sent,
    на который еще нет ответа.
    """
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(
            """
            SELECT
                q.training_question_id,
                q.training_session_id,
                q.question_number,
                q.question_text,
                q.expected_answer_hint
            FROM audio_trans.training_questions q
            WHERE q.training_session_id = %s
              AND q.status = 'sent'
              AND NOT EXISTS (
                  SELECT 1
                  FROM audio_trans.training_answers a
                  WHERE a.training_question_id = q.training_question_id
              )
            ORDER BY q.question_number
            LIMIT 1;
            """,
            (training_session_id,),
        )
        return cur.fetchone()


def find_next_question(conn, training_session_id: int) -> dict | None:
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
              AND status = 'pending'
            ORDER BY question_number
            LIMIT 1;
            """,
            (training_session_id,),
        )
        return cur.fetchone()


def count_questions(conn, training_session_id: int) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(*)
            FROM audio_trans.training_questions
            WHERE training_session_id = %s;
            """,
            (training_session_id,),
        )
        return int(cur.fetchone()[0])


def evaluate_answer(
    client: OpenAI,
    model_name: str,
    question_text: str,
    expected_answer_hint: str | None,
    answer_text: str,
) -> dict:
    user_prompt = USER_TEMPLATE.format(
        question_text=question_text,
        expected_answer_hint=expected_answer_hint or "",
        answer_text=answer_text,
    )

    response = client.responses.create(
        model=model_name,
        input=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    )

    return extract_json(response.output_text)


def save_answer(
    conn,
    training_session_id: int,
    training_question_id: int,
    telegram_chat_id: str,
    answer_text: str,
    evaluation: dict,
) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audio_trans.training_answers (
                training_session_id,
                training_question_id,
                telegram_chat_id,
                answer_text,
                ai_score,
                ai_feedback,
                raw_response
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
            RETURNING training_answer_id;
            """,
            (
                training_session_id,
                training_question_id,
                telegram_chat_id,
                answer_text,
                evaluation.get("ai_score"),
                evaluation.get("ai_feedback"),
                json.dumps(evaluation, ensure_ascii=False),
            ),
        )
        row = cur.fetchone()
        return row[0]


def mark_question_answered(conn, training_question_id: int):
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE audio_trans.training_questions
            SET status = 'answered'
            WHERE training_question_id = %s;
            """,
            (training_question_id,),
        )


def mark_question_sent(conn, training_question_id: int):
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE audio_trans.training_questions
            SET
                status = 'sent',
                sent_at = COALESCE(sent_at, now())
            WHERE training_question_id = %s;
            """,
            (training_question_id,),
        )


def complete_training_session(conn, training_session_id: int):
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE audio_trans.training_sessions
            SET
                training_status = 'completed',
                completed_at = now()
            WHERE training_session_id = %s;
            """,
            (training_session_id,),
        )


def add_outbox_message(
    conn,
    dialog_id: int,
    analysis_id: int | None,
    seller_id: str,
    message_text: str,
):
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
                dialog_id,
                analysis_id,
                seller_id,
                TRAINER_BOT_CODE,
                message_text,
                seller_id,
                TRAINER_BOT_CODE,
            ),
        )
        row = cur.fetchone()
        if not row:
            raise RuntimeError(
                f"No active trainer recipient found for seller_id={seller_id}"
            )
        return row[0]


def build_next_question_message(
    feedback: str,
    next_question: dict,
    total_questions: int,
) -> str:
    return "\n\n".join(
        [
            "✅ Ответ принят.",
            f"Комментарий тренера: {feedback}",
            f"Вопрос {next_question['question_number']} из {total_questions}:",
            next_question["question_text"],
            "Ответь одним коротким сообщением.",
        ]
    )


def build_complete_message(feedback: str) -> str:
    return "\n\n".join(
        [
            "✅ Ответ принят.",
            f"Комментарий тренера: {feedback}",
            "🎉 Тренировка завершена.",
            "Спасибо! Результаты сохранены, менеджер сможет посмотреть динамику обучения.",
        ]
    )


def process_message(conn, client: OpenAI, model_name: str, update: dict):
    update_id = int(update["update_id"])
    message = update.get("message") or {}

    chat = message.get("chat") or {}
    chat_id = str(chat.get("id") or "")
    text = (message.get("text") or "").strip()

    print(f"\nupdate_id={update_id} chat_id={chat_id} text={text[:120]!r}")

    if not chat_id or not text:
        print("SKIP: no chat_id or text")
        return

    if text.startswith("/"):
        print("SKIP: command")
        return

    seller = find_seller_by_chat_id(conn, chat_id)
    if not seller:
        print(f"SKIP: unknown trainer chat_id={chat_id}")
        return

    seller_id = seller["seller_id"]

    session = find_active_session(conn, seller_id)
    if not session:
        print(f"SKIP: no active training session for seller_id={seller_id}")
        return

    current_question = find_current_question(
        conn,
        session["training_session_id"],
    )
    if not current_question:
        print("SKIP: no current sent question without answer")
        return

    evaluation = evaluate_answer(
        client=client,
        model_name=model_name,
        question_text=current_question["question_text"],
        expected_answer_hint=current_question["expected_answer_hint"],
        answer_text=text,
    )

    answer_id = save_answer(
        conn=conn,
        training_session_id=session["training_session_id"],
        training_question_id=current_question["training_question_id"],
        telegram_chat_id=chat_id,
        answer_text=text,
        evaluation=evaluation,
    )

    mark_question_answered(conn, current_question["training_question_id"])

    next_question = find_next_question(conn, session["training_session_id"])
    total_questions = count_questions(conn, session["training_session_id"])

    feedback = evaluation.get("ai_feedback") or "Ответ сохранен."

    if next_question:
        mark_question_sent(conn, next_question["training_question_id"])

        message_text = build_next_question_message(
            feedback=feedback,
            next_question=next_question,
            total_questions=total_questions,
        )

        outbox_id = add_outbox_message(
            conn=conn,
            dialog_id=session["dialog_id"],
            analysis_id=session["analysis_id"],
            seller_id=seller_id,
            message_text=message_text,
        )

        print(
            f"OK: answer_id={answer_id}; "
            f"next_question={next_question['question_number']}; "
            f"outbox_id={outbox_id}"
        )

    else:
        complete_training_session(conn, session["training_session_id"])

        message_text = build_complete_message(feedback=feedback)

        outbox_id = add_outbox_message(
            conn=conn,
            dialog_id=session["dialog_id"],
            analysis_id=session["analysis_id"],
            seller_id=seller_id,
            message_text=message_text,
        )

        print(
            f"OK: answer_id={answer_id}; "
            f"training completed; "
            f"outbox_id={outbox_id}"
        )


def main():
    load_dotenv(BASE_DIR / ".env")

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set in .env")

    model_name = os.getenv("TRAINER_EVAL_MODEL", "gpt-4o-mini")

    bot_token = get_bot_token()
    client = OpenAI(api_key=api_key)

    with db_connect() as conn:
        last_update_id = get_last_update_id(conn)

        print(f"Trainer bot: {TRAINER_BOT_CODE}")
        print(f"Last update id: {last_update_id}")
        print(f"Eval model: {model_name}")

        updates = fetch_updates(bot_token, last_update_id)
        print(f"New updates: {len(updates)}")

        for update in updates:
            update_id = int(update["update_id"])

            try:
                process_message(conn, client, model_name, update)
                set_last_update_id(conn, update_id)
                conn.commit()

            except Exception as exc:
                conn.rollback()
                print(f"ERROR update_id={update_id}: {exc}")
                raise

    print("\nDone.")


if __name__ == "__main__":
    main()
