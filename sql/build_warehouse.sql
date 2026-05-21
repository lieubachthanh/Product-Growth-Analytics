-- =============================================================================
-- build_warehouse.sql
-- Retail Trading Platform — Product Growth Analytics Warehouse
-- Architecture: Bronze → Silver → Gold (Medallion)
-- Engine: DuckDB 1.5.x
-- =============================================================================

PRAGMA threads=4;

-- =============================================================================
-- SECTION 1: BRONZE LAYER — Raw ingestion, audit columns, no business logic
-- =============================================================================

DROP TABLE IF EXISTS bronze_users_raw;
CREATE TABLE bronze_users_raw AS
SELECT
    ROW_NUMBER() OVER ()        AS _bronze_row_id,
    user_id,
    registration_timestamp,
    acquisition_channel,
    campaign_id,
    device_at_registration,
    region,
    investor_profile_type,
    referral_flag,
    CURRENT_TIMESTAMP           AS _ingested_at,
    'users_raw.csv'             AS _source_file
FROM read_csv_auto('data/raw/users_raw.csv', header=true);

DROP TABLE IF EXISTS bronze_kyc_raw;
CREATE TABLE bronze_kyc_raw AS
SELECT
    ROW_NUMBER() OVER ()        AS _bronze_row_id,
    user_id,
    kyc_step,
    step_timestamp,
    outcome,
    failure_reason,
    CURRENT_TIMESTAMP           AS _ingested_at,
    'kyc_raw.csv'               AS _source_file
FROM read_csv_auto('data/raw/kyc_raw.csv', header=true);

DROP TABLE IF EXISTS bronze_deposits_raw;
CREATE TABLE bronze_deposits_raw AS
SELECT
    ROW_NUMBER() OVER ()        AS _bronze_row_id,
    user_id,
    deposit_id,
    attempt_timestamp,
    method,
    amount,
    outcome,
    failure_code,
    CURRENT_TIMESTAMP           AS _ingested_at,
    'deposits_raw.csv'          AS _source_file
FROM read_csv_auto('data/raw/deposits_raw.csv', header=true);

DROP TABLE IF EXISTS bronze_orders_raw;
CREATE TABLE bronze_orders_raw AS
SELECT
    ROW_NUMBER() OVER ()        AS _bronze_row_id,
    user_id,
    order_id,
    order_timestamp,
    asset_id,
    asset_class,
    order_type,
    quantity,
    side,
    order_status,
    execution_price,
    fee_amount,
    CURRENT_TIMESTAMP           AS _ingested_at,
    'orders_raw.csv'            AS _source_file
FROM read_csv_auto('data/raw/orders_raw.csv', header=true);

DROP TABLE IF EXISTS bronze_events_raw;
CREATE TABLE bronze_events_raw AS
SELECT
    ROW_NUMBER() OVER ()        AS _bronze_row_id,
    user_id,
    event_name,
    event_timestamp,
    session_id,
    device_type,
    platform,
    channel_source,
    campaign_id,
    properties_json,
    CURRENT_TIMESTAMP           AS _ingested_at,
    'events_raw.csv'            AS _source_file
FROM read_csv_auto('data/raw/events_raw.csv', header=true);

DROP TABLE IF EXISTS bronze_acquisition_raw;
CREATE TABLE bronze_acquisition_raw AS
SELECT
    ROW_NUMBER() OVER ()        AS _bronze_row_id,
    channel,
    campaign_id,
    date,
    impressions,
    clicks,
    spend,
    CURRENT_TIMESTAMP           AS _ingested_at,
    'acquisition_spend_raw.csv' AS _source_file
FROM read_csv_auto('data/raw/acquisition_spend_raw.csv', header=true);


-- =============================================================================
-- SECTION 2: SILVER LAYER
-- Cleaned, typed, deduplicated, canonicalized.
-- TYPE RULE: Use DOUBLE in CTEs; cast to DECIMAL only in final SELECT.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 2.1 silver_users_clean
-- Dedup: keep earliest registration per user_id
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS silver_users_clean;
CREATE TABLE silver_users_clean AS
WITH ranked AS (
    SELECT
        user_id,
        TRY_CAST(registration_timestamp AS TIMESTAMP)   AS registration_timestamp,
        LOWER(TRIM(acquisition_channel))                AS acquisition_channel,
        TRIM(campaign_id)                               AS campaign_id,
        CASE
            WHEN LOWER(TRIM(device_at_registration)) IN ('mobile','phone','ios','android') THEN 'mobile'
            WHEN LOWER(TRIM(device_at_registration)) IN ('desktop','web','computer','pc')  THEN 'desktop'
            WHEN LOWER(TRIM(device_at_registration)) IN ('tablet','ipad')                 THEN 'tablet'
            ELSE LOWER(TRIM(device_at_registration))
        END                                             AS device_at_registration,
        UPPER(TRIM(region))                             AS region,
        LOWER(TRIM(investor_profile_type))              AS investor_profile_type,
        CASE WHEN CAST(referral_flag AS VARCHAR) = '1' THEN TRUE ELSE FALSE END AS referral_flag,
        _ingested_at,
        _source_file,
        ROW_NUMBER() OVER (
            PARTITION BY user_id
            ORDER BY TRY_CAST(registration_timestamp AS TIMESTAMP) ASC NULLS LAST
        )                                               AS _rn
    FROM bronze_users_raw
    WHERE user_id IS NOT NULL AND user_id <> ''
)
SELECT
    user_id,
    registration_timestamp,
    acquisition_channel,
    campaign_id,
    device_at_registration,
    region,
    investor_profile_type,
    referral_flag,
    DATE_TRUNC('month', registration_timestamp)         AS cohort_month,
    DATE_TRUNC('week',  registration_timestamp)         AS cohort_week,
    _ingested_at,
    _source_file
