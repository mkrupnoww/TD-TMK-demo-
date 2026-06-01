CREATE TABLE IF NOT EXISTS audio_trans.dialogs (
    dialog_id bigserial PRIMARY KEY,
    scenario_code text NOT NULL UNIQUE,
    scenario_title text NOT NULL,
    scenario_type text NOT NULL,
    seller_id text NOT NULL DEFAULT 'seller_001',
    buyer_id text NOT NULL DEFAULT 'buyer_001',
    source_file_name text NOT NULL,
    source_file_path text NOT NULL,
    audio_duration_seconds numeric(10,3),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audio_trans.dialog_transcripts (
    transcript_id bigserial PRIMARY KEY,
    dialog_id bigint NOT NULL REFERENCES audio_trans.dialogs(dialog_id) ON DELETE CASCADE,
    model_name text NOT NULL,
    language_code text NOT NULL DEFAULT 'ru',
    transcript_text text NOT NULL,
    raw_response jsonb,
    transcript_file_path text,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audio_trans.dialog_turns (
    turn_id bigserial PRIMARY KEY,
    dialog_id bigint NOT NULL REFERENCES audio_trans.dialogs(dialog_id) ON DELETE CASCADE,
    turn_number int NOT NULL,
    speaker_role text NOT NULL,
    speaker_label text,
    emotion_label text,
    text text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(dialog_id, turn_number)
);

CREATE TABLE IF NOT EXISTS audio_trans.dialog_embeddings (
    embedding_id bigserial PRIMARY KEY,
    dialog_id bigint NOT NULL REFERENCES audio_trans.dialogs(dialog_id) ON DELETE CASCADE,
    turn_id bigint REFERENCES audio_trans.dialog_turns(turn_id) ON DELETE CASCADE,
    embedding_type text NOT NULL,
    content_text text NOT NULL,
    embedding vector(3072),
    model_name text NOT NULL DEFAULT 'text-embedding-3-large',
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audio_trans.dialog_analysis (
    analysis_id bigserial PRIMARY KEY,
    dialog_id bigint NOT NULL REFERENCES audio_trans.dialogs(dialog_id) ON DELETE CASCADE,
    analysis_type text NOT NULL,
    risk_level text,
    seller_score numeric(5,2),
    customer_signal text,
    seller_error_summary text,
    recommendation_to_seller text,
    recommendation_to_manager text,
    raw_response jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_dialogs_scenario_code
    ON audio_trans.dialogs(scenario_code);

CREATE INDEX IF NOT EXISTS idx_dialog_transcripts_dialog_id
    ON audio_trans.dialog_transcripts(dialog_id);

CREATE INDEX IF NOT EXISTS idx_dialog_turns_dialog_id
    ON audio_trans.dialog_turns(dialog_id);

CREATE INDEX IF NOT EXISTS idx_dialog_embeddings_dialog_id
    ON audio_trans.dialog_embeddings(dialog_id);

CREATE INDEX IF NOT EXISTS idx_dialog_embeddings_turn_id
    ON audio_trans.dialog_embeddings(turn_id);
