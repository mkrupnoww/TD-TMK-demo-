INSERT INTO audio_trans.telegram_outbox (
    dialog_id,
    analysis_id,
    recipient_type,
    recipient_code,
    telegram_bot_code,
    telegram_chat_id,
    message_text,
    status
)
SELECT
    s.dialog_id,
    s.analysis_id,
    'trainer' AS recipient_type,
    s.seller_id AS recipient_code,
    s.trainer_bot_code AS telegram_bot_code,
    r.telegram_chat_id,
    concat_ws(
        E'\n\n',
        '🎓 Тренер 001 — короткая тренировка',
        'Тема: работа с конфликтной жалобой клиента.',
        'Цель: ' || s.training_goal,
        'Вопрос 1 из 5:',
        q.question_text,
        'Ответь одним коротким сообщением.'
    ) AS message_text,
    'pending' AS status
FROM audio_trans.training_sessions s
JOIN audio_trans.training_questions q
    ON q.training_session_id = s.training_session_id
   AND q.question_number = 1
JOIN audio_trans.telegram_recipients r
    ON r.recipient_type = 'trainer'
   AND r.recipient_code = s.seller_id
   AND r.telegram_bot_code = s.trainer_bot_code
   AND r.is_active = true
WHERE s.training_session_id = 1;
