#!/usr/bin/env python3

# nano /opt/tdtmk/audio_trans/src/embed_dialogs.py

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from openai import OpenAI


BASE_DIR = Path("/opt/tdtmk/audio_trans")


def db_connect():
    return psycopg.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "db_tdtmk"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
    )


def vector_to_pg(vector: list[float]) -> str:
    return "[" + ",".join(str(x) for x in vector) + "]"


def fetch_dialog_embedding_jobs(conn):
    """
    Создаем embeddings трех типов:
    1. full_dialog       — весь диалог целиком
    2. seller_only       — только реплики продавца
    3. customer_only     — только реплики покупателя

    turn_id = NULL, потому что это embedding уровня диалога.
    """
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(
            """
            WITH full_text AS (
                SELECT
                    d.dialog_id,
                    d.scenario_code,
                    d.scenario_title,
                    string_agg(
                        upper(t.speaker_role) || ': ' || t.text,
                        E'\n'
                        ORDER BY t.turn_number
                    ) AS content_text
                FROM audio_trans.dialogs d
                JOIN audio_trans.dialog_turns t
                    ON t.dialog_id = d.dialog_id
                GROUP BY
                    d.dialog_id,
                    d.scenario_code,
                    d.scenario_title
            ),
            seller_text AS (
                SELECT
                    d.dialog_id,
                    string_agg(
                        t.text,
                        E'\n'
                        ORDER BY t.turn_number
                    ) AS content_text
                FROM audio_trans.dialogs d
                JOIN audio_trans.dialog_turns t
                    ON t.dialog_id = d.dialog_id
                WHERE t.speaker_role = 'seller'
                GROUP BY d.dialog_id
            ),
            customer_text AS (
                SELECT
                    d.dialog_id,
                    string_agg(
                        t.text,
                        E'\n'
                        ORDER BY t.turn_number
                    ) AS content_text
                FROM audio_trans.dialogs d
                JOIN audio_trans.dialog_turns t
                    ON t.dialog_id = d.dialog_id
                WHERE t.speaker_role = 'buyer'
                GROUP BY d.dialog_id
            )
            SELECT
                dialog_id,
                NULL::bigint AS turn_id,
                'full_dialog' AS embedding_type,
                content_text
            FROM full_text

            UNION ALL

            SELECT
                dialog_id,
                NULL::bigint AS turn_id,
                'seller_only' AS embedding_type,
                content_text
            FROM seller_text

            UNION ALL

            SELECT
                dialog_id,
                NULL::bigint AS turn_id,
                'customer_only' AS embedding_type,
                content_text
            FROM customer_text

            ORDER BY dialog_id, embedding_type;
            """
        )
        return cur.fetchall()


def fetch_turn_embedding_jobs(conn):
    """
    Отдельные embeddings по каждой реплике.
    Это пригодится для поиска похожих конкретных ошибок/моментов.
    """
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(
            """
            SELECT
                dialog_id,
                turn_id,
                'turn' AS embedding_type,
                speaker_role || ': ' || text AS content_text
            FROM audio_trans.dialog_turns
            ORDER BY dialog_id, turn_number;
            """
        )
        return cur.fetchall()


def delete_existing_embeddings(conn):
    with conn.cursor() as cur:
        cur.execute("DELETE FROM audio_trans.dialog_embeddings;")


def save_embedding(conn, job, model_name: str, embedding: list[float]):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audio_trans.dialog_embeddings (
                dialog_id,
                turn_id,
                embedding_type,
                content_text,
                embedding,
                model_name
            )
            VALUES (%s, %s, %s, %s, %s::vector, %s);
            """,
            (
                job["dialog_id"],
                job["turn_id"],
                job["embedding_type"],
                job["content_text"],
                vector_to_pg(embedding),
                model_name,
            ),
        )


def create_embedding(client: OpenAI, model_name: str, text: str) -> list[float]:
    response = client.embeddings.create(
        model=model_name,
        input=text,
    )
    return response.data[0].embedding


def main():
    load_dotenv(BASE_DIR / ".env")

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set in .env")

    model_name = os.getenv("EMBEDDING_MODEL", "text-embedding-3-large")

    client = OpenAI(api_key=api_key)

    with db_connect() as conn:
        dialog_jobs = fetch_dialog_embedding_jobs(conn)
        turn_jobs = fetch_turn_embedding_jobs(conn)

        jobs = dialog_jobs + turn_jobs

        print(f"Embedding model: {model_name}")
        print(f"Dialog-level jobs: {len(dialog_jobs)}")
        print(f"Turn-level jobs: {len(turn_jobs)}")
        print(f"Total jobs: {len(jobs)}")

        delete_existing_embeddings(conn)
        conn.commit()

        for i, job in enumerate(jobs, start=1):
            text = job["content_text"]

            print(
                f"[{i}/{len(jobs)}] "
                f"dialog_id={job['dialog_id']} "
                f"turn_id={job['turn_id']} "
                f"type={job['embedding_type']} "
                f"chars={len(text)}"
            )

            embedding = create_embedding(client, model_name, text)
            save_embedding(conn, job, model_name, embedding)

            conn.commit()

        print("\nDone.")


if __name__ == "__main__":
    main()
