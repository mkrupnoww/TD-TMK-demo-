CREATE TABLE bi.tab_1_overview AS
WITH latest_training AS (
    SELECT DISTINCT ON (ts.dialog_id, ts.seller_id)
        ts.training_session_id,
        ts.dialog_id,
        ts.seller_id,
        ts.training_status,
        ts.training_goal,
        ts.started_at,
        ts.completed_at
    FROM audio_trans.training_sessions ts
    ORDER BY
        ts.dialog_id,
        ts.seller_id,
        ts.training_session_id DESC
),
training_scores AS (
    SELECT
        ts.training_session_id,
        COUNT(tq.training_question_id) AS questions_count,
        COUNT(ta.training_answer_id) AS answers_count,
        ROUND(AVG(ta.ai_score), 2) AS avg_training_score
    FROM audio_trans.training_sessions ts
    LEFT JOIN audio_trans.training_questions tq
        ON tq.training_session_id = ts.training_session_id
    LEFT JOIN audio_trans.training_answers ta
        ON ta.training_question_id = tq.training_question_id
    GROUP BY ts.training_session_id
),
base_dialogs AS (
    SELECT
        d.dialog_id,
        d.scenario_code,
        d.scenario_title,
        d.scenario_type,
        d.seller_id,
        COALESCE(s.seller_display_name, d.seller_id) AS seller_display_name,
        COALESCE(s.seller_gender, 'unknown') AS seller_gender,
        d.audio_duration_seconds,
        d.created_at AS dialog_created_at,

        a.analysis_id,
        a.risk_level,
        a.seller_score,
        a.customer_signal,
        a.seller_error_summary,
        a.recommendation_to_manager,

        lt.training_session_id,
        lt.training_status,
        lt.training_goal,
        lt.started_at AS training_started_at,
        lt.completed_at AS training_completed_at,

        COALESCE(tsc.questions_count, 0) AS questions_count,
        COALESCE(tsc.answers_count, 0) AS answers_count,
        tsc.avg_training_score

    FROM audio_trans.dialogs d
    LEFT JOIN audio_trans.sellers s
        ON s.seller_id = d.seller_id
    LEFT JOIN audio_trans.dialog_analysis a
        ON a.dialog_id = d.dialog_id
       AND a.analysis_type = 'sales_coach_analysis'
    LEFT JOIN latest_training lt
        ON lt.dialog_id = d.dialog_id
       AND lt.seller_id = d.seller_id
    LEFT JOIN training_scores tsc
        ON tsc.training_session_id = lt.training_session_id
),
kpi AS (
    SELECT
        'kpi'::text AS section,
        'dialogs_total'::text AS metric_code,
        'Всего диалогов'::text AS metric_name,
        NULL::text AS dimension,
        COUNT(*)::numeric AS value_num,
        COUNT(*)::text AS value_text,
        10 AS sort_order
    FROM base_dialogs

    UNION ALL

    SELECT
        'kpi',
        'avg_seller_score',
        'Средняя оценка продавца',
        NULL,
        ROUND(AVG(seller_score), 2),
        ROUND(AVG(seller_score), 2)::text || '/100',
        20
    FROM base_dialogs

    UNION ALL

    SELECT
        'kpi',
        'high_risk_count',
        'High risk диалогов',
        NULL,
        COUNT(*) FILTER (WHERE risk_level = 'high')::numeric,
        COUNT(*) FILTER (WHERE risk_level = 'high')::text,
        30
    FROM base_dialogs

    UNION ALL

    SELECT
        'kpi',
        'training_sessions_total',
        'Назначено тренировок',
        NULL,
        COUNT(DISTINCT training_session_id)::numeric,
        COUNT(DISTINCT training_session_id)::text,
        40
    FROM base_dialogs

    UNION ALL

    SELECT
        'kpi',
        'training_completed_total',
        'Завершено тренировок',
        NULL,
        COUNT(DISTINCT training_session_id) FILTER (WHERE training_status = 'completed')::numeric,
        COUNT(DISTINCT training_session_id) FILTER (WHERE training_status = 'completed')::text,
        50
    FROM base_dialogs

    UNION ALL

    SELECT
        'kpi',
        'avg_training_score',
        'Средний балл тренировки',
        NULL,
        ROUND(AVG(avg_training_score), 2),
        COALESCE(ROUND(AVG(avg_training_score), 2)::text || '/100', 'нет данных'),
        60
    FROM base_dialogs
),
risk_distribution AS (
    SELECT
        'risk_distribution'::text AS section,
        'risk_count'::text AS metric_code,
        'Распределение рисков'::text AS metric_name,
        risk_level AS dimension,
        COUNT(*)::numeric AS value_num,
        COUNT(*)::text AS value_text,
        CASE risk_level
            WHEN 'high' THEN 110
            WHEN 'medium' THEN 120
            WHEN 'low' THEN 130
            ELSE 199
        END AS sort_order
    FROM base_dialogs
    GROUP BY risk_level
),
scenario_scores AS (
    SELECT
        'scenario_scores'::text AS section,
        'seller_score_by_scenario'::text AS metric_code,
        'Оценка продавца по сценарию'::text AS metric_name,
        scenario_code AS dimension,
        seller_score::numeric AS value_num,
        seller_score::text || '/100' AS value_text,
        200 + row_number() OVER (ORDER BY seller_score NULLS LAST, scenario_code)::int AS sort_order
    FROM base_dialogs
),
training_status AS (
    SELECT
        'training_status'::text AS section,
        'training_status_count'::text AS metric_code,
        'Статусы тренировок'::text AS metric_name,
        COALESCE(training_status, 'not_assigned') AS dimension,
        COUNT(*)::numeric AS value_num,
        COUNT(*)::text AS value_text,
        300 + row_number() OVER (ORDER BY COALESCE(training_status, 'not_assigned'))::int AS sort_order
    FROM base_dialogs
    GROUP BY COALESCE(training_status, 'not_assigned')
),
problem_cases AS (
    SELECT
        'problem_cases'::text AS section,
        'top_risk_dialogs'::text AS metric_code,
        'Проблемные диалоги'::text AS metric_name,
        scenario_code AS dimension,
        seller_score::numeric AS value_num,
        concat_ws(
            ' | ',
            'Риск: ' || COALESCE(risk_level, 'нет'),
            'Оценка: ' || COALESCE(seller_score::text, 'нет'),
            'Сигнал клиента: ' || COALESCE(customer_signal, 'нет данных'),
            'Ошибка: ' || COALESCE(seller_error_summary, 'нет данных')
        ) AS value_text,
        400 + row_number() OVER (
            ORDER BY
                CASE risk_level
                    WHEN 'high' THEN 1
                    WHEN 'medium' THEN 2
                    WHEN 'low' THEN 3
                    ELSE 9
                END,
                seller_score NULLS LAST
        )::int AS sort_order
    FROM base_dialogs
)
SELECT
    section,
    metric_code,
    metric_name,
    dimension,
    value_num,
    value_text,
    sort_order,
    now() AS refreshed_at
FROM kpi

UNION ALL

SELECT
    section,
    metric_code,
    metric_name,
    dimension,
    value_num,
    value_text,
    sort_order,
    now() AS refreshed_at
FROM risk_distribution

UNION ALL

SELECT
    section,
    metric_code,
    metric_name,
    dimension,
    value_num,
    value_text,
    sort_order,
    now() AS refreshed_at
FROM scenario_scores

UNION ALL

SELECT
    section,
    metric_code,
    metric_name,
    dimension,
    value_num,
    value_text,
    sort_order,
    now() AS refreshed_at
FROM training_status

UNION ALL

SELECT
    section,
    metric_code,
    metric_name,
    dimension,
    value_num,
    value_text,
    sort_order,
    now() AS refreshed_at
FROM problem_cases

ORDER BY sort_order;