FROM ranked
WHERE _rn = 1
  AND registration_timestamp IS NOT NULL;


-- -----------------------------------------------------------------------------
-- 2.2 silver_kyc_clean
-- Dedup: keep LATEST outcome per (user_id, kyc_step)
-- Rationale: a retry that succeeds must overwrite a prior failure so that
-- KYC Approval Rate is not undercounted.
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS silver_kyc_clean;
CREATE TABLE silver_kyc_clean AS
WITH typed AS (
    SELECT
        user_id,
        LOWER(TRIM(kyc_step))                           AS kyc_step,
        TRY_CAST(step_timestamp AS TIMESTAMP)           AS step_timestamp,
        CASE
            WHEN LOWER(TRIM(outcome)) IN ('success','fail','pending')
            THEN LOWER(TRIM(outcome))
            ELSE NULL
        END                                             AS outcome,
        TRIM(failure_reason)                            AS failure_reason,
        _ingested_at
    FROM bronze_kyc_raw
    WHERE user_id IS NOT NULL
      AND LOWER(TRIM(kyc_step)) IN (
          'personal_info','address_verification','document_upload',
          'document_review','identity_check','final_submission'
      )
),
deduped AS (
    SELECT *,
        ROW_NUMBER() OVER (
            PARTITION BY user_id, kyc_step
            ORDER BY step_timestamp DESC NULLS LAST
        )                                               AS _rn
    FROM typed
    WHERE step_timestamp IS NOT NULL
      AND outcome IS NOT NULL
)
SELECT
    user_id,
    kyc_step,
    step_timestamp,
    outcome,
    failure_reason,
    (kyc_step = 'final_submission' AND outcome = 'success') AS is_approved,
    (kyc_step = 'final_submission')                         AS is_final_step,
    CASE kyc_step
        WHEN 'personal_info'        THEN 1
        WHEN 'address_verification' THEN 2
        WHEN 'document_upload'      THEN 3
        WHEN 'document_review'      THEN 4
        WHEN 'identity_check'       THEN 5
        WHEN 'final_submission'     THEN 6
        ELSE 0
    END                                                     AS step_sequence,
    _ingested_at
FROM deduped
WHERE _rn = 1;


-- -----------------------------------------------------------------------------
-- 2.3 silver_deposits_clean
-- FIX: Use DOUBLE in CTE; cast to DECIMAL(18,2) in outer SELECT only.
-- This avoids the DuckDB 1.5.x DECIMAL/DOUBLE type-binding bug.
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS silver_deposits_clean;
CREATE TABLE silver_deposits_clean AS
WITH typed AS (
    SELECT
        user_id,
        TRIM(deposit_id)                                AS deposit_id,
        TRY_CAST(attempt_timestamp AS TIMESTAMP)        AS attempt_timestamp,
        LOWER(TRIM(method))                             AS method,
        -- Use DOUBLE here to avoid DuckDB 1.5.x DECIMAL binding bug in CTEs
        TRY_CAST(amount AS DOUBLE)                      AS amount_dbl,
        LOWER(TRIM(outcome))                            AS outcome,
        TRIM(failure_code)                              AS failure_code,
        _ingested_at
    FROM bronze_deposits_raw
    WHERE user_id IS NOT NULL
      AND deposit_id IS NOT NULL
),
deduped AS (
    SELECT *,
        ROW_NUMBER() OVER (
            PARTITION BY deposit_id
            ORDER BY attempt_timestamp ASC
        )                                               AS _rn
    FROM typed
    WHERE attempt_timestamp IS NOT NULL
      AND outcome IN ('confirmed','fail')
)
SELECT
    user_id,
    deposit_id,
    attempt_timestamp,
    method,
    -- Cast to DECIMAL at the table boundary (safe outside CTE)
    CAST(
        CASE WHEN outcome = 'confirmed' AND amount_dbl > 0
             THEN amount_dbl ELSE NULL END
    AS DECIMAL(18,2))                                   AS amount,
    outcome,
    failure_code,
    (outcome = 'confirmed')                             AS is_confirmed,
    _ingested_at
FROM deduped
WHERE _rn = 1;


