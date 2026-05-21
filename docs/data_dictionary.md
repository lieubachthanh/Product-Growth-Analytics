# Enterprise Data Dictionary
## Retail Trading Platform | Product Growth Analytics Initiative
### Classification: Internal Analytics Engineering 

---

> **Governance Note:** This dictionary is the authoritative column-level reference
> for all warehouse tables. Every column, its type, nullability, transformation
> origin, and downstream analytical usage is documented here. No column may be
> added to production without a corresponding entry in this document.

---

## TABLE: silver_users_clean

**Layer:** Silver | **Grain:** 1 row per unique registered user
**Source:** bronze_users_raw → deduplication on user_id

| Column                  | Type      | Nullable | Business Meaning | Transformation | Example | DQ Risks | Downstream Usage |
|-------------------------|-----------|----------|------------------|----------------|---------|----------|-----------------|
| user_id                 | VARCHAR   | NO       | Unique platform user identifier, assigned at registration | Direct from source; validated non-null | U000001 | NULL user_ids indicate ingestion failure | PK for all user-grain joins |
| registration_timestamp  | TIMESTAMP | NO       | Exact UTC datetime the user completed account registration | Cast from VARCHAR; invalid strings set to NULL → record excluded | 2024-05-11 11:41:55 | Future-dated registrations; non-ISO format strings | Cohort definition; time-to-stage calculations |
| acquisition_channel     | VARCHAR   | YES      | Marketing channel through which user was acquired | Lowercased, trimmed; NULL for missing | paid_social | Mixed case ('Paid_Social'); typos; NULL organic users | CAC calculation; channel segmentation |
| campaign_id             | VARCHAR   | YES      | Specific campaign identifier linked to acquisition_spend | Trimmed; NULL if not tracked | PAI-25016 | Orphaned campaign_ids with no spend record | JOIN to acquisition_spend for ROAS |
| device_at_registration  | VARCHAR   | YES      | Device type used at registration | Lowercased; mapped to: mobile / desktop / tablet | mobile | 'Phone' vs 'mobile' inconsistency | Device-based funnel segmentation |
| region                  | VARCHAR   | YES      | Geographic region code for the user | Trimmed uppercase; format: CC-SS (country-state) | US-MA | Inconsistent formats; NULL for non-US | Regional funnel analysis |
| investor_profile_type   | VARCHAR   | YES      | Self-reported investor classification at signup | Lowercased; allowlist: beginner, passive_investor, active_trader | beginner | Free-text entries from old form versions | Behavioral segmentation |
| referral_flag           | BOOLEAN   | YES      | Whether user arrived via referral program | Cast from 0/1 VARCHAR to BOOLEAN | true | Non-0/1 values (rare) | Referral channel analysis |
| cohort_month            | DATE      | NO       | First day of registration month (for cohort grouping) | DATE_TRUNC('month', registration_timestamp) | 2024-05-01 | Relies on clean registration_timestamp | Cohort-based retention analytics |
| cohort_week             | DATE      | NO       | First day of registration week | DATE_TRUNC('week', registration_timestamp) | 2024-05-06 | Same as cohort_month | Weekly cohort retention curves |
| _ingested_at            | TIMESTAMP | NO       | When this record was loaded to Bronze | Set by pipeline at ingestion time | 2024-05-11 12:00:00 | Clock skew between systems | Audit, pipeline debugging |
| _source_file            | VARCHAR   | NO       | Source CSV filename for data lineage | Hardcoded by pipeline | users_raw.csv | None | Lineage tracking |

---

## TABLE: silver_kyc_clean

**Layer:** Silver | **Grain:** 1 row per user × kyc_step (latest outcome per step)
**Source:** bronze_kyc_raw → dedup on (user_id, kyc_step), keep latest step_timestamp

