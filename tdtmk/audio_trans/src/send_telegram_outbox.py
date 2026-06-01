#!/usr/bin/env python3

# nano /opt/tdtmk/audio_trans/src/send_telegram_outbox.py

import os
import time
from pathlib import Path

import psycopg
import requests
from dotenv import load_dotenv


BASE_DIR = Path("/opt/tdtmk/audio_trans")


BOT_TOKEN_ENV_MAP = {
    "seller_001_bot": "SELLER_BOT_TOKEN",
    "tmk_manager_001_bot": "MANAGER_BOT_TOKEN",
    "tmk_trainer_001_bot": "TRAINER_BOT_TOKEN",
}


def db_connect():
    return psycopg.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "db_tdtmk"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
    )


def fetch_pending_messages(conn, limit: int = 20):
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(
            """
            SELECT
                o.message_id,
                o.dialog_id,
                o.analysis_id,
                o.recipient_type,
                o.recipient_code,
                o.telegram_bot_code,
                r.telegram_chat_id,
                o.message_text,
                o.reply_markup
            FROM audio_trans.telegram_outbox o
            JOIN audio_trans.telegram_recipients r
                ON r.recipient_type = o.recipient_type
               AND r.recipient_code = o.recipient_code
               AND r.telegram_bot_code = o.telegram_bot_code
               AND r.is_active = true
            WHERE o.status = 'pending'
            ORDER BY o.message_id
            LIMIT %s;
            """,
            (limit,),
        )
        return cur.fetchall()


def mark_sent(conn, message_id: int):
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE audio_trans.telegram_outbox
            SET
                status = 'sent',
                sent_at = now(),
                error_message = NULL
            WHERE message_id = %s;
            """,
            (message_id,),
        )


def mark_error(conn, message_id: int, error_message: str):
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE audio_trans.telegram_outbox
            SET
                status = 'error',
                error_message = %s
            WHERE message_id = %s;
            """,
            (error_message[:2000], message_id),
        )


def get_bot_token(bot_code: str) -> str:
    env_name = BOT_TOKEN_ENV_MAP.get(bot_code)
    if not env_name:
        raise RuntimeError(f"No env mapping for telegram_bot_code={bot_code!r}")

    token = os.getenv(env_name)
    if not token:
        raise RuntimeError(f"{env_name} is not set in .env")

    return token


def send_telegram_message(
    bot_token: str,
    chat_id: str,
    text: str,
    reply_markup=None,
) -> dict:
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }

    if reply_markup:
        payload["reply_markup"] = reply_markup

    response = requests.post(
        url,
        json=payload,
        timeout=30,
    )

    try:
        data = response.json()
    except Exception:
        data = {
            "ok": False,
            "description": response.text,
        }

    if not response.ok or not data.get("ok"):
        raise RuntimeError(f"Telegram send failed: HTTP {response.status_code}; {data}")

    return data


def main():
    load_dotenv(BASE_DIR / ".env")

    limit = int(os.getenv("TELEGRAM_SEND_LIMIT", "20"))
    sleep_seconds = float(os.getenv("TELEGRAM_SEND_SLEEP_SECONDS", "0.5"))

    with db_connect() as conn:
        messages = fetch_pending_messages(conn, limit=limit)

        print(f"Pending messages selected: {len(messages)}")

        if not messages:
            print("Nothing to send.")
            return

        for msg in messages:
            message_id = msg["message_id"]
            bot_code = msg["telegram_bot_code"]
            chat_id = msg["telegram_chat_id"]
            text = msg["message_text"]

            print(
                f"Sending message_id={message_id} "
                f"recipient={msg['recipient_type']}:{msg['recipient_code']} "
                f"bot={bot_code} "
                f"chat_id={chat_id}"
            )

            try:
                bot_token = get_bot_token(bot_code)
                send_telegram_message(
                    bot_token=bot_token,
                    chat_id=chat_id,
                    text=text,
                    reply_markup=msg.get("reply_markup"),
)

                mark_sent(conn, message_id)
                conn.commit()

                print(f"OK message_id={message_id}")

            except Exception as exc:
                mark_error(conn, message_id, str(exc))
                conn.commit()

                print(f"ERROR message_id={message_id}: {exc}")

            time.sleep(sleep_seconds)

    print("\nDone.")


if __name__ == "__main__":
    main()
