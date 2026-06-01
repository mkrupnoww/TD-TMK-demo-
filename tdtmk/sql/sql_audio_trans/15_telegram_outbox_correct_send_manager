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
    'manager' AS recipient_type,
    'manager_001' AS recipient_code,
    'tmk_manager_001_bot' AS telegram_bot_code,
    r.telegram_chat_id,
    concat_ws(
        E'\n\n',
        '📊 Менеджер 001 — результат тренировки продавца',
        'Продавец: ' || s.seller_id,
        'Тренировка: #' || s.training_session_id::text,
        'Статус: ' || s.training_status,
        'Риск исходного диалога: ' || coalesce(s.risk_level, 'не указан'),
        'Оценка исходного диалога: ' || coalesce(s.seller_score::text, 'не указана') || '/100',
        'Цель тренировки: ' || coalesce(s.training_goal, 'не указана'),
        'Средняя оценка ответов: ' || coalesce(round(avg(a.ai_score), 2)::text, 'нет оценок') || '/100',
        'Переписка тренировки:',
        string_agg(
            concat_ws(
                E'\n',
                'Вопрос ' || q.question_number::text || ': ' || q.question_text,
                'Ответ продавца: ' || coalesce(a.answer_text, 'нет ответа'),
                'Оценка AI: ' || coalesce(a.ai_score::text, 'нет оценки') || '/100',
                'Комментарий тренера: ' || coalesce(a.ai_feedback, 'нет комментария')
            ),
            E'\n\n---\n\n'
            ORDER BY q.question_number
        ),
        'Управленческий вывод: проверь, закрепила ли продавец навык деэскалации и конкретного предложения решения клиенту.'
    ) AS message_text,
    'pending' AS status
FROM audio_trans.training_sessions s
JOIN audio_trans.training_questions q
    ON q.training_session_id = s.training_session_id
LEFT JOIN audio_trans.training_answers a
    ON a.training_question_id = q.training_question_id
JOIN audio_trans.telegram_recipients r
    ON r.recipient_type = 'manager'
   AND r.recipient_code = 'manager_001'
   AND r.telegram_bot_code = 'tmk_manager_001_bot'
   AND r.is_active = true
WHERE s.training_session_id = 3
GROUP BY
    s.training_session_id,
    s.dialog_id,
    s.analysis_id,
    s.seller_id,
    s.training_status,
    s.risk_level,
    s.seller_score,
    s.training_goal,
    r.telegram_chat_id;