| Column               | Type      | Nullable | Business Meaning | Transformation | Example | DQ Risks | Downstream Usage |
|----------------------|-----------|----------|------------------|----------------|---------|----------|-----------------|
| user_id              | VARCHAR   | NO       | User this KYC step belongs to | Direct from source | U000001 | Orphaned user_ids not in users table | FK to silver_users_clean |
| kyc_step             | VARCHAR   | NO       | Which step in the 6-stage KYC process | Validated against allowlist; unknown steps flagged | personal_info | Typos; unknown step names from new flows | Step-by-step funnel analysis |
| step_timestamp       | TIMESTAMP | NO       | When this step was completed/attempted | Cast from VARCHAR; invalid → excluded | 2024-05-11 11:48:50 | Future timestamps; pre-registration timestamps | Time-to-KYC metrics |
| outcome              | VARCHAR   | NO       | Result of this KYC step | Validated: success / fail / pending | success | NULL outcomes; unexpected values | KYC Approval Rate calculation |
| failure_reason       | VARCHAR   | YES      | Reason code when outcome = fail | NULL when success/pending; trimmed | document_mismatch | Inconsistent reason codes over time | KYC drop-off root cause analysis |
| is_final_step        | BOOLEAN   | NO       | Whether this is the final_submission step | kyc_step = 'final_submission' | true | None | KYC completion flag |
| is_approved          | BOOLEAN   | NO       | Whether this user's final step succeeded | kyc_step = 'final_submission' AND outcome = 'success' | true | Users with no final_submission row = not approved | KYC Approval Rate numerator |
| step_sequence        | INTEGER   | NO       | Numeric order of this step (1-6) | Mapped: personal_info=1 ... final_submission=6 | 1 | New steps added to flow without dictionary update | Funnel drop-off by step analysis |
| _ingested_at         | TIMESTAMP | NO       | Pipeline load timestamp | Set by pipeline | 2024-05-12 00:00:00 | None | Audit |

---

## TABLE: silver_deposits_clean

**Layer:** Silver | **Grain:** 1 row per deposit_id
**Source:** bronze_deposits_raw → type casting, amount validation

| Column              | Type      | Nullable | Business Meaning | Transformation | Example | DQ Risks | Downstream Usage |
|---------------------|-----------|----------|------------------|----------------|---------|----------|-----------------|
| deposit_id          | VARCHAR   | NO       | Unique deposit transaction identifier | Direct from source; validated non-null | DEP-6989a963292c | Duplicate deposit_ids (rare payment gateway duplicates) | PK; prevents double-counting funded users |
| user_id             | VARCHAR   | NO       | User who made this deposit | Direct from source | U000008 | Orphaned deposit_ids | FK to silver_users_clean |
| attempt_timestamp   | TIMESTAMP | NO       | When deposit was initiated | Cast from VARCHAR | 2024-11-21 09:58:42 | Failed casts → excluded | Time-to-fund; deposit funnel analysis |
| method              | VARCHAR   | YES      | Payment method used | Lowercased, trimmed | wire | NULL method = incomplete attempt | Deposit method success rate analysis |
| amount              | DECIMAL   | YES      | Deposit amount in USD | Cast from VARCHAR; negative/zero amounts excluded | 246.09 | NULL amounts for failed deposits; negative test values | Total deposit volume; LTV approximation |
| outcome             | VARCHAR   | NO       | Deposit result | Validated: confirmed / fail | confirmed | NULL outcome records | Funding Rate; is_funded flag |
| failure_code        | VARCHAR   | YES      | Reason for deposit failure | NULL when outcome = confirmed | limit_exceeded | Inconsistent codes across payment providers | Deposit failure root cause analysis |
| is_confirmed        | BOOLEAN   | NO       | Whether deposit succeeded | outcome = 'confirmed' | true | None | Funding Rate numerator |
| _ingested_at        | TIMESTAMP | NO       | Pipeline load timestamp | Set by pipeline | 2024-11-21 10:00:00 | None | Audit |

---

## TABLE: silver_orders_clean

