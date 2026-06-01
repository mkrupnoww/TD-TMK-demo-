#!/usr/bin/env python3

# nano /opt/tdtmk/audio_trans/src/embed_analysis_profiles.py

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


def fetch_analysis_profile_jobs(conn):
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(
            """
            SELECT
                a.dialog_id,
                NULL::bigint AS turn_id,
                'analysis_profile' AS embedding_type,
                concat_ws(
                    E'\n',
                    'Сценарий: ' || d.scenario_type,
                    'Risk level: ' || coalesce(a.risk_level, ''),
                    'Seller score: ' || coalesce(a.seller_score::text, ''),
                    'Customer signal: ' || coalesce(a.customer_signal, ''),
                    'Seller error summary: ' || coalesce(a.seller_error_summary, ''),
                    'Analysis profile: ' || coalesce(a.raw_response ->> 'analysis_profile', ''),
                    'Recommendation to seller: ' || coalesce(a.recommendation_to_seller, ''),
                    'Recommendation to manager: ' || coalesce(a.recommendation_to_manager, '')
                ) AS content_text
            FROM audio_trans.dialog_analysis a
            JOIN audio_trans.dialogs d
                ON d.dialog_id = a.dialog_id
            WHERE a.analysis_type = 'sales_coach_analysis'
            ORDER BY a.dialog_id;
            """
        )
        return cur.fetchall()


def delete_existing_analysis_profile_embeddings(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            DELETE FROM audio_trans.dialog_embeddings
            WHERE embedding_type = 'analysis_profile';
            """
        )


def create_embedding(client: OpenAI, model_name: str, text: str) -> list[float]:
    response = client.embeddings.create(
        model=model_name,
        input=text,
    )
    return response.data[0].embedding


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


def main():
    load_dotenv(BASE_DIR / ".env")

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set in .env")

    model_name = os.getenv("EMBEDDING_MODEL", "text-embedding-3-large")

    client = OpenAI(api_key=api_key)

    with db_connect() as conn:
        jobs = fetch_analysis_profile_jobs(conn)

        print(f"Embedding model: {model_name}")
        print(f"Analysis profile jobs: {len(jobs)}")

        if not jobs:
            print("No analysis profiles found. Run analyze_dialogs.py first.")
            return

        delete_existing_analysis_profile_embeddings(conn)
        conn.commit()

        for i, job in enumerate(jobs, start=1):
            text = job["content_text"]

            print(
                f"[{i}/{len(jobs)}] "
                f"dialog_id={job['dialog_id']} "
                f"type={job['embedding_type']} "
                f"chars={len(text)}"
            )

            embedding = create_embedding(client, model_name, text)
            save_embedding(conn, job, model_name, embedding)
            conn.commit()

        print("\nDone.")


if __name__ == "__main__":
    main()
