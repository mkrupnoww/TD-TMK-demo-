CREATE TABLE IF NOT EXISTS audio_trans.telegram_outbox (
    message_id bigserial PRIMARY KEY,
    dialog_id bigint NOT NULL REFERENCES audio_trans.dialogs(dialog_id) ON DELETE CASCADE,
    analysis_id bigint REFERENCES audio_trans.dialog_analysis(analysis_id) ON DELETE CASCADE,

    recipient_type text NOT NULL,
    recipient_code text NOT NULL,

    telegram_bot_code text NOT NULL,
    telegram_chat_id text,

    message_text text NOT NULL,

    status text NOT NULL DEFAULT 'pending',
    error_message text,

    created_at timestamptz NOT NULL DEFAULT now(),
    sent_at timestamptz
);

CREATE INDEX IF NOT EXISTS idx_telegram_outbox_status
    ON audio_trans.telegram_outbox(status);

CREATE INDEX IF NOT EXISTS idx_telegram_outbox_dialog_id
    ON audio_trans.telegram_outbox(dialog_id);


DELETE FROM audio_trans.telegram_outbox;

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
    d.dialog_id,
    a.analysis_id,
    'seller' AS recipient_type,
    d.seller_id AS recipient_code,
    'seller_001_bot' AS telegram_bot_code,
    NULL AS telegram_chat_id,
    concat_ws(
        E'\n\n',
        '🧑‍🍳 Продавец 001 — разбор диалога',
        'Сценарий: ' || d.scenario_code,
        'Оценка: ' || a.seller_score::text || '/100',
        'Риск: ' || a.risk_level,
        'Сигнал клиента: ' || coalesce(a.customer_signal, 'не определен'),
        'Что улучшить: ' || coalesce(a.seller_error_summary, 'нет данных'),
        'Рекомендация: ' || coalesce(a.recommendation_to_seller, 'нет рекомендации'),
        'Следующее действие: пройди короткую тренировку в боте Тренер 001.'
    ) AS message_text,
    'pending' AS status
FROM audio_trans.dialogs d
JOIN audio_trans.dialog_analysis a
    ON a.dialog_id = d.dialog_id
WHERE a.analysis_type = 'sales_coach_analysis'

UNION ALL

SELECT
    d.dialog_id,
    a.analysis_id,
    'manager' AS recipient_type,
    'manager_001' AS recipient_code,
    'manager_001_bot' AS telegram_bot_code,
    NULL AS telegram_chat_id,
    concat_ws(
        E'\n\n',
        '📋 Менеджер 001 — оценка диалога продавца',
        'Продавец: ' || d.seller_id,
        'Сценарий: ' || d.scenario_code,
        'Оценка продавца: ' || a.seller_score::text || '/100',
        'Риск: ' || a.risk_level,
        'Краткий вывод: ' || coalesce(a.seller_error_summary, 'нет данных'),
        'Управленческое предложение: ' || coalesce(a.recommendation_to_manager, 'нет рекомендации')
    ) AS message_text,
    'pending' AS status
FROM audio_trans.dialogs d
JOIN audio_trans.dialog_analysis a
    ON a.dialog_id = d.dialog_id
WHERE a.analysis_type = 'sales_coach_analysis';