**Layer:** Silver | **Grain:** 1 row per order_id
**Source:** bronze_orders_raw → type casting, execution flag derivation

| Column            | Type      | Nullable | Business Meaning | Transformation | Example | DQ Risks | Downstream Usage |
|-------------------|-----------|----------|------------------|----------------|---------|----------|-----------------|
| order_id          | VARCHAR   | NO       | Unique trade order identifier | Direct from source | ORD-214fef8d2958 | Duplicate order_ids | PK for order-grain analytics |
| user_id           | VARCHAR   | NO       | User who placed this order | Direct from source | U000008 | Orphaned orders | FK to silver_users_clean |
| order_timestamp   | TIMESTAMP | NO       | When order was placed | Cast from VARCHAR | 2024-11-24 17:47:05 | Failed casts | First trade date; activation timestamp |
| asset_id          | VARCHAR   | YES      | Instrument ticker or identifier | Trimmed uppercase | TLT | NULL for test/invalid orders | Asset class analysis |
| asset_class       | VARCHAR   | YES      | Broad asset category | Lowercased; allowlist: equity/etf/crypto/options | etf | Mixed case; new asset classes | Asset class revenue split |
| order_type        | VARCHAR   | YES      | Order execution type | Lowercased: market / limit | limit | NULL order types | Trading behavior analysis |
| quantity          | DECIMAL   | YES      | Units ordered | Cast from VARCHAR; negative → excluded | 26.0 | NULL for abandoned orders | Volume analytics |
| side              | VARCHAR   | YES      | Trade direction | Lowercased: buy / sell | sell | NULL for abandoned | Buy/sell ratio analysis |
| order_status      | VARCHAR   | NO       | Final order outcome | Validated: confirmed / abandoned_review | abandoned_review | Unknown statuses | Activation; abandonment rate |
| execution_price   | DECIMAL   | YES      | Price at execution (null if not executed) | Cast from VARCHAR; NULL for abandoned | 94.50 | Non-null for abandoned (data error) | Revenue calculation (× fee_amount) |
| fee_amount        | DECIMAL   | YES      | Platform fee on this trade | Cast from VARCHAR; NULL for non-executed | 4.20 | Negative fees (refunds) need separate handling | ARPU; ARPPU; LTV; ROAS |
| is_executed       | BOOLEAN   | NO       | Whether order was confirmed/executed | order_status = 'confirmed' | true | None | First trade flag; trade count; revenue |
| _ingested_at      | TIMESTAMP | NO       | Pipeline load timestamp | Set by pipeline | 2024-11-24 18:00:00 | None | Audit |

---

## TABLE: silver_events_clean

**Layer:** Silver | **Grain:** 1 row per user × event_name × event_timestamp (deduplicated)
**Source:** bronze_events_raw → dedup on (user_id, event_name, event_timestamp, session_id)

| Column            | Type      | Nullable | Business Meaning | Transformation | Example | DQ Risks | Downstream Usage |
|-------------------|-----------|----------|------------------|----------------|---------|----------|-----------------|
| user_id           | VARCHAR   | NO       | User who triggered this event | Direct from source | U005115 | NULL user_ids | FK; behavioral analysis |
| event_name        | VARCHAR   | NO       | Behavioral event type | Lowercased, trimmed; validated against taxonomy | page_load | Unknown events from new features | Funnel event tracking; behavioral features |
| event_timestamp   | TIMESTAMP | NO       | When event occurred | Cast from VARCHAR | 2024-04-06 10:36:01 | Failed casts; clock skew | Event sequencing; retention windows |
| session_id        | VARCHAR   | YES      | Client session grouping identifier | Trimmed | SES-00005115 | NULL session_ids for server-side events | Sessionization |
| device_type       | VARCHAR   | YES      | Device at time of event | Lowercased: desktop / mobile | desktop | 'iPhone' not normalized to 'mobile' | Device segmentation |
| platform          | VARCHAR   | YES      | Platform at time of event | Lowercased: web / mobile | web | NULL platform | Platform analysis |
| channel_source    | VARCHAR   | YES      | Attribution channel for this event | Lowercased | organic | Inconsistent with users table channel | Event-level attribution |
| campaign_id       | VARCHAR   | YES      | Campaign for this event's session | Trimmed | ORG-71406 | NULL for organic/direct | Campaign-event attribution |
| properties_json   | VARCHAR   | YES      | JSON payload with event-specific metadata | Stored as-is; parsed only where needed | {"page": "registration"} | Malformed JSON; schema drift | Deep behavioral analysis (advanced) |
| _ingested_at      | TIMESTAMP | NO       | Pipeline load timestamp | Set by pipeline | 2024-04-06 11:00:00 | None | Audit |

