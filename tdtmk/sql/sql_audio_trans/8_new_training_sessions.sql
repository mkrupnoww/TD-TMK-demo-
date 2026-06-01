WITH target_dialog AS (
    SELECT
        d.dialog_id,
        d.seller_id,
        a.analysis_id,
        a.risk_level,
        a.seller_score,
        a.raw_response
    FROM audio_trans.dialogs d
    JOIN audio_trans.dialog_analysis a
        ON a.dialog_id = d.dialog_id
    WHERE d.scenario_code = 'v2_hard_negative_conflict'
      AND a.analysis_type = 'sales_coach_analysis'
),
new_session AS (
    INSERT INTO audio_trans.training_sessions (
        dialog_id,
        analysis_id,
        seller_id,
        trainer_bot_code,
        training_status,
        training_goal,
        risk_level,
        seller_score
    )
    SELECT
        dialog_id,
        analysis_id,
        seller_id,
        'tmk_trainer_001_bot',
        'created',
        'Отработать деэскалацию конфликта, признание эмоции клиента и перевод жалобы в конструктивное решение.',
        risk_level,
        seller_score
    FROM target_dialog
    RETURNING training_session_id, analysis_id
)
INSERT INTO audio_trans.training_questions (
    training_session_id,
    question_number,
    question_text,
    expected_answer_hint,
    source_turn_number
)
SELECT
    ns.training_session_id,
    q.question_number,
    q.question_text,
    q.expected_answer_hint,
    q.source_turn_number
FROM new_session ns
JOIN audio_trans.dialog_analysis a
    ON a.analysis_id = ns.analysis_id
CROSS JOIN LATERAL (
    SELECT
        row_number() OVER ()::int AS question_number,
        item ->> 'question' AS question_text,
        item ->> 'expected_answer_hint' AS expected_answer_hint,
        NULL::int AS source_turn_number
    FROM jsonb_array_elements(a.raw_response -> 'training_questions') AS item
) q;