-- -----------------------------------------------------------------------------
-- 2.4 silver_orders_clean
-- FIX: Same DOUBLE-in-CTE pattern for execution_price, fee_amount, quantity.
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS silver_orders_clean;
CREATE TABLE silver_orders_clean AS
WITH typed AS (
    SELECT
        user_id,
        TRIM(order_id)                                  AS order_id,
        TRY_CAST(order_timestamp AS TIMESTAMP)          AS order_timestamp,
        TRIM(asset_id)                                  AS asset_id,
        LOWER(TRIM(asset_class))                        AS asset_class,
        LOWER(TRIM(order_type))                         AS order_type,
        TRY_CAST(quantity        AS DOUBLE)             AS quantity_dbl,
        LOWER(TRIM(side))                               AS side,
        LOWER(TRIM(order_status))                       AS order_status,
        TRY_CAST(execution_price AS DOUBLE)             AS execution_price_dbl,
        TRY_CAST(fee_amount      AS DOUBLE)             AS fee_amount_dbl,
        _ingested_at
    FROM bronze_orders_raw
    WHERE user_id IS NOT NULL
      AND order_id IS NOT NULL
),
deduped AS (
    SELECT *,
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY order_timestamp ASC
        )                                               AS _rn
    FROM typed
    WHERE order_timestamp IS NOT NULL
      AND order_status IN ('confirmed','abandoned_review')
)
SELECT
    user_id,
    order_id,
    order_timestamp,
    asset_id,
    asset_class,
    order_type,
    -- Cast to DECIMAL at table boundary
    CAST(quantity_dbl        AS DECIMAL(18,4))          AS quantity,
    side,
    order_status,
    CAST(execution_price_dbl AS DECIMAL(18,4))          AS execution_price,
    -- Exclude negative fees (refund records); NULL for non-executed orders is expected
    CAST(
        CASE WHEN fee_amount_dbl > 0 THEN fee_amount_dbl ELSE NULL END
    AS DECIMAL(18,2))                                   AS fee_amount,
    (order_status = 'confirmed')                        AS is_executed,
    _ingested_at
FROM deduped
WHERE _rn = 1;


-- -----------------------------------------------------------------------------
-- 2.5 silver_events_clean
-- Dedup on (user_id, event_name, event_timestamp, session_id)
-- Validated against known event taxonomy only
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS silver_events_clean;
CREATE TABLE silver_events_clean AS
WITH typed AS (
    SELECT
        user_id,
        LOWER(TRIM(event_name))                         AS event_name,
        TRY_CAST(event_timestamp AS TIMESTAMP)          AS event_timestamp,
        TRIM(session_id)                                AS session_id,
        LOWER(TRIM(device_type))                        AS device_type,
        LOWER(TRIM(platform))                           AS platform,
        LOWER(TRIM(channel_source))                     AS channel_source,
        TRIM(campaign_id)                               AS campaign_id,
        properties_json,
        _ingested_at
    FROM bronze_events_raw
    WHERE user_id IS NOT NULL
      AND event_name IS NOT NULL
),
deduped AS (
    SELECT *,
        ROW_NUMBER() OVER (
            PARTITION BY user_id, event_name, event_timestamp, session_id
            ORDER BY _ingested_at ASC
        )                                               AS _rn
    FROM typed
    WHERE event_timestamp IS NOT NULL
      AND event_name IN (
          'registration_start','registration_complete','page_load',
          'kyc_flow_start','kyc_submission','kyc_approved','kyc_rejected',
          'kyc_document_upload_fail',
          'deposit_cta_click','deposit_method_selected','deposit_amount_entered',
          'deposit_confirmed','deposit_fail',
          'order_ticket_open','order_type_selected','order_quantity_set',
          'order_review','order_review_abandon','order_submitted','order_confirmed',
          'asset_detail_view','asset_search','watchlist_created','portfolio_view',
          'price_alert_set','news_research_view','return_session'
      )
)
SELECT
    user_id, event_name, event_timestamp, session_id,
    device_type, platform, channel_source, campaign_id,
    properties_json, _ingested_at
FROM deduped
WHERE _rn = 1;


-- -----------------------------------------------------------------------------
-- 2.6 silver_sessions_clean
-- Sessionized view aggregated from silver_events_clean
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS silver_sessions_clean;
CREATE TABLE silver_sessions_clean AS
SELECT
    session_id,
    user_id,
    MIN(event_timestamp)                                AS session_start_ts,
    MAX(event_timestamp)                                AS session_end_ts,
    GREATEST(0,
        EPOCH(MAX(event_timestamp)) - EPOCH(MIN(event_timestamp))
    )                                                   AS session_duration_seconds,
    COUNT(*)                                            AS event_count,
    MODE(device_type)                                   AS device_type,
    MODE(platform)                                      AS platform,
    MAX(CASE WHEN event_name = 'registration_complete'  THEN 1 ELSE 0 END) = 1 AS has_registration_event,
    MAX(CASE WHEN event_name LIKE 'kyc%'               THEN 1 ELSE 0 END) = 1 AS has_kyc_event,
    MAX(CASE WHEN event_name LIKE 'deposit%'           THEN 1 ELSE 0 END) = 1 AS has_deposit_event,
    MAX(CASE WHEN event_name LIKE 'order%'             THEN 1 ELSE 0 END) = 1 AS has_trade_event,
    CURRENT_TIMESTAMP                                   AS _ingested_at
FROM silver_events_clean
WHERE session_id IS NOT NULL AND session_id <> ''
GROUP BY session_id, user_id;


-- -----------------------------------------------------------------------------
-- 2.7 silver_acquisition_clean
-- FIX: TRY_CAST spend to DOUBLE then cast to DECIMAL at table boundary
-- -----------------------------------------------------------------------------
DROP TABLE IF EXISTS silver_acquisition_clean;
CREATE TABLE silver_acquisition_clean AS
SELECT
    LOWER(TRIM(channel))                                AS channel,
    TRIM(campaign_id)                                   AS campaign_id,
    TRY_CAST(date AS DATE)                              AS date,
    TRY_CAST(impressions AS BIGINT)                     AS impressions,
    TRY_CAST(clicks AS INTEGER)                         AS clicks,
    CAST(TRY_CAST(spend AS DOUBLE) AS DECIMAL(18,2))    AS spend,
    CURRENT_TIMESTAMP                                   AS _ingested_at