---

## TABLE: silver_sessions_clean

**Layer:** Silver | **Grain:** 1 row per session_id
**Source:** Aggregated from silver_events_clean GROUP BY session_id

| Column                    | Type      | Nullable | Business Meaning | Transformation | Example | DQ Risks | Downstream Usage |
|---------------------------|-----------|----------|------------------|----------------|---------|----------|-----------------|
| session_id                | VARCHAR   | NO       | Unique session identifier | Direct from events; deduplicated | SES-00005115 | Duplicate session_ids across users (rare SDK bug) | PK for session-grain analysis |
| user_id                   | VARCHAR   | NO       | User who had this session | From events GROUP BY | U005115 | NULL user sessions (anonymous) | FK to users |
| session_start_ts          | TIMESTAMP | NO       | First event timestamp in session | MIN(event_timestamp) | 2024-04-06 10:36:01 | None | Session duration; behavioral timing |
| session_end_ts            | TIMESTAMP | NO       | Last event timestamp in session | MAX(event_timestamp) | 2024-04-06 10:58:30 | Same as start if single-event session | Session duration |
| session_duration_seconds  | INTEGER   | NO       | Session length in seconds | EPOCH(end - start) | 1349 | Negative duration (clock skew) | Avg session duration; engagement depth |
| event_count               | INTEGER   | NO       | Events fired in this session | COUNT(*) from events | 12 | Single-event sessions (bounces) | Session quality; engagement |
| device_type               | VARCHAR   | YES      | Device used in this session | MODE(device_type) from events | mobile | Multi-device sessions | Device-channel analysis |
| platform                  | VARCHAR   | YES      | Platform used | MODE(platform) | mobile | None | Platform performance |
| has_registration_event    | BOOLEAN   | NO       | Session contained a registration event | registration_complete IN events | false | None | Registration session identification |
| has_kyc_event             | BOOLEAN   | NO       | Session contained KYC activity | kyc_* events present | true | None | KYC engagement |
| has_deposit_event         | BOOLEAN   | NO       | Session contained deposit activity | deposit_* events present | false | None | Deposit behavior |
| has_trade_event           | BOOLEAN   | NO       | Session contained trading activity | order_* events present | false | None | Trading behavior |
| _ingested_at              | TIMESTAMP | NO       | Pipeline load timestamp | Set by pipeline | 2024-04-06 11:00:00 | None | Audit |

---

## TABLE: silver_acquisition_clean

**Layer:** Silver | **Grain:** 1 row per channel × campaign_id × date
**Source:** bronze_acquisition_raw → type casting, validation

