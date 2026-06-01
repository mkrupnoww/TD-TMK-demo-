CREATE TABLE IF NOT EXISTS audio_trans.telegram_bot_state (
    telegram_bot_code text PRIMARY KEY,
    last_update_id bigint,
    updated_at timestamptz NOT NULL DEFAULT now()
);

UPDATE audio_trans.training_sessions
SET
    training_status = 'in_progress',
    started_at = COALESCE(started_at, now())
WHERE training_session_id = 1;

UPDATE audio_trans.training_questions
SET
    status = 'sent',
    sent_at = COALESCE(sent_at, now())
WHERE training_session_id = 1
  AND question_number = 1
  AND status = 'pending';

INSERT INTO audio_trans.telegram_bot_state (
    telegram_bot_code,
    last_update_id
)
VALUES (
    'tmk_trainer_001_bot',
    270076030
)
ON CONFLICT (telegram_bot_code)
DO UPDATE SET
    last_update_id = EXCLUDED.last_update_id,
    updated_at = now();