FROM bronze_acquisition_raw
WHERE channel IS NOT NULL
  AND campaign_id IS NOT NULL
  AND TRY_CAST(date AS DATE) IS NOT NULL
  AND TRY_CAST(spend AS DOUBLE) > 0;


-- =============================================================================
-- SECTION 3: GOLD LAYER — Analytical marts
-- =============================================================================

-- =============================================================================
-- GOLD MART 1: mart_funnel
-- Grain: 1 row per user_id
-- =============================================================================

DROP TABLE IF EXISTS mart_funnel;
CREATE TABLE mart_funnel AS
WITH user_base AS (
    SELECT
        user_id, registration_timestamp, acquisition_channel,
        campaign_id, device_at_registration, region,
        investor_profile_type, referral_flag, cohort_month, cohort_week
    FROM silver_users_clean
),
kyc_milestones AS (
    SELECT
        user_id,
        MIN(step_timestamp)                             AS kyc_started_at,
        MAX(CASE WHEN is_approved THEN step_timestamp ELSE NULL END) AS kyc_approved_at
    FROM silver_kyc_clean
    GROUP BY user_id
),
deposit_milestones AS (
    SELECT
        user_id,
        MIN(attempt_timestamp)                          AS first_deposit_attempt_at,
        MIN(CASE WHEN is_confirmed THEN attempt_timestamp ELSE NULL END) AS first_funded_at,
        SUM(CASE WHEN is_confirmed THEN COALESCE(CAST(amount AS DOUBLE), 0.0) ELSE 0.0 END) AS total_deposit_amount_dbl,
        COUNT(CASE WHEN is_confirmed THEN 1 END)        AS confirmed_deposit_count
    FROM silver_deposits_clean
    GROUP BY user_id
),
trade_milestones AS (
    SELECT
        user_id,
        MIN(CASE WHEN is_executed THEN order_timestamp ELSE NULL END) AS first_trade_at,
        MAX(CASE WHEN is_executed THEN order_timestamp ELSE NULL END) AS last_trade_at,
        COUNT(CASE WHEN is_executed THEN 1 END)         AS total_confirmed_trades
    FROM silver_orders_clean
    GROUP BY user_id
),
-- Retention activity: union of events and confirmed orders
retention_activity AS (
    SELECT user_id, event_timestamp AS activity_ts FROM silver_events_clean
    UNION ALL
    SELECT user_id, order_timestamp AS activity_ts FROM silver_orders_clean WHERE is_executed
),
user_retention AS (
    SELECT
        t.user_id,
        t.first_trade_at,
        MAX(CASE WHEN a.activity_ts > t.first_trade_at
                  AND a.activity_ts <= t.first_trade_at + INTERVAL '1 day'
                 THEN 1 ELSE 0 END) = 1                AS is_retained_d1,
        MAX(CASE WHEN a.activity_ts > t.first_trade_at
                  AND a.activity_ts <= t.first_trade_at + INTERVAL '7 days'
                 THEN 1 ELSE 0 END) = 1                AS is_retained_d7,
        MAX(CASE WHEN a.activity_ts > t.first_trade_at
                  AND a.activity_ts <= t.first_trade_at + INTERVAL '30 days'
                 THEN 1 ELSE 0 END) = 1                AS is_retained_d30
    FROM trade_milestones t
    LEFT JOIN retention_activity a ON t.user_id = a.user_id
    WHERE t.first_trade_at IS NOT NULL
    GROUP BY t.user_id, t.first_trade_at
)
SELECT
    u.user_id,
    u.registration_timestamp,
    u.acquisition_channel,
    u.campaign_id,
    u.device_at_registration,
    u.region,
    u.investor_profile_type,
    u.referral_flag,
    u.cohort_month,
    u.cohort_week,
    -- Stage flags
    TRUE                                                AS is_registered,
    (k.user_id IS NOT NULL)                             AS is_kyc_started,
    (k.kyc_approved_at IS NOT NULL)                     AS is_kyc_approved,
    (d.first_deposit_attempt_at IS NOT NULL)            AS is_deposit_attempted,
    (d.first_funded_at IS NOT NULL)                     AS is_funded,
    (tr.first_trade_at IS NOT NULL)                     AS is_first_trade,
    -- Stage timestamps
    k.kyc_started_at,
    k.kyc_approved_at,
    d.first_deposit_attempt_at,
    d.first_funded_at,
    CAST(COALESCE(d.total_deposit_amount_dbl, 0.0) AS DECIMAL(18,2)) AS total_deposit_amount,
    tr.first_trade_at,
    tr.last_trade_at,
    COALESCE(tr.total_confirmed_trades, 0)              AS total_confirmed_trades,
    -- Time-to-stage metrics (hours)
    ROUND((EPOCH(k.kyc_started_at) - EPOCH(u.registration_timestamp)) / 3600.0, 2) AS hours_reg_to_kyc_start,
    ROUND((EPOCH(k.kyc_approved_at) - EPOCH(k.kyc_started_at)) / 3600.0, 2)        AS hours_kyc_start_to_approval,
    ROUND((EPOCH(d.first_funded_at) - EPOCH(k.kyc_approved_at)) / 3600.0, 2)       AS hours_kyc_to_first_deposit,
    ROUND((EPOCH(tr.first_trade_at) - EPOCH(d.first_funded_at)) / 3600.0, 2)       AS hours_deposit_to_first_trade,
    -- Retention flags
    COALESCE(r.is_retained_d1,  FALSE)                  AS is_retained_d1,
    COALESCE(r.is_retained_d7,  FALSE)                  AS is_retained_d7,
    COALESCE(r.is_retained_d30, FALSE)                  AS is_retained_d30