| Column       | Type      | Nullable | Business Meaning | Transformation | Example | DQ Risks | Downstream Usage |
|--------------|-----------|----------|------------------|----------------|---------|----------|-----------------|
| channel      | VARCHAR   | NO       | Marketing channel | Lowercased, trimmed | paid_social | Inconsistent naming | CAC; ROAS by channel |
| campaign_id  | VARCHAR   | NO       | Specific campaign identifier | Trimmed | PAI-90169 | Orphaned campaigns (no users) | JOIN to users for attribution |
| date         | DATE      | NO       | Spend date | Cast from VARCHAR; invalid → excluded | 2024-01-01 | Future dates; missing dates | Daily spend tracking |
| impressions  | BIGINT    | YES      | Ad impressions served | Cast from VARCHAR; negative → NULL | 1132530 | Negative impressions | CPM calculation |
| clicks       | INTEGER   | YES      | Clicks on ad | Cast from VARCHAR; negative → NULL | 14581 | Click fraud inflation | CTR; click-to-registration |
| spend        | DECIMAL   | NO       | Total USD spend for this row | Cast from VARCHAR; negative/NULL → excluded | 9060.24 | Multi-currency (future risk) | CAC; CPFT; ROAS denominator |
| _ingested_at | TIMESTAMP | NO       | Pipeline load timestamp | Set by pipeline | 2024-01-01 01:00:00 | None | Audit |

---

## TABLE: mart_funnel

**Layer:** Gold | **Grain:** 1 row per user_id

| Column                         | Type      | Nullable | Business Meaning | Formula | Example |
|--------------------------------|-----------|----------|------------------|---------|---------|
| user_id                        | VARCHAR   | NO       | Unique user identifier | PK | U000001 |
| registration_timestamp         | TIMESTAMP | NO       | When user registered | From silver_users | 2024-05-11 11:41:55 |
| acquisition_channel            | VARCHAR   | YES      | Registration channel | From silver_users | referral |
| campaign_id                    | VARCHAR   | YES      | Registration campaign | From silver_users | REF-27680 |
| device_at_registration         | VARCHAR   | YES      | Registration device | From silver_users | mobile |
| region                         | VARCHAR   | YES      | User region | From silver_users | US-MA |
| investor_profile_type          | VARCHAR   | YES      | Investor profile | From silver_users | beginner |
| cohort_month                   | DATE      | NO       | Registration cohort (monthly) | DATE_TRUNC month | 2024-05-01 |
| cohort_week                    | DATE      | NO       | Registration cohort (weekly) | DATE_TRUNC week | 2024-05-06 |
| is_registered                  | BOOLEAN   | NO       | Always TRUE for all users | Constant TRUE | true |
| kyc_started_at                 | TIMESTAMP | YES      | First KYC step timestamp | MIN(step_timestamp) from kyc | 2024-05-11 11:48:50 |
| is_kyc_started                 | BOOLEAN   | NO       | Has any KYC step | kyc_started_at IS NOT NULL | true |
| kyc_approved_at                | TIMESTAMP | YES      | Timestamp of final_submission success | step_ts where is_approved=true | 2024-05-12 09:00:00 |
| is_kyc_approved                | BOOLEAN   | NO       | Completed KYC successfully | kyc_approved_at IS NOT NULL | true |
| first_deposit_attempt_at       | TIMESTAMP | YES      | First deposit attempt (any outcome) | MIN(attempt_timestamp) | 2024-05-13 14:00:00 |
| is_deposit_attempted           | BOOLEAN   | NO       | Tried to deposit | first_deposit_attempt_at IS NOT NULL | true |
| first_funded_at                | TIMESTAMP | YES      | First confirmed deposit timestamp | MIN where is_confirmed=true | 2024-05-13 14:05:00 |
| is_funded                      | BOOLEAN   | NO       | Successfully funded account | first_funded_at IS NOT NULL | true |
| total_deposit_amount           | DECIMAL   | YES      | Sum of confirmed deposits | SUM(amount) where confirmed | 246.09 |
| first_trade_at                 | TIMESTAMP | YES      | First confirmed order timestamp | MIN(order_timestamp) where is_executed | 2024-05-15 10:00:00 |
| is_first_trade                 | BOOLEAN   | NO       | Executed at least one trade | first_trade_at IS NOT NULL | false |
| hours_reg_to_kyc_start         | DECIMAL   | YES      | Time from registration to first KYC step | DATEDIFF hours: kyc_start - registration | 0.12 |
| hours_kyc_start_to_approval    | DECIMAL   | YES      | Time through KYC process | DATEDIFF hours: kyc_approval - kyc_start | 21.18 |
| hours_kyc_to_first_deposit     | DECIMAL   | YES      | Time from KYC approval to first deposit | DATEDIFF hours: first_deposit - kyc_approval | 28.93 |
| hours_deposit_to_first_trade   | DECIMAL   | YES      | Time from first confirmed deposit to first trade | DATEDIFF hours | 43.92 |
| is_retained_d1                 | BOOLEAN   | NO       | Active within 1 day of first trade | Has event/order between trade_ts and trade_ts+1d | true |
| is_retained_d7                 | BOOLEAN   | NO       | Active within 7 days of first trade | Has event/order between trade_ts and trade_ts+7d | false |
| is_retained_d30                | BOOLEAN   | NO       | Active within 30 days of first trade | Has event/order in 30-day window | false |

