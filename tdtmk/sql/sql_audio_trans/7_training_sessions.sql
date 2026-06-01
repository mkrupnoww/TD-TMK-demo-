CREATE TABLE IF NOT EXISTS audio_trans.training_sessions (
    training_session_id bigserial PRIMARY KEY,

    dialog_id bigint NOT NULL REFERENCES audio_trans.dialogs(dialog_id) ON DELETE CASCADE,
    analysis_id bigint REFERENCES audio_trans.dialog_analysis(analysis_id) ON DELETE CASCADE,

    seller_id text NOT NULL,
    trainer_bot_code text NOT NULL DEFAULT 'tmk_trainer_001_bot',

    training_status text NOT NULL DEFAULT 'created',
    training_goal text,
    risk_level text,
    seller_score numeric(5,2),

    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    completed_at timestamptz
);

CREATE TABLE IF NOT EXISTS audio_trans.training_questions (
    training_question_id bigserial PRIMARY KEY,

    training_session_id bigint NOT NULL REFERENCES audio_trans.training_sessions(training_session_id) ON DELETE CASCADE,

    question_number int NOT NULL,
    question_text text NOT NULL,
    expected_answer_hint text,
    source_turn_number int,

    status text NOT NULL DEFAULT 'pending',

    created_at timestamptz NOT NULL DEFAULT now(),
    sent_at timestamptz,

    UNIQUE (training_session_id, question_number)
);

CREATE TABLE IF NOT EXISTS audio_trans.training_answers (
    training_answer_id bigserial PRIMARY KEY,

    training_session_id bigint NOT NULL REFERENCES audio_trans.training_sessions(training_session_id) ON DELETE CASCADE,
    training_question_id bigint NOT NULL REFERENCES audio_trans.training_questions(training_question_id) ON DELETE CASCADE,

    telegram_chat_id text,
    answer_text text NOT NULL,

    ai_score numeric(5,2),
    ai_feedback text,
    raw_response jsonb,

    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_training_sessions_status
    ON audio_trans.training_sessions(training_status);

CREATE INDEX IF NOT EXISTS idx_training_questions_session_status
    ON audio_trans.training_questions(training_session_id, status);

CREATE INDEX IF NOT EXISTS idx_training_answers_session
    ON audio_trans.training_answers(training_session_id);