FROM user_base u
LEFT JOIN kyc_milestones    k  ON u.user_id = k.user_id
LEFT JOIN deposit_milestones d  ON u.user_id = d.user_id
LEFT JOIN trade_milestones   tr ON u.user_id = tr.user_id
LEFT JOIN user_retention     r  ON u.user_id = r.user_id;


-- =============================================================================
-- GOLD MART 2: mart_channel_economics
-- Grain: 1 row per channel × campaign_id × cohort_month
-- =============================================================================

DROP TABLE IF EXISTS mart_channel_economics;
CREATE TABLE mart_channel_economics AS
WITH funnel_agg AS (
    SELECT
        acquisition_channel                             AS channel,
        COALESCE(campaign_id, 'unknown')                AS campaign_id,
        cohort_month,
        COUNT(user_id)                                  AS total_registrations,
        SUM(CASE WHEN is_kyc_approved THEN 1 ELSE 0 END) AS total_kyc_approved,
        SUM(CASE WHEN is_funded       THEN 1 ELSE 0 END) AS total_funded,
        SUM(CASE WHEN is_first_trade  THEN 1 ELSE 0 END) AS total_activated,
        SUM(CASE WHEN is_retained_d7  THEN 1 ELSE 0 END) AS total_retained_d7,
        SUM(CASE WHEN is_retained_d30 THEN 1 ELSE 0 END) AS total_retained_d30
    FROM mart_funnel
    GROUP BY acquisition_channel, campaign_id, cohort_month
),
revenue_agg AS (
    SELECT
        u.acquisition_channel                           AS channel,
        COALESCE(u.campaign_id, 'unknown')              AS campaign_id,
        u.cohort_month,
        SUM(COALESCE(CAST(o.fee_amount AS DOUBLE), 0.0)) AS total_revenue_dbl
    FROM silver_users_clean u
    LEFT JOIN silver_orders_clean o ON u.user_id = o.user_id AND o.is_executed
    GROUP BY u.acquisition_channel, u.campaign_id, u.cohort_month
),
spend_agg AS (
    SELECT
        channel,
        campaign_id,
        DATE_TRUNC('month', date)                       AS cohort_month,
        SUM(CAST(spend AS DOUBLE))                      AS total_spend_dbl,
        SUM(impressions)                                AS total_impressions,
        SUM(clicks)                                     AS total_clicks
    FROM silver_acquisition_clean
    GROUP BY channel, campaign_id, DATE_TRUNC('month', date)
)
SELECT
    f.channel,
    f.campaign_id,
    f.cohort_month,
    -- Funnel volumes
    f.total_registrations,
    f.total_kyc_approved,
    f.total_funded,
    f.total_activated,
    f.total_retained_d7,
    f.total_retained_d30,
    -- Spend & media
    CAST(COALESCE(s.total_spend_dbl, 0.0) AS DECIMAL(18,2))   AS total_spend,
    COALESCE(s.total_impressions, 0)                           AS total_impressions,
    COALESCE(s.total_clicks, 0)                                AS total_clicks,
    -- Revenue
    CAST(COALESCE(r.total_revenue_dbl, 0.0) AS DECIMAL(18,2)) AS total_revenue,
    -- Funnel conversion rates
    ROUND(f.total_kyc_approved * 100.0 / NULLIF(f.total_registrations, 0), 2) AS kyc_rate_pct,
    ROUND(f.total_funded       * 100.0 / NULLIF(f.total_kyc_approved, 0),  2) AS funding_rate_pct,
    ROUND(f.total_activated    * 100.0 / NULLIF(f.total_funded, 0),        2) AS activation_rate_pct,
    ROUND(f.total_retained_d7  * 100.0 / NULLIF(f.total_activated, 0),    2)  AS d7_retention_rate_pct,
    -- Marketing economics
    ROUND(COALESCE(s.total_spend_dbl,0) / NULLIF(f.total_registrations,0), 2) AS cac,
    ROUND(COALESCE(s.total_spend_dbl,0) / NULLIF(f.total_activated,0),     2) AS cpft,
    ROUND(COALESCE(r.total_revenue_dbl,0) / NULLIF(COALESCE(s.total_spend_dbl,0), 0), 4) AS roas,
    ROUND(COALESCE(r.total_revenue_dbl,0) / NULLIF(f.total_funded,0),      2) AS revenue_per_funded_user,
    ROUND(COALESCE(r.total_revenue_dbl,0) / NULLIF(f.total_activated,0),   2) AS revenue_per_activated_user,
    ROUND(COALESCE(s.total_clicks,0) * 100.0 / NULLIF(COALESCE(s.total_impressions,0), 0), 4) AS ctr_pct