---

## TABLE: mart_channel_economics

**Layer:** Gold | **Grain:** 1 row per channel × campaign_id × cohort_month

| Column                   | Type    | Nullable | Business Meaning | Formula |
|--------------------------|---------|----------|------------------|---------|
| channel                  | VARCHAR | NO       | Acquisition channel | From silver_users |
| campaign_id              | VARCHAR | NO       | Campaign identifier | From silver_users |
| cohort_month             | DATE    | NO       | Month of user registration | DATE_TRUNC month |
| total_registrations      | INTEGER | NO       | Users registered in this channel/campaign/month | COUNT(user_id) |
| total_kyc_approved       | INTEGER | NO       | Of those, how many passed KYC | SUM(is_kyc_approved) |
| total_funded             | INTEGER | NO       | Of those, how many funded | SUM(is_funded) |
| total_activated          | INTEGER | NO       | Of those, how many traded | SUM(is_first_trade) |
| total_spend              | DECIMAL | YES      | Total ad spend for this campaign/month | SUM(spend) from acquisition |
| total_impressions        | BIGINT  | YES      | Total impressions | SUM(impressions) |
| total_clicks             | INTEGER | YES      | Total clicks | SUM(clicks) |
| total_revenue            | DECIMAL | YES      | Total fees from activated users in channel | SUM(fee_amount) for channel users |
| kyc_rate                 | DECIMAL | YES      | KYC Approval Rate | total_kyc_approved / total_registrations |
| funding_rate             | DECIMAL | YES      | Funding Rate | total_funded / NULLIF(total_kyc_approved,0) |
| activation_rate          | DECIMAL | YES      | Activation Rate | total_activated / NULLIF(total_funded,0) |
| cac                      | DECIMAL | YES      | Customer Acquisition Cost | total_spend / NULLIF(total_registrations,0) |
| cpft                     | DECIMAL | YES      | Cost Per First Trade | total_spend / NULLIF(total_activated,0) |
| roas                     | DECIMAL | YES      | Return on Ad Spend | total_revenue / NULLIF(total_spend,0) |
| revenue_per_funded_user  | DECIMAL | YES      | Avg revenue from funded users | total_revenue / NULLIF(total_funded,0) |
| revenue_per_activated    | DECIMAL | YES      | Avg revenue from activated users | total_revenue / NULLIF(total_activated,0) |
| ctr                      | DECIMAL | YES      | Click-Through Rate | total_clicks / NULLIF(total_impressions,0) |

---

## TABLE: mart_retention

**Layer:** Gold | **Grain:** 1 row per user_id with cohort and retention flags

