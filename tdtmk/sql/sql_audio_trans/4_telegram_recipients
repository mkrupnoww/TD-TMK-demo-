CREATE TABLE IF NOT EXISTS audio_trans.telegram_recipients (
    recipient_id bigserial PRIMARY KEY,

    recipient_type text NOT NULL,
    recipient_code text NOT NULL,

    telegram_bot_code text NOT NULL,
    telegram_chat_id text NOT NULL,

    is_active boolean NOT NULL DEFAULT true,

    created_at timestamptz NOT NULL DEFAULT now(),

    UNIQUE (recipient_type, recipient_code, telegram_bot_code)
);

CREATE INDEX IF NOT EXISTS idx_telegram_recipients_active
    ON audio_trans.telegram_recipients(is_active);

INSERT INTO audio_trans.telegram_recipients (
    recipient_type,
    recipient_code,
    telegram_bot_code,
    telegram_chat_id,
    is_active
)
VALUES
    (
        'seller',
        'seller_001',
        'seller_001_bot',
        '5153074882',
        true
    ),
    (
        'manager',
        'manager_001',
        'tmk_manager_001_bot',
        '200214441',
        true
    )
ON CONFLICT (recipient_type, recipient_code, telegram_bot_code)
DO UPDATE SET
    telegram_chat_id = EXCLUDED.telegram_chat_id,
    is_active = true;
