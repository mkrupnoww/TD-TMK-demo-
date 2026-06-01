CREATE TABLE bi.tab_2_dialogs AS
WITH latest_training AS (
    SELECT DISTINCT ON (ts.dialog_id, ts.seller_id)
        ts.training_session_id,
        ts.dialog_id,
        ts.seller_id,
        ts.training_status,
        ts.training_goal,
        ts.risk_level AS training_risk_level,
        ts.seller_score AS training_source_seller_score,
        ts.started_at,
        ts.completed_at,
        ts.created_at
    FROM audio_trans.training_sessions ts
    ORDER BY
        ts.dialog_id,
        ts.seller_id,
        ts.training_session_id DESC
),
training_scores AS (
    SELECT
        ts.training_session_id,
        COUNT(tq.training_question_id) AS training_questions_count,
        COUNT(ta.training_answer_id) AS training_answers_count,
        ROUND(AVG(ta.ai_score), 2) AS training_avg_score,
        MIN(ta.ai_score) AS training_min_score,
        MAX(ta.ai_score) AS training_max_score
    FROM audio_trans.training_sessions ts
    LEFT JOIN audio_trans.training_questions tq
        ON tq.training_session_id = ts.training_session_id
    LEFT JOIN audio_trans.training_answers ta
        ON ta.training_question_id = tq.training_question_id
    GROUP BY ts.training_session_id
),
turn_stats AS (
    SELECT
        dialog_id,
        COUNT(*) AS turns_count,
        COUNT(*) FILTER (WHERE speaker_role = 'seller') AS seller_turns_count,
        COUNT(*) FILTER (WHERE speaker_role = 'buyer') AS buyer_turns_count
    FROM audio_trans.dialog_turns
    GROUP BY dialog_id
),
transcript_stats AS (
    SELECT DISTINCT ON (dialog_id)
        dialog_id,
        transcript_id,
        model_name AS transcript_model,
        length(transcript_text) AS transcript_chars,
        transcript_file_path,
        created_at AS transcript_created_at
    FROM audio_trans.dialog_transcripts
    ORDER BY dialog_id, transcript_id DESC
)
SELECT
    d.dialog_id,
    d.scenario_code,
    d.scenario_title,
    d.scenario_type,

    'store_001'::text AS store_id,
    'Demo Store 001'::text AS store_name,
    'Мясопродукты'::text AS department_name,

    d.seller_id,
    COALESCE(s.seller_display_name, d.seller_id) AS seller_display_name,
    COALESCE(s.seller_gender, 'unknown') AS seller_gender,
    'manager_001'::text AS manager_id,

    d.source_file_name,
    d.source_file_path,
    d.audio_duration_seconds,
    d.created_at AS dialog_created_at,

    tr.transcript_id,
    tr.transcript_model,
    tr.transcript_chars,
    tr.transcript_file_path,
    tr.transcript_created_at,

    COALESCE(ts.turns_count, 0) AS turns_count,
    COALESCE(ts.seller_turns_count, 0) AS seller_turns_count,
    COALESCE(ts.buyer_turns_count, 0) AS buyer_turns_count,

    a.analysis_id,
    a.risk_level,
    CASE a.risk_level
        WHEN 'high' THEN 3
        WHEN 'medium' THEN 2
        WHEN 'low' THEN 1
        ELSE 0
    END AS risk_weight,
    a.seller_score,
    a.customer_signal,
    a.seller_error_summary,
    a.recommendation_to_seller,
    a.recommendation_to_manager,

    CASE
        WHEN a.risk_level = 'high' THEN 'critical_attention'
        WHEN a.risk_level = 'medium' THEN 'training_recommended'
        WHEN a.risk_level = 'low' THEN 'monitor'
        ELSE 'unknown'
    END AS management_priority,

    CASE
        WHEN a.seller_score < 50 THEN 'poor'
        WHEN a.seller_score < 70 THEN 'needs_improvement'
        WHEN a.seller_score < 90 THEN 'good'
        WHEN a.seller_score >= 90 THEN 'excellent'
        ELSE 'unknown'
    END AS seller_score_band,

    lt.training_session_id,
    lt.training_status,
    lt.training_goal,
    lt.started_at AS training_started_at,
    lt.completed_at AS training_completed_at,

    COALESCE(tss.training_questions_count, 0) AS training_questions_count,
    COALESCE(tss.training_answers_count, 0) AS training_answers_count,
    tss.training_avg_score,
    tss.training_min_score,
    tss.training_max_score,

    CASE
        WHEN lt.training_session_id IS NULL THEN false
        ELSE true
    END AS training_assigned,

    CASE
        WHEN lt.training_status = 'completed' THEN true
        ELSE false
    END AS training_completed,

    now() AS refreshed_at

FROM audio_trans.dialogs d
LEFT JOIN audio_trans.sellers s
    ON s.seller_id = d.seller_id
LEFT JOIN audio_trans.dialog_analysis a
    ON a.dialog_id = d.dialog_id
   AND a.analysis_type = 'sales_coach_analysis'
LEFT JOIN latest_training lt
    ON lt.dialog_id = d.dialog_id
   AND lt.seller_id = d.seller_id
LEFT JOIN training_scores tss
    ON tss.training_session_id = lt.training_session_id
LEFT JOIN turn_stats ts
    ON ts.dialog_id = d.dialog_id
LEFT JOIN transcript_stats tr
    ON tr.dialog_id = d.dialog_id
ORDER BY
    CASE a.risk_level
        WHEN 'high' THEN 1
        WHEN 'medium' THEN 2
        WHEN 'low' THEN 3
        ELSE 9
    END,
    a.seller_score NULLS LAST,
    d.dialog_id;