| Column              | Type    | Nullable | Business Meaning |
|---------------------|---------|----------|------------------|
| user_id             | VARCHAR | NO       | User identifier |
| cohort_month        | DATE    | NO       | Registration month cohort |
| cohort_week         | DATE    | NO       | Registration week cohort |
| first_trade_at      | TIMESTAMP | YES   | First trade timestamp |
| is_activated        | BOOLEAN | NO       | Ever traded |
| is_retained_d1      | BOOLEAN | NO       | Active day 1 post first trade |
| is_retained_d7      | BOOLEAN | NO       | Active day 7 post first trade |
| is_retained_d30     | BOOLEAN | NO       | Active day 30 post first trade |
| total_trades        | INTEGER | NO       | Lifetime trade count |
| total_trade_days    | INTEGER | NO       | Distinct days with a trade |
| repeat_trade_flag   | BOOLEAN | NO       | More than 1 confirmed order |
| days_between_trades | DECIMAL | YES      | Avg days between consecutive trades |
| acquisition_channel | VARCHAR | YES      | Channel for cohort segmentation |

---

## TABLE: mart_behavior_segments

**Layer:** Gold | **Grain:** 1 row per user_id

| Column                        | Type    | Nullable | Business Meaning |
|-------------------------------|---------|----------|------------------|
| user_id                       | VARCHAR | NO       | User identifier |
| total_sessions                | INTEGER | NO       | Total sessions ever |
| sessions_before_deposit       | INTEGER | NO       | Sessions prior to first deposit attempt |
| sessions_before_first_trade   | INTEGER | NO       | Sessions prior to first trade |
| avg_session_duration_seconds  | DECIMAL | YES      | Avg session length across all sessions |
| assets_viewed                 | INTEGER | NO       | Distinct assets viewed (asset_detail_view) |
| watchlist_created_flag        | BOOLEAN | NO       | Ever created a watchlist |
| order_review_abandons         | INTEGER | NO       | Count of order_review_abandon events |
| has_used_search               | BOOLEAN | NO       | Used asset_search at least once |
| has_set_price_alert           | BOOLEAN | NO       | Set a price alert |
| has_viewed_portfolio          | BOOLEAN | NO       | Viewed portfolio page |
| preferred_device              | VARCHAR | YES      | mobile / desktop based on session majority |
| mobile_session_pct            | DECIMAL | YES      | % of sessions on mobile |
| acquisition_channel           | VARCHAR | YES      | Channel for segmentation |
| investor_profile_type         | VARCHAR | YES      | Profile type for segmentation |
| is_funded                     | BOOLEAN | NO       | Account funding status (join from funnel) |
| is_first_trade                | BOOLEAN | NO       | Activation status (join from funnel) |

---

## TABLE: mart_revenue

**Layer:** Gold | **Grain:** 1 row per user_id

| Column                 | Type    | Nullable | Business Meaning |
|------------------------|---------|----------|------------------|
| user_id                | VARCHAR | NO       | User identifier |
| acquisition_channel    | VARCHAR | YES      | Channel for revenue attribution |
| cohort_month           | DATE    | NO       | Registration cohort |
| total_fees_paid        | DECIMAL | NO       | Sum of all trading fees (revenue proxy) |
| total_trades           | INTEGER | NO       | Count of confirmed orders |
| total_deposit_amount   | DECIMAL | NO       | Sum of confirmed deposits |
| is_paying_user         | BOOLEAN | NO       | total_fees_paid > 0 |
| avg_fee_per_trade      | DECIMAL | YES      | total_fees_paid / total_trades |
| first_trade_at         | TIMESTAMP | YES   | First confirmed order timestamp |
| last_trade_at          | TIMESTAMP | YES   | Most recent confirmed order timestamp |
| trading_days           | INTEGER | NO       | COUNT DISTINCT dates with a confirmed order |
| days_as_customer       | INTEGER | YES      | Days from registration to last trade |
| arpu_contribution      | DECIMAL | NO       | This user's contribution to ARPU = total_fees_paid |
| asset_classes_traded   | INTEGER | NO       | Count of distinct asset classes traded |
| top_asset_class        | VARCHAR | YES      | Asset class with most trades |
