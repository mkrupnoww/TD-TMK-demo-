#!/usr/bin/env python3

# nano /opt/tdtmk/audio_trans/src/structure_transcripts.py


import json
import os
import re
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from openai import OpenAI


BASE_DIR = Path("/opt/tdtmk/audio_trans")
OUT_DIR = BASE_DIR / "transcripts" / "structured"


SYSTEM_PROMPT = """
Ты размечаешь транскрипт короткого диалога в магазине мясопродуктов.

Нужно восстановить реплики двух участников:
- seller: продавец, женский голос
- buyer: покупатель, мужской голос

Верни строго JSON без markdown.
Формат:
{
  "turns": [
    {
      "turn_number": 1,
      "speaker_role": "seller",
      "speaker_label": "ПРОДАВЕЦ",
      "emotion_label": "нейтрально",
      "text": "..."
    }
  ]
}

Правила:
- Не добавляй фактов, которых нет в транскрипте.
- Не переписывай смысл реплик.
- Разделяй текст на короткие естественные реплики.
- Если реплика явно вопрос продавца о товаре, это seller.
- Если реплика содержит потребность, жалобу, сомнение или решение купить, это buyer.
- emotion_label короткий: позитивно, нейтрально, раздраженно, сухо, сомневается, конфликтно, доброжелательно.
- text должен быть без кавычек вокруг всей фразы.
"""


USER_TEMPLATE = """
Сценарий: {scenario_type}
Название: {scenario_title}

Транскрипт:
{transcript_text}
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


def fetch_transcripts(conn):
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(
            """
            SELECT
                d.dialog_id,
                d.scenario_code,
                d.scenario_title,
                d.scenario_type,
                t.transcript_id,
                t.transcript_text
            FROM audio_trans.dialogs d
            JOIN LATERAL (
                SELECT transcript_id, transcript_text
                FROM audio_trans.dialog_transcripts
                WHERE dialog_id = d.dialog_id
                ORDER BY transcript_id DESC
                LIMIT 1
            ) t ON true
            ORDER BY d.dialog_id;
            """
        )
        return cur.fetchall()


def save_turns(conn, dialog_id: int, turns: list[dict]):
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM audio_trans.dialog_turns WHERE dialog_id = %s;",
            (dialog_id,),
        )

        for i, turn in enumerate(turns, start=1):
            turn_number = int(turn.get("turn_number") or i)
            speaker_role = str(turn.get("speaker_role") or "").strip().lower()
            speaker_label = str(turn.get("speaker_label") or "").strip()
            emotion_label = str(turn.get("emotion_label") or "").strip()
            text = str(turn.get("text") or "").strip()

            if speaker_role not in ("seller", "buyer"):
                raise ValueError(f"Bad speaker_role={speaker_role!r} in dialog_id={dialog_id}")

            if not text:
                continue

            cur.execute(
                """
                INSERT INTO audio_trans.dialog_turns (
                    dialog_id,
                    turn_number,
                    speaker_role,
                    speaker_label,
                    emotion_label,
                    text
                )
                VALUES (%s, %s, %s, %s, %s, %s);
                """,
                (
                    dialog_id,
                    turn_number,
                    speaker_role,
                    speaker_label,
                    emotion_label,
                    text,
                ),
            )


def structure_one(client: OpenAI, model_name: str, row: dict) -> dict:
    user_prompt = USER_TEMPLATE.format(
        scenario_type=row["scenario_type"],
        scenario_title=row["scenario_title"],
        transcript_text=row["transcript_text"],
    )

    response = client.responses.create(
        model=model_name,
        input=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    )

    raw_text = response.output_text
    return extract_json(raw_text)


def main():
    load_dotenv(BASE_DIR / ".env")

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set in .env")

    model_name = os.getenv("STRUCTURE_MODEL", "gpt-4o-mini")

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    client = OpenAI(api_key=api_key)

    with db_connect() as conn:
        rows = fetch_transcripts(conn)
        print(f"Found transcripts: {len(rows)}")
        print(f"Structure model: {model_name}")

        for row in rows:
            print(f"\n=== dialog_id={row['dialog_id']} {row['scenario_code']} ===")

            data = structure_one(client, model_name, row)
            turns = data.get("turns") or []

            if not turns:
                raise RuntimeError(f"No turns returned for dialog_id={row['dialog_id']}")

            out_path = OUT_DIR / f"{row['scenario_code']}_turns.json"
            out_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            save_turns(conn, row["dialog_id"], turns)
            conn.commit()

            print(f"turns saved: {len(turns)}")
            print(f"json saved: {out_path}")

    print("\nDone.")


if __name__ == "__main__":
    main()

# chmod +x src/structure_transcripts.py
