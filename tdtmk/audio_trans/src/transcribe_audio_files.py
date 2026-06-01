#!/usr/bin/env python3

# nano /opt/tdtmk/audio_trans/src/transcribe_audio_files.py

import json
import os
import subprocess
from pathlib import Path
from decimal import Decimal

import psycopg
from dotenv import load_dotenv
from openai import OpenAI


BASE_DIR = Path("/opt/tdtmk/audio_trans")
AUDIO_DIR = BASE_DIR / "audio"
TRANSCRIPTS_DIR = BASE_DIR / "transcripts"

SCENARIOS = {
    "v1.mp3": {
        "scenario_code": "v1_positive_fast_sale",
        "scenario_title": "Сверхоптимистичный и позитивный диалог: быстрая продажа",
        "scenario_type": "positive_fast_sale",
    },
    "v2.mp3": {
        "scenario_code": "v2_hard_negative_conflict",
        "scenario_title": "Жесткий негативный конфликт: клиент недоволен",
        "scenario_type": "hard_negative_conflict",
    },
    "v3.mp3": {
        "scenario_code": "v3_passive_aggressive_dry",
        "scenario_title": "Скрытый пассивно-агрессивный сухой диалог",
        "scenario_type": "passive_aggressive_dry",
    },
}


def get_audio_duration_seconds(path: Path) -> Decimal | None:
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]

    try:
        result = subprocess.run(
            cmd,
            check=True,
            capture_output=True,
            text=True,
        )
        value = result.stdout.strip()
        if not value:
            return None
        return Decimal(value).quantize(Decimal("0.001"))
    except Exception as exc:
        print(f"WARNING: cannot read duration for {path}: {exc}")
        return None


def db_connect():
    return psycopg.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "db_tdtmk"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
    )


def upsert_dialog(conn, file_path: Path, meta: dict, duration: Decimal | None) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audio_trans.dialogs (
                scenario_code,
                scenario_title,
                scenario_type,
                seller_id,
                buyer_id,
                source_file_name,
                source_file_path,
                audio_duration_seconds
            )
            VALUES (
                %(scenario_code)s,
                %(scenario_title)s,
                %(scenario_type)s,
                'seller_001',
                'buyer_001',
                %(source_file_name)s,
                %(source_file_path)s,
                %(audio_duration_seconds)s
            )
            ON CONFLICT (scenario_code)
            DO UPDATE SET
                scenario_title = EXCLUDED.scenario_title,
                scenario_type = EXCLUDED.scenario_type,
                source_file_name = EXCLUDED.source_file_name,
                source_file_path = EXCLUDED.source_file_path,
                audio_duration_seconds = EXCLUDED.audio_duration_seconds
            RETURNING dialog_id;
            """,
            {
                **meta,
                "source_file_name": file_path.name,
                "source_file_path": str(file_path),
                "audio_duration_seconds": duration,
            },
        )
        row = cur.fetchone()
        return row[0]


def save_transcript(
    conn,
    dialog_id: int,
    model_name: str,
    transcript_text: str,
    raw_response: dict,
    transcript_file_path: Path,
) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audio_trans.dialog_transcripts (
                dialog_id,
                model_name,
                language_code,
                transcript_text,
                raw_response,
                transcript_file_path
            )
            VALUES (%s, %s, 'ru', %s, %s::jsonb, %s)
            RETURNING transcript_id;
            """,
            (
                dialog_id,
                model_name,
                transcript_text,
                json.dumps(raw_response, ensure_ascii=False),
                str(transcript_file_path),
            ),
        )
        row = cur.fetchone()
        return row[0]


def transcribe_file(client: OpenAI, file_path: Path, model_name: str):
    with file_path.open("rb") as audio_file:
        response = client.audio.transcriptions.create(
            model=model_name,
            file=audio_file,
            language="ru",
            response_format="json",
        )

    if hasattr(response, "model_dump"):
        raw = response.model_dump()
    elif isinstance(response, dict):
        raw = response
    else:
        raw = {"text": str(response)}

    text = raw.get("text") or ""
    return text.strip(), raw


def main():
    load_dotenv(BASE_DIR / ".env")

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set in .env")

    model_name = os.getenv("TRANSCRIBE_MODEL", "gpt-4o-mini-transcribe")

    TRANSCRIPTS_DIR.mkdir(parents=True, exist_ok=True)

    client = OpenAI(api_key=api_key)

    files = sorted(AUDIO_DIR.glob("*.mp3"))
    if not files:
        raise RuntimeError(f"No mp3 files found in {AUDIO_DIR}")

    print(f"Found audio files: {len(files)}")
    print(f"Transcription model: {model_name}")

    with db_connect() as conn:
        for file_path in files:
            meta = SCENARIOS.get(file_path.name)
            if not meta:
                print(f"SKIP: no scenario metadata for {file_path.name}")
                continue

            print(f"\n=== {file_path.name} ===")

            duration = get_audio_duration_seconds(file_path)
            print(f"duration_seconds: {duration}")

            dialog_id = upsert_dialog(conn, file_path, meta, duration)
            print(f"dialog_id: {dialog_id}")

            transcript_text, raw_response = transcribe_file(client, file_path, model_name)
            print(f"transcript chars: {len(transcript_text)}")

            out_json = TRANSCRIPTS_DIR / f"{file_path.stem}_transcript.json"
            out_txt = TRANSCRIPTS_DIR / f"{file_path.stem}_transcript.txt"

            out_json.write_text(
                json.dumps(raw_response, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            out_txt.write_text(transcript_text + "\n", encoding="utf-8")

            transcript_id = save_transcript(
                conn=conn,
                dialog_id=dialog_id,
                model_name=model_name,
                transcript_text=transcript_text,
                raw_response=raw_response,
                transcript_file_path=out_json,
            )

            conn.commit()

            print(f"transcript_id: {transcript_id}")
            print(f"saved: {out_txt}")
            print(transcript_text[:500])

    print("\nDone.")


if __name__ == "__main__":
    main()

# chmod +x src/transcribe_audio_files.py