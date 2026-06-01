INSERT INTO audio_trans.telegram_outbox (
    dialog_id,
    analysis_id,
    recipient_type,
    recipient_code,
    telegram_bot_code,
    telegram_chat_id,
    message_text,
    reply_markup,
    status
)
SELECT
    d.dialog_id,
    a.analysis_id,
    'manager' AS recipient_type,
    'manager_001' AS recipient_code,
    'tmk_manager_001_bot' AS telegram_bot_code,
    r.telegram_chat_id,
    concat_ws(
        E'\n\n',
        '📋 Менеджер 001 — требуется решение по тренировке',
        'Продавец: ' || d.seller_id,
        'Сценарий: ' || d.scenario_code,
        'Оценка продавца: ' || a.seller_score::text || '/100',
        'Риск: ' || a.risk_level,
        'Краткий вывод: ' || coalesce(a.seller_error_summary, 'нет данных'),
        'Управленческое предложение: назначить короткую тренировку на 3 вопроса по деэскалации конфликта.'
    ) AS message_text,
    jsonb_build_object(
        'inline_keyboard',
        jsonb_build_array(
            jsonb_build_array(
                jsonb_build_object(
                    'text', '✅ Назначить тренировку',
                    'callback_data', 'start_training:dialog_id=' || d.dialog_id::text || ':seller_id=' || d.seller_id
                )
            )
        )
    ) AS reply_markup,
    'pending' AS status
FROM audio_trans.dialogs d
JOIN audio_trans.dialog_analysis a
    ON a.dialog_id = d.dialog_id
JOIN audio_trans.telegram_recipients r
    ON r.recipient_type = 'manager'
   AND r.recipient_code = 'manager_001'
   AND r.telegram_bot_code = 'tmk_manager_001_bot'
   AND r.is_active = true
WHERE d.scenario_code = 'v2_hard_negative_conflict'
  AND a.analysis_type = 'sales_coach_analysis';
