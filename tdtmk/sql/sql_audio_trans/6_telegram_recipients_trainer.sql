INSERT INTO audio_trans.telegram_recipients (
    recipient_type,
    recipient_code,
    telegram_bot_code,
    telegram_chat_id,
    is_active
)
VALUES (
    'trainer',
    'seller_001',
    'tmk_trainer_001_bot',
    '5153074882',
    true
)
ON CONFLICT (recipient_type, recipient_code, telegram_bot_code)
DO UPDATE SET
    telegram_chat_id = EXCLUDED.telegram_chat_id,
    is_active = true;
