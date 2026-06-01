SELECT *
FROM bi.tab_1_overview
WHERE "section" in('kpi')

SELECT value_text,
       dimension
FROM bi.tab_1_overview
WHERE "section" in('risk_distribution')

SELECT metric_name AS "Метрика",
       dimension AS "Статус",
       value_text  AS "Количество"
FROM bi.tab_1_overview
WHERE "section" in('training_status')

SELECT dimension AS "Сценарий",
       value_num AS "Оценка",
       value_text  AS "Комментарий"
FROM bi.tab_1_overview
WHERE "section" in('problem_cases')

SELECT dialog_id,
       scenario_code,
       store_name,
       department_name,
       seller_display_name,
       risk_level,
       seller_score,
       customer_signal,
       management_priority,
       seller_score_band,
       seller_error_summary,
       recommendation_to_manager,
       training_assigned,
       training_status,
       training_avg_score
FROM bi.tab_2_dialogs

SELECT *
FROM bi.tab_3_dialogs