FROM funnel_agg f
LEFT JOIN revenue_agg r ON f.channel = r.channel AND f.campaign_id = r.campaign_id AND f.cohort_month = r.cohort_month
LEFT JOIN spend_agg   s ON f.channel = s.channel AND f.campaign_id = s.campaign_id AND f.cohort_month = s.cohort_month;


-- =============================================================================
-- GOLD MART 3: mart_retention
-- Grain: 1 row per user_id
-- =============================================================================

DROP TABLE IF EXISTS mart_retention;
CREATE TABLE mart_retention AS
WITH trade_history AS (
    SELECT
        user_id, order_timestamp,
        ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY order_timestamp ASC) AS trade_rank
    FROM silver_orders_clean
    WHERE is_executed
),
trade_gaps AS (
    SELECT
        t1.user_id,
        DATEDIFF('day', t1.order_timestamp, t2.order_timestamp) AS days_between
    FROM trade_history t1
    JOIN trade_history t2
        ON t1.user_id = t2.user_id AND t2.trade_rank = t1.trade_rank + 1
),
trade_summary AS (
    SELECT
        user_id,
        COUNT(*)                                        AS total_trades,
        COUNT(DISTINCT CAST(order_timestamp AS DATE))   AS total_trade_days,
        MIN(order_timestamp)                            AS first_trade_at,
        MAX(order_timestamp)                            AS last_trade_at,
        (COUNT(*) > 1)                                  AS repeat_trade_flag
    FROM silver_orders_clean
    WHERE is_executed
    GROUP BY user_id
),
avg_gaps AS (
    SELECT user_id, ROUND(AVG(days_between), 1) AS avg_days_between_trades
    FROM trade_gaps
    GROUP BY user_id
)
SELECT
    u.user_id,
    u.acquisition_channel,
    u.cohort_month,
    u.cohort_week,
    u.investor_profile_type,
    u.device_at_registration,
    (ts.user_id IS NOT NULL)                            AS is_activated,
    ts.first_trade_at,
    ts.last_trade_at,
    COALESCE(ts.total_trades, 0)                        AS total_trades,
    COALESCE(ts.total_trade_days, 0)                    AS total_trade_days,
    COALESCE(ts.repeat_trade_flag, FALSE)               AS repeat_trade_flag,
    ag.avg_days_between_trades,
    COALESCE(f.is_retained_d1,  FALSE)                  AS is_retained_d1,
    COALESCE(f.is_retained_d7,  FALSE)                  AS is_retained_d7,
    COALESCE(f.is_retained_d30, FALSE)                  AS is_retained_d30,
    DATEDIFF('day', u.registration_timestamp, ts.first_trade_at) AS days_reg_to_first_trade,
    DATEDIFF('day', ts.first_trade_at, ts.last_trade_at)         AS trading_lifespan_days
FROM silver_users_clean u
LEFT JOIN trade_summary  ts ON u.user_id = ts.user_id
LEFT JOIN avg_gaps       ag ON u.user_id = ag.user_id
LEFT JOIN mart_funnel     f ON u.user_id = f.user_id;


-- =============================================================================
-- GOLD MART 4: mart_behavior_segments
-- Grain: 1 row per user_id
-- =============================================================================

DROP TABLE IF EXISTS mart_behavior_segments;
CREATE TABLE mart_behavior_segments AS
WITH user_events AS (
    SELECT
        user_id,
        COUNT(DISTINCT session_id)                      AS total_sessions,
        COUNT(DISTINCT CASE WHEN event_name = 'asset_detail_view'
            THEN event_timestamp::VARCHAR END)          AS assets_viewed,
        MAX(CASE WHEN event_name = 'watchlist_created'  THEN 1 ELSE 0 END) AS watchlist_created_flag,
        SUM(CASE WHEN event_name = 'order_review_abandon' THEN 1 ELSE 0 END) AS order_review_abandons,
        MAX(CASE WHEN event_name = 'asset_search'       THEN 1 ELSE 0 END) AS has_used_search,
        MAX(CASE WHEN event_name = 'price_alert_set'    THEN 1 ELSE 0 END) AS has_set_price_alert,
        MAX(CASE WHEN event_name = 'portfolio_view'     THEN 1 ELSE 0 END) AS has_viewed_portfolio,
        MODE(device_type)                               AS preferred_device,
        ROUND(
            SUM(CASE WHEN device_type = 'mobile' THEN 1 ELSE 0 END) * 100.0
            / NULLIF(COUNT(*), 0), 1
        )                                               AS mobile_event_pct
    FROM silver_events_clean
    GROUP BY user_id
),
sessions_before_deposit AS (
    SELECT e.user_id, COUNT(DISTINCT e.session_id) AS sessions_before_deposit
    FROM silver_events_clean e
    JOIN mart_funnel f ON e.user_id = f.user_id
    WHERE f.first_deposit_attempt_at IS NOT NULL
      AND e.event_timestamp < f.first_deposit_attempt_at
    GROUP BY e.user_id
),
sessions_before_trade AS (
    SELECT e.user_id, COUNT(DISTINCT e.session_id) AS sessions_before_first_trade
    FROM silver_events_clean e
    JOIN mart_funnel f ON e.user_id = f.user_id
    WHERE f.first_trade_at IS NOT NULL
      AND e.event_timestamp < f.first_trade_at
    GROUP BY e.user_id
),
avg_session_dur AS (
    SELECT user_id,
           ROUND(AVG(session_duration_seconds), 0)      AS avg_session_duration_seconds
    FROM silver_sessions_clean
    GROUP BY user_id
)
SELECT
    u.user_id,
    u.acquisition_channel,
    u.investor_profile_type,
    u.device_at_registration,
    u.cohort_month,
    COALESCE(ue.total_sessions, 0)                      AS total_sessions,
    COALESCE(sbd.sessions_before_deposit, 0)            AS sessions_before_deposit,
    COALESCE(sbt.sessions_before_first_trade, 0)        AS sessions_before_first_trade,
    asd.avg_session_duration_seconds,
    COALESCE(ue.assets_viewed, 0)                       AS assets_viewed,
    (COALESCE(ue.watchlist_created_flag, 0) = 1)        AS watchlist_created_flag,
    COALESCE(ue.order_review_abandons, 0)               AS order_review_abandons,
    (COALESCE(ue.has_used_search, 0) = 1)               AS has_used_search,
    (COALESCE(ue.has_set_price_alert, 0) = 1)           AS has_set_price_alert,
    (COALESCE(ue.has_viewed_portfolio, 0) = 1)          AS has_viewed_portfolio,
    COALESCE(ue.preferred_device, u.device_at_registration) AS preferred_device,
    COALESCE(ue.mobile_event_pct, 0)                    AS mobile_event_pct,
    COALESCE(f.is_funded, FALSE)                        AS is_funded,
    COALESCE(f.is_first_trade, FALSE)                   AS is_first_trade,
    COALESCE(f.is_retained_d7, FALSE)                   AS is_retained_d7
