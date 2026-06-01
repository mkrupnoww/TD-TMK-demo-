#!/usr/bin/env python3

# nano /opt/tdtmk/audio_trans/src/analyze_dialogs.py

import json
import os
import re
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from openai import OpenAI


BASE_DIR = Path("/opt/tdtmk/audio_trans")
OUT_DIR = BASE_DIR / "transcripts" / "analysis"


SYSTEM_PROMPT = """
Ты AI-агент: бизнес-тренер по продажам для продавцов отдела мясопродуктов.

Твоя задача — анализировать короткий диалог продавца и покупателя.
Фокусируйся НЕ на клиенте, а на действиях продавца.

Особенно важно найти:
- ошибки продавца;
- потерю управления продажей;
- потерю доверия клиента;
- слабую работу с возражением;
- сухость, давление, обесценивание клиента;
- missed opportunity: где продавец мог сделать допродажу или лучше выявить потребность;
- сигналы клиента: сомнение, раздражение, закрытие, готовность купить.

Верни строго JSON без markdown.

Формат:
{
  "analysis_type": "sales_coach_analysis",
  "risk_level": "low | medium | high",
  "seller_score": 0,
  "customer_signal": "...",
  "seller_error_summary": "...",
  "recommendation_to_seller": "...",
  "recommendation_to_manager": "...",
  "analysis_profile": "...",
  "key_moments": [
    {
      "turn_number": 1,
      "speaker_role": "seller",
      "problem": "...",
      "why_it_matters": "...",
      "better_phrase": "..."
    }
  ],
  "training_questions": [
    {
      "question": "...",
      "expected_answer_hint": "..."
    }
  ]
}

Правила оценки seller_score:
- 90-100: отличная продажа, продавец управляет диалогом и доверием.
- 70-89: хорошая продажа, есть небольшие зоны роста.
- 50-69: средне, продавец частично теряет управление.
- 30-49: плохо, заметные ошибки, риск потери клиента.
- 0-29: критично, конфликт усилен действиями продавца.

risk_level:
- low: продажа успешная, доверие сохранено.
- medium: есть риск потери продажи или снижения лояльности.
- high: конфликт, потеря доверия, риск жалобы или ухода клиента.

recommendation_to_seller:
Короткий, конкретный разбор для Telegram-бота продавца.
Пиши на "ты", спокойно и конструктивно. Без унижения.

recommendation_to_manager:
Короткая управленческая сводка для менеджера.
Должна содержать оценку ситуации и управленческое предложение.

analysis_profile:
Краткое семантическое описание ситуации для будущего embedding-поиска похожих ошибок.
Пиши 4-6 предложений.
"""


USER_TEMPLATE = """
Сценарий: {scenario_type}
Название: {scenario_title}

Реплики диалога:
{dialog_text}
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


def fetch_dialogs(conn):
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(
            """
            SELECT
                dialog_id,
                scenario_code,
                scenario_title,
                scenario_type
            FROM audio_trans.dialogs
            ORDER BY dialog_id;
            """
        )
        return cur.fetchall()


def fetch_turns(conn, dialog_id: int):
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
        return cur.fetchall()


def build_dialog_text(turns) -> str:
    lines = []

    for turn in turns:
        speaker_label = turn["speaker_label"] or turn["speaker_role"]
        emotion_label = turn["emotion_label"] or "без эмоции"
        text = turn["text"]

        lines.append(
            f'{turn["turn_number"]}. {speaker_label} '
            f'({turn["speaker_role"]}, {emotion_label}): {text}'
        )

    return "\n".join(lines)


def analyze_one(client: OpenAI, model_name: str, dialog: dict, dialog_text: str) -> dict:
    user_prompt = USER_TEMPLATE.format(
        scenario_type=dialog["scenario_type"],
        scenario_title=dialog["scenario_title"],
        dialog_text=dialog_text,
    )

    response = client.responses.create(
        model=model_name,
        input=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    )

    return extract_json(response.output_text)


def save_analysis(conn, dialog_id: int, data: dict):
    with conn.cursor() as cur:
        cur.execute(
            """
            DELETE FROM audio_trans.dialog_analysis
            WHERE dialog_id = %s
              AND analysis_type = %s;
            """,
            (
                dialog_id,
                data.get("analysis_type", "sales_coach_analysis"),
            ),
        )

        cur.execute(
            """
            INSERT INTO audio_trans.dialog_analysis (
                dialog_id,
                analysis_type,
                risk_level,
                seller_score,
                customer_signal,
                seller_error_summary,
                recommendation_to_seller,
                recommendation_to_manager,
                raw_response
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
            RETURNING analysis_id;
            """,
            (
                dialog_id,
                data.get("analysis_type", "sales_coach_analysis"),
                data.get("risk_level"),
                data.get("seller_score"),
                data.get("customer_signal"),
                data.get("seller_error_summary"),
                data.get("recommendation_to_seller"),
                data.get("recommendation_to_manager"),
                json.dumps(data, ensure_ascii=False),
            ),
        )

        row = cur.fetchone()
        return row[0]


def main():
    load_dotenv(BASE_DIR / ".env")

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set in .env")

    model_name = os.getenv("ANALYSIS_MODEL", "gpt-4o-mini")

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    client = OpenAI(api_key=api_key)

    with db_connect() as conn:
        dialogs = fetch_dialogs(conn)

        print(f"Found dialogs: {len(dialogs)}")
        print(f"Analysis model: {model_name}")

        for dialog in dialogs:
            dialog_id = dialog["dialog_id"]
            scenario_code = dialog["scenario_code"]

            print(f"\n=== dialog_id={dialog_id} {scenario_code} ===")

            turns = fetch_turns(conn, dialog_id)
            if not turns:
                print("SKIP: no turns")
                continue

            dialog_text = build_dialog_text(turns)
            data = analyze_one(client, model_name, dialog, dialog_text)

            out_path = OUT_DIR / f"{scenario_code}_analysis.json"
            out_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            analysis_id = save_analysis(conn, dialog_id, data)
            conn.commit()

            print(f"analysis_id: {analysis_id}")
            print(f"risk_level: {data.get('risk_level')}")
            print(f"seller_score: {data.get('seller_score')}")
            print(f"saved: {out_path}")

    print("\nDone.")


if __name__ == "__main__":
    main()
