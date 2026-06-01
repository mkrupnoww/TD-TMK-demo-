CREATE TABLE bi.tab_3_training AS
WITH training_base AS (
    SELECT
        ts.training_session_id,
        ts.dialog_id,
        d.scenario_code,
        d.scenario_title,
        d.scenario_type,

        ts.seller_id,
        COALESCE(s.seller_display_name, ts.seller_id) AS seller_display_name,
        COALESCE(s.seller_gender, 'unknown') AS seller_gender,

        'manager_001'::text AS manager_id,
        'store_001'::text AS store_id,
        'Demo Store 001'::text AS store_name,
        'Мясопродукты'::text AS department_name,

        ts.trainer_bot_code,
        ts.training_status,
        ts.training_goal,
        ts.risk_level AS source_risk_level,
        ts.seller_score AS source_seller_score,
        ts.created_at AS training_created_at,
        ts.started_at AS training_started_at,
        ts.completed_at AS training_completed_at,

        a.customer_signal,
        a.seller_error_summary,
        a.recommendation_to_manager

    FROM audio_trans.training_sessions ts
    JOIN audio_trans.dialogs d
        ON d.dialog_id = ts.dialog_id
    LEFT JOIN audio_trans.sellers s
        ON s.seller_id = ts.seller_id
    LEFT JOIN audio_trans.dialog_analysis a
        ON a.analysis_id = ts.analysis_id
),
question_answer AS (
    SELECT
        tb.training_session_id,
        tb.dialog_id,
        tb.scenario_code,
        tb.scenario_title,
        tb.scenario_type,

        tb.store_id,
        tb.store_name,
        tb.department_name,

        tb.seller_id,
        tb.seller_display_name,
        tb.seller_gender,
        tb.manager_id,

        tb.trainer_bot_code,
        tb.training_status,
        tb.training_goal,
        tb.source_risk_level,
        tb.source_seller_score,
        tb.training_created_at,
        tb.training_started_at,
        tb.training_completed_at,

        tb.customer_signal,
        tb.seller_error_summary,
        tb.recommendation_to_manager,

        q.training_question_id,
        q.question_number,
        q.question_text,
        q.expected_answer_hint,
        q.source_turn_number,
        q.status AS question_status,
        q.sent_at AS question_sent_at,

        ans.training_answer_id,
        ans.answer_text,
        ans.ai_score,
        ans.ai_feedback,
        ans.created_at AS answer_created_at,

        ans.raw_response ->> 'is_good_answer' AS is_good_answer,
        ans.raw_response ->> 'what_is_good' AS what_is_good,
        ans.raw_response ->> 'what_to_improve' AS what_to_improve,
        ans.raw_response ->> 'better_answer_example' AS better_answer_example

    FROM training_base tb
    JOIN audio_trans.training_questions q
        ON q.training_session_id = tb.training_session_id
    LEFT JOIN audio_trans.training_answers ans
        ON ans.training_question_id = q.training_question_id
),
session_stats AS (
    SELECT
        training_session_id,
        COUNT(training_question_id) AS questions_total,
        COUNT(training_answer_id) AS answers_total,
        ROUND(AVG(ai_score), 2) AS avg_ai_score,
        MIN(ai_score) AS min_ai_score,
        MAX(ai_score) AS max_ai_score
    FROM question_answer
    GROUP BY training_session_id
)
SELECT
    qa.training_session_id,
    qa.dialog_id,
    qa.scenario_code,
    qa.scenario_title,
    qa.scenario_type,

    qa.store_id,
    qa.store_name,
    qa.department_name,

    qa.seller_id,
    qa.seller_display_name,
    qa.seller_gender,
    qa.manager_id,

    qa.trainer_bot_code,
    qa.training_status,
    qa.training_goal,
    qa.source_risk_level,
    qa.source_seller_score,

    ss.questions_total,
    ss.answers_total,
    ss.avg_ai_score,
    ss.min_ai_score,
    ss.max_ai_score,

    qa.training_created_at,
    qa.training_started_at,
    qa.training_completed_at,

    qa.customer_signal,
    qa.seller_error_summary,
    qa.recommendation_to_manager,

    qa.training_question_id,
    qa.question_number,
    qa.question_text,
    qa.expected_answer_hint,
    qa.source_turn_number,
    qa.question_status,
    qa.question_sent_at,

    qa.training_answer_id,
    qa.answer_text,
    qa.ai_score,
    qa.ai_feedback,
    qa.answer_created_at,

    qa.is_good_answer,
    qa.what_is_good,
    qa.what_to_improve,
    qa.better_answer_example,

    CASE
        WHEN qa.training_answer_id IS NULL THEN 'no_answer'
        WHEN qa.ai_score >= 85 THEN 'strong_answer'
        WHEN qa.ai_score >= 70 THEN 'good_answer'
        WHEN qa.ai_score >= 50 THEN 'needs_improvement'
        ELSE 'weak_answer'
    END AS answer_quality_band,

    CASE
        WHEN qa.question_status = 'answered' THEN 1
        WHEN qa.question_status = 'sent' THEN 2
        WHEN qa.question_status = 'pending' THEN 3
        ELSE 9
    END AS question_status_order,

    now() AS refreshed_at

FROM question_answer qa
LEFT JOIN session_stats ss
    ON ss.training_session_id = qa.training_session_id
ORDER BY
    qa.training_session_id,
    qa.question_number;