FROM silver_users_clean u
LEFT JOIN user_events              ue  ON u.user_id = ue.user_id
LEFT JOIN sessions_before_deposit  sbd ON u.user_id = sbd.user_id
LEFT JOIN sessions_before_trade    sbt ON u.user_id = sbt.user_id
LEFT JOIN avg_session_dur          asd ON u.user_id = asd.user_id
LEFT JOIN mart_funnel               f  ON u.user_id = f.user_id;


-- =============================================================================
-- GOLD MART 5: mart_revenue
-- Grain: 1 row per user_id
-- =============================================================================

DROP TABLE IF EXISTS mart_revenue;
CREATE TABLE mart_revenue AS
WITH order_revenue AS (
    SELECT
        user_id,
        SUM(COALESCE(CAST(fee_amount AS DOUBLE), 0.0))  AS total_fees_dbl,
        COUNT(CASE WHEN is_executed THEN 1 END)         AS total_trades,
        COUNT(DISTINCT CAST(order_timestamp AS DATE))   AS trading_days,
        MIN(CASE WHEN is_executed THEN order_timestamp ELSE NULL END) AS first_trade_at,
        MAX(CASE WHEN is_executed THEN order_timestamp ELSE NULL END) AS last_trade_at,
        COUNT(DISTINCT CASE WHEN is_executed THEN asset_class END)    AS asset_classes_traded,
        MODE(CASE WHEN is_executed THEN asset_class END)              AS top_asset_class
    FROM silver_orders_clean
    GROUP BY user_id
),
deposit_revenue AS (
    SELECT
        user_id,
        SUM(COALESCE(CAST(amount AS DOUBLE), 0.0))      AS total_deposit_dbl,
        COUNT(CASE WHEN is_confirmed THEN 1 END)        AS confirmed_deposits
    FROM silver_deposits_clean
    GROUP BY user_id
)
SELECT
    u.user_id,
    u.acquisition_channel,
    u.cohort_month,
    u.investor_profile_type,
    CAST(COALESCE(o.total_fees_dbl, 0.0)    AS DECIMAL(18,2)) AS total_fees_paid,
    COALESCE(o.total_trades, 0)                                AS total_trades,
    COALESCE(o.trading_days, 0)                                AS trading_days,
    o.first_trade_at,
    o.last_trade_at,
    COALESCE(o.asset_classes_traded, 0)                        AS asset_classes_traded,
    o.top_asset_class,
    CAST(COALESCE(d.total_deposit_dbl, 0.0) AS DECIMAL(18,2)) AS total_deposit_amount,
    COALESCE(d.confirmed_deposits, 0)                          AS confirmed_deposits,
    (COALESCE(o.total_fees_dbl, 0.0) > 0)                     AS is_paying_user,
    CAST(
        ROUND(COALESCE(o.total_fees_dbl,0.0) / NULLIF(o.total_trades,0), 2)
    AS DECIMAL(18,2))                                          AS avg_fee_per_trade,
    DATEDIFF('day', u.registration_timestamp, o.last_trade_at) AS days_as_customer,
    CAST(COALESCE(o.total_fees_dbl, 0.0)    AS DECIMAL(18,2)) AS arpu_contribution
FROM silver_users_clean u
LEFT JOIN order_revenue   o ON u.user_id = o.user_id
LEFT JOIN deposit_revenue d ON u.user_id = d.user_id;


-- =============================================================================
-- SECTION 4: EXPORT SILVER TO CSV
-- =============================================================================

COPY silver_users_clean       TO 'data/silver/silver_users_clean.csv'       (HEADER, DELIMITER ',');
COPY silver_kyc_clean         TO 'data/silver/silver_kyc_clean.csv'         (HEADER, DELIMITER ',');
COPY silver_deposits_clean    TO 'data/silver/silver_deposits_clean.csv'    (HEADER, DELIMITER ',');
COPY silver_orders_clean      TO 'data/silver/silver_orders_clean.csv'      (HEADER, DELIMITER ',');
COPY silver_events_clean      TO 'data/silver/silver_events_clean.csv'      (HEADER, DELIMITER ',');
COPY silver_sessions_clean    TO 'data/silver/silver_sessions_clean.csv'    (HEADER, DELIMITER ',');
COPY silver_acquisition_clean TO 'data/silver/silver_acquisition_clean.csv' (HEADER, DELIMITER ',');


-- =============================================================================
-- SECTION 5: EXPORT GOLD MARTS TO CSV
-- =============================================================================

COPY mart_funnel            TO 'data/gold/mart_funnel.csv'            (HEADER, DELIMITER ',');
COPY mart_channel_economics TO 'data/gold/mart_channel_economics.csv' (HEADER, DELIMITER ',');
COPY mart_retention         TO 'data/gold/mart_retention.csv'         (HEADER, DELIMITER ',');
COPY mart_behavior_segments TO 'data/gold/mart_behavior_segments.csv' (HEADER, DELIMITER ',');
COPY mart_revenue           TO 'data/gold/mart_revenue.csv'           (HEADER, DELIMITER ',');


-- =============================================================================
-- SECTION 6: VALIDATION QUERIES
-- =============================================================================

-- V1: Row counts across all layers
SELECT 'bronze_users_raw'        AS tbl, COUNT(*) AS n FROM bronze_users_raw        UNION ALL
SELECT 'bronze_kyc_raw',                 COUNT(*) FROM bronze_kyc_raw               UNION ALL
SELECT 'bronze_deposits_raw',            COUNT(*) FROM bronze_deposits_raw           UNION ALL
SELECT 'bronze_orders_raw',              COUNT(*) FROM bronze_orders_raw             UNION ALL
SELECT 'bronze_events_raw',              COUNT(*) FROM bronze_events_raw             UNION ALL
SELECT 'bronze_acquisition_raw',         COUNT(*) FROM bronze_acquisition_raw        UNION ALL
SELECT 'silver_users_clean',             COUNT(*) FROM silver_users_clean            UNION ALL
SELECT 'silver_kyc_clean',               COUNT(*) FROM silver_kyc_clean              UNION ALL
SELECT 'silver_deposits_clean',          COUNT(*) FROM silver_deposits_clean         UNION ALL
SELECT 'silver_orders_clean',            COUNT(*) FROM silver_orders_clean           UNION ALL
SELECT 'silver_events_clean',            COUNT(*) FROM silver_events_clean           UNION ALL
SELECT 'silver_sessions_clean',          COUNT(*) FROM silver_sessions_clean         UNION ALL
SELECT 'silver_acquisition_clean',       COUNT(*) FROM silver_acquisition_clean      UNION ALL
SELECT 'mart_funnel',                    COUNT(*) FROM mart_funnel                   UNION ALL
SELECT 'mart_channel_economics',         COUNT(*) FROM mart_channel_economics        UNION ALL
SELECT 'mart_retention',                 COUNT(*) FROM mart_retention                UNION ALL
SELECT 'mart_behavior_segments',         COUNT(*) FROM mart_behavior_segments        UNION ALL
SELECT 'mart_revenue',                   COUNT(*) FROM mart_revenue;

-- V2: Platform KPI spot-check
SELECT
    COUNT(*)                                                AS total_registered,
    SUM(CASE WHEN is_kyc_approved THEN 1 ELSE 0 END)       AS kyc_approved,
    SUM(CASE WHEN is_funded       THEN 1 ELSE 0 END)       AS funded,
    SUM(CASE WHEN is_first_trade  THEN 1 ELSE 0 END)       AS first_trade,
    SUM(CASE WHEN is_retained_d7  THEN 1 ELSE 0 END)       AS retained_d7,
    ROUND(SUM(CASE WHEN is_kyc_approved THEN 1.0 ELSE 0.0 END)*100/COUNT(*),1) AS kyc_rate_pct,
    ROUND(SUM(CASE WHEN is_funded THEN 1.0 ELSE 0.0 END)*100
          /NULLIF(SUM(CASE WHEN is_kyc_approved THEN 1 ELSE 0 END),0),1)       AS funding_rate_pct,
    ROUND(SUM(CASE WHEN is_first_trade THEN 1.0 ELSE 0.0 END)*100
          /NULLIF(SUM(CASE WHEN is_funded THEN 1 ELSE 0 END),0),1)             AS activation_rate_pct
FROM mart_funnel;

-- V3: Revenue summary
SELECT
    COUNT(DISTINCT user_id)                                 AS total_users,
    COUNT(DISTINCT CASE WHEN is_paying_user THEN user_id END) AS paying_users,
    SUM(total_fees_paid)                                    AS total_revenue,
    ROUND(SUM(total_fees_paid)/NULLIF(COUNT(DISTINCT user_id),0),2) AS arpu,
    ROUND(SUM(total_fees_paid)/NULLIF(COUNT(DISTINCT CASE WHEN is_paying_user THEN user_id END),0),2) AS arppu
FROM mart_revenue;

-- =============================================================================
-- END build_warehouse.sql
-- =============================================================================