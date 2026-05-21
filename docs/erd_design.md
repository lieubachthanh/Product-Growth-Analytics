# Enterprise Data Warehouse — ERD Design
## Retail Trading Platform | Product Growth Analytics Initiative
### Classification: Internal Analytics Engineering

---

## 1. Architecture Overview

This warehouse follows the **Bronze → Silver → Gold** medallion architecture, a
production-grade pattern used in institutional analytics engineering (Databricks,
dbt, Snowflake). Each layer has a distinct contract:

| Layer  | Purpose                          | Consumer              | Latency    |
|--------|----------------------------------|-----------------------|------------|
| Bronze | Raw ingestion, audit trail       | Pipeline engineers    | Real-time  |
| Silver | Cleaned, canonical, deduplicated | Analysts, data scientists | Near-real-time |
| Gold   | Aggregated business marts        | BI tools, executives  | Daily batch |

The architecture enforces **separation of concerns**: no business logic lives in
Bronze, no raw data lands in Gold. Every transformation is traceable through the
layer chain.

---

## 2. Entity Relationship Map

```
 BRONZE LAYER (raw ingestion)
 ─────────────────────────────────────────────────────────
  bronze_users_raw          ──┐
  bronze_kyc_raw            ──┤
  bronze_deposits_raw       ──┤──► feeds SILVER layer
  bronze_orders_raw         ──┤
  bronze_events_raw         ──┤
  bronze_acquisition_raw    ──┘

 SILVER LAYER (cleaned + canonical)
 ─────────────────────────────────────────────────────────
  silver_users_clean        ──┐
  silver_kyc_clean          ──┤
  silver_deposits_clean     ──┤──► feeds GOLD layer
  silver_orders_clean       ──┤
  silver_events_clean       ──┤
  silver_sessions_clean     ──┤   (derived from events)
  silver_acquisition_clean  ──┘

 GOLD LAYER (analytical marts)
 ─────────────────────────────────────────────────────────
  mart_funnel               (grain: 1 row per user)
  mart_channel_economics    (grain: 1 row per channel × campaign × date)
  mart_retention            (grain: 1 row per user × cohort_week)
  mart_behavior_segments    (grain: 1 row per user)
  mart_revenue              (grain: 1 row per user)
```

---

## 3. Bronze Layer Table Definitions

### 3.1 bronze_users_raw

| Attribute         | Value                                               |
|-------------------|-----------------------------------------------------|
| **Purpose**       | Raw ingestion of user registration records          |
| **Grain**         | 1 row per raw CSV record (may contain duplicates)   |
| **Primary Key**   | `_bronze_row_id` (surrogate, auto-increment)        |
| **Source File**   | `data/raw/users_raw.csv`                            |
| **Ingestion Key** | `_ingested_at` timestamp                            |

**Columns:**

| Column                   | Type        | Notes                            |
|--------------------------|-------------|----------------------------------|
| _bronze_row_id           | BIGINT      | Surrogate PK for audit           |
| user_id                  | VARCHAR     | Business key from source         |
| registration_timestamp   | VARCHAR     | Raw string — typed in Silver     |
| acquisition_channel      | VARCHAR     | Raw channel string               |
| campaign_id              | VARCHAR     | Raw campaign identifier          |
| device_at_registration   | VARCHAR     | Raw device string                |
| region                   | VARCHAR     | Geographic region code           |
| investor_profile_type    | VARCHAR     | User self-reported profile       |
| referral_flag            | VARCHAR     | 0/1 referral indicator (raw)     |
| _ingested_at             | TIMESTAMP   | Pipeline ingestion timestamp     |
| _source_file             | VARCHAR     | Source CSV filename for lineage  |

---

### 3.2 bronze_kyc_raw

| Attribute         | Value                                               |
|-------------------|-----------------------------------------------------|
| **Purpose**       | Raw KYC step-level event records                    |
| **Grain**         | 1 row per KYC step attempt (user × step × attempt) |
| **Primary Key**   | `_bronze_row_id`                                    |
| **Foreign Key**   | `user_id` → bronze_users_raw.user_id                |

**Columns:**

| Column           | Type      | Notes                                  |
|------------------|-----------|----------------------------------------|
| _bronze_row_id   | BIGINT    | Surrogate PK                           |
| user_id          | VARCHAR   | Links to user registration             |
| kyc_step         | VARCHAR   | personal_info / document_upload / etc  |
| step_timestamp   | VARCHAR   | Raw timestamp string                   |
| outcome          | VARCHAR   | success / fail / pending               |
| failure_reason   | VARCHAR   | Populated on fail outcome              |
| _ingested_at     | TIMESTAMP | Pipeline ingestion timestamp           |
| _source_file     | VARCHAR   | Source file lineage                    |

**KYC Steps (ordered):**
1. `personal_info`
2. `address_verification`
3. `document_upload`
4. `document_review`
5. `identity_check`
6. `final_submission`

---

### 3.3 bronze_deposits_raw

| Attribute         | Value                                                 |
|-------------------|-------------------------------------------------------|
| **Purpose**       | Raw deposit attempt records                           |
| **Grain**         | 1 row per deposit attempt                             |
| **Primary Key**   | `_bronze_row_id`                                      |
| **Business Key**  | `deposit_id`                                          |
| **Foreign Key**   | `user_id` → bronze_users_raw.user_id                  |

**Columns:**

| Column              | Type      | Notes                              |
|---------------------|-----------|------------------------------------|
| _bronze_row_id      | BIGINT    | Surrogate PK                       |
| user_id             | VARCHAR   | Links to user registration         |
| deposit_id          | VARCHAR   | Business-level deposit identifier  |
| attempt_timestamp   | VARCHAR   | Raw timestamp                      |
| method              | VARCHAR   | debit_card / wire / crypto / etc   |
| amount              | VARCHAR   | Raw amount string (may be null)    |
| outcome             | VARCHAR   | confirmed / fail                   |
| failure_code        | VARCHAR   | Failure reason code                |
| _ingested_at        | TIMESTAMP | Pipeline ingestion timestamp       |
| _source_file        | VARCHAR   | Source file lineage                |

---

### 3.4 bronze_orders_raw

| Attribute         | Value                                              |
|-------------------|----------------------------------------------------|
| **Purpose**       | Raw trade order records                            |
| **Grain**         | 1 row per order                                    |
| **Primary Key**   | `_bronze_row_id`                                   |
| **Business Key**  | `order_id`                                         |
| **Foreign Key**   | `user_id` → bronze_users_raw.user_id               |

**Columns:**

| Column            | Type      | Notes                                     |
|-------------------|-----------|-------------------------------------------|
| _bronze_row_id    | BIGINT    | Surrogate PK                              |
| user_id           | VARCHAR   | Links to user                             |
| order_id          | VARCHAR   | Unique order identifier                   |
| order_timestamp   | VARCHAR   | Raw timestamp                             |
| asset_id          | VARCHAR   | Ticker or instrument identifier           |
| asset_class       | VARCHAR   | equity / etf / crypto / options           |
| order_type        | VARCHAR   | market / limit                            |
| quantity          | VARCHAR   | Raw quantity (numeric in Silver)          |
| side              | VARCHAR   | buy / sell                                |
| order_status      | VARCHAR   | confirmed / abandoned_review              |
| execution_price   | VARCHAR   | Raw price (null for non-executed)         |
| fee_amount        | VARCHAR   | Raw fee (null for non-executed)           |
| _ingested_at      | TIMESTAMP | Pipeline ingestion timestamp              |
| _source_file      | VARCHAR   | Source file lineage                       |

---

### 3.5 bronze_events_raw

| Attribute         | Value                                              |
|-------------------|----------------------------------------------------|
| **Purpose**       | Raw user behavioral event stream                   |
| **Grain**         | 1 row per event occurrence                         |
| **Primary Key**   | `_bronze_row_id`                                   |
| **Foreign Key**   | `user_id` → bronze_users_raw.user_id               |
| **Volume**        | ~322K rows (largest table)                         |

**Columns:**

| Column            | Type      | Notes                                      |
|-------------------|-----------|--------------------------------------------|
| _bronze_row_id    | BIGINT    | Surrogate PK                               |
| user_id           | VARCHAR   | Links to user                              |
| event_name        | VARCHAR   | Behavioral event type                      |
| event_timestamp   | VARCHAR   | Raw timestamp                              |
| session_id        | VARCHAR   | Client-side session identifier             |
| device_type       | VARCHAR   | desktop / mobile                           |
| platform          | VARCHAR   | web / mobile                               |
| channel_source    | VARCHAR   | Attribution channel                        |
| campaign_id       | VARCHAR   | Attribution campaign                       |
| properties_json   | VARCHAR   | JSON payload (raw, unparsed)               |
| _ingested_at      | TIMESTAMP | Pipeline ingestion timestamp               |
| _source_file      | VARCHAR   | Source file lineage                        |

**Event Taxonomy:**

| Category        | Events                                                              |
|-----------------|---------------------------------------------------------------------|
| Registration    | registration_start, registration_complete, page_load               |
| KYC             | kyc_flow_start, kyc_submission, kyc_approved, kyc_rejected, kyc_document_upload_fail |
| Deposit         | deposit_cta_click, deposit_method_selected, deposit_amount_entered, deposit_confirmed, deposit_fail |
| Trading         | order_ticket_open, order_type_selected, order_quantity_set, order_review, order_review_abandon, order_submitted, order_confirmed |
| Engagement      | asset_detail_view, asset_search, watchlist_created, portfolio_view, price_alert_set, news_research_view, return_session |

---

### 3.6 bronze_acquisition_raw

| Attribute         | Value                                              |
|-------------------|----------------------------------------------------|
| **Purpose**       | Raw paid marketing spend by channel × campaign × date |
| **Grain**         | 1 row per channel × campaign × date                |
| **Primary Key**   | `_bronze_row_id`                                   |
| **Join Key**      | `campaign_id` → bronze_users_raw.campaign_id       |

**Columns:**

| Column          | Type      | Notes                              |
|-----------------|-----------|------------------------------------|
| _bronze_row_id  | BIGINT    | Surrogate PK                       |
| channel         | VARCHAR   | paid_social / paid_search / etc    |
| campaign_id     | VARCHAR   | Links to user registration channel |
| date            | VARCHAR   | Raw date string                    |
| impressions     | VARCHAR   | Raw integer (typed in Silver)      |
| clicks          | VARCHAR   | Raw integer                        |
| spend           | VARCHAR   | Raw decimal spend amount           |
| _ingested_at    | TIMESTAMP | Pipeline ingestion timestamp       |
| _source_file    | VARCHAR   | Source file lineage                |

---

## 4. Silver Layer Table Definitions

> **Why Silver Matters:** Raw data cannot be trusted. Bronze records may contain
> duplicates, malformed timestamps, non-canonical strings, and impossible sequences.
> Silver is the single source of truth for every analyst. It absorbs complexity so
> that Gold marts are simple and reliable.

### 4.1 silver_users_clean

| Attribute         | Value                                              |
|-------------------|----------------------------------------------------|
| **Purpose**       | Deduplicated, typed user registration records       |
| **Grain**         | 1 row per unique user_id (deduplicated)            |
| **Primary Key**   | `user_id`                                          |
| **Dedup Logic**   | DISTINCT on user_id; earliest registration kept    |

**Canonicalization Applied:**
- `registration_timestamp` cast to TIMESTAMP
- `acquisition_channel` normalized: lowercase, NULL-safe
- `referral_flag` cast to BOOLEAN
- `device_at_registration` normalized: mobile / desktop / tablet

---

### 4.2 silver_kyc_clean

| Attribute         | Value                                                    |
|-------------------|----------------------------------------------------------|
| **Purpose**       | Deduplicated KYC step records with ordered stage logic   |
| **Grain**         | 1 row per user × kyc_step (latest outcome per step)      |
| **Primary Key**   | `user_id || '_' || kyc_step`                             |
| **Foreign Key**   | `user_id` → silver_users_clean.user_id                   |
| **Dedup Logic**   | Latest `step_timestamp` per user × step combination     |

> **Why dedup matters here:** Duplicate KYC events are the most dangerous
> distortion in funnel analytics. If a user submits `personal_info` twice
> and both records land in the funnel, the KYC Approval Rate denominator
> inflates, making conversion appear worse than it is.

**Canonicalization:**
- `step_timestamp` cast to TIMESTAMP
- `outcome` validated against allowlist: success / fail / pending
- `kyc_step` validated against the 6-step taxonomy

---

### 4.3 silver_deposits_clean

| Attribute         | Value                                              |
|-------------------|----------------------------------------------------|
| **Purpose**       | Validated deposit records with numeric typing      |
| **Grain**         | 1 row per deposit_id                               |
| **Primary Key**   | `deposit_id`                                       |
| **Foreign Key**   | `user_id` → silver_users_clean.user_id             |
| **Filters**       | Removes records with `amount <= 0` or NULL amount  |

---

### 4.4 silver_orders_clean

| Attribute         | Value                                               |
|-------------------|-----------------------------------------------------|
| **Purpose**       | Validated trade orders with execution flag          |
| **Grain**         | 1 row per order_id                                  |
| **Primary Key**   | `order_id`                                          |
| **Foreign Key**   | `user_id` → silver_users_clean.user_id              |
| **Filters**       | Removes orders with status NOT IN known allowlist   |

**Derived Column:**
- `is_executed` = (order_status = 'confirmed') → used for revenue and activation logic

---

### 4.5 silver_events_clean

| Attribute         | Value                                              |
|-------------------|----------------------------------------------------|
| **Purpose**       | Deduplicated, typed event records                  |
| **Grain**         | 1 row per user × event_name × event_timestamp      |
| **Primary Key**   | `user_id || '_' || event_name || '_' || event_timestamp` |
| **Foreign Key**   | `user_id` → silver_users_clean.user_id             |
| **Dedup Logic**   | Dedup on (user_id, event_name, event_timestamp, session_id) |

> **Why event dedup is critical:** A single duplicate `order_confirmed` event
> inflates the trade count for that user, potentially changing their retention
> classification from "non-retained" to "retained" — corrupting D7/D30 metrics
> platform-wide.

---

### 4.6 silver_sessions_clean

| Attribute         | Value                                              |
|-------------------|----------------------------------------------------|
| **Purpose**       | Sessionized view of user activity                  |
| **Grain**         | 1 row per session_id                               |
| **Primary Key**   | `session_id`                                       |
| **Foreign Key**   | `user_id` → silver_users_clean.user_id             |
| **Derivation**    | Aggregated from silver_events_clean                |

> **Why sessionization matters:** Sessions enable behavioral segmentation —
> how many sessions did a user have before depositing? What was average session
> duration for users who activated vs those who did not? Session-level context
> is essential for UX analytics and behavioral modeling.

**Derived Columns:**
- `session_start_ts` = MIN(event_timestamp) per session
- `session_end_ts` = MAX(event_timestamp) per session
- `session_duration_seconds` = DATEDIFF('second', start, end)
- `event_count` = COUNT(*) per session
- `device_type` = MODE(device_type) per session

---

### 4.7 silver_acquisition_clean

| Attribute         | Value                                              |
|-------------------|----------------------------------------------------|
| **Purpose**       | Typed, validated marketing spend records           |
| **Grain**         | 1 row per channel × campaign × date                |
| **Primary Key**   | `channel || '_' || campaign_id || '_' || date`     |
| **Join Key**      | `campaign_id` → silver_users_clean.campaign_id     |

---

## 5. Gold Mart Definitions

### 5.1 mart_funnel

| Attribute           | Value                                               |
|---------------------|-----------------------------------------------------|
| **Purpose**         | Complete user lifecycle funnel for every registered user |
| **Grain**           | 1 row per user_id                                   |
| **Primary Key**     | `user_id`                                           |
| **Executive Questions** | Where are we losing users? Which channels have the best full-funnel conversion? What is time-to-fund by cohort? |

**Funnel Stage Flags:**

| Flag                  | Logic                                               |
|-----------------------|-----------------------------------------------------|
| `is_registered`       | Always TRUE (all users are registered)              |
| `is_kyc_started`      | Has at least one KYC step attempted                 |
| `is_kyc_approved`     | Has `final_submission` outcome = success            |
| `is_deposit_attempted`| Has at least one deposit attempt (any outcome)      |
| `is_funded`           | Has at least one `confirmed` deposit                |
| `is_first_trade`      | Has at least one `confirmed` order                  |
| `is_retained_d7`      | Active (trade or event) on day 7 after first trade  |
| `is_retained_d30`     | Active on day 30 after first trade                  |

**Time-to-Stage Metrics:**
- `hours_reg_to_kyc_start`
- `hours_kyc_start_to_approval`
- `hours_kyc_approval_to_first_deposit`
- `hours_first_deposit_to_first_trade`

---

### 5.2 mart_channel_economics

| Attribute           | Value                                                |
|---------------------|------------------------------------------------------|
| **Purpose**         | Marketing ROI and funnel economics by acquisition channel |
| **Grain**           | 1 row per channel × campaign × cohort_month          |
| **Primary Key**     | `channel || '_' || campaign_id || '_' || cohort_month` |
| **Executive Questions** | What is our CAC by channel? Which channel produces the highest CPFT? What is channel ROAS? |

**Measures:**
- `total_registrations`, `total_kyc_approved`, `total_funded`, `total_activated`
- `total_spend`, `total_impressions`, `total_clicks`
- `cac` = total_spend / total_registrations
- `cpft` = total_spend / total_activated (Cost Per First Trade)
- `total_revenue` = SUM(fee_amount) for activated users from channel
- `roas` = total_revenue / total_spend
- `kyc_rate`, `funding_rate`, `activation_rate` (funnel conversion %)

---

### 5.3 mart_retention

| Attribute           | Value                                               |
|---------------------|-----------------------------------------------------|
| **Purpose**         | Cohort-level retention analysis                     |
| **Grain**           | 1 row per user × cohort_week                        |
| **Primary Key**     | `user_id || '_' || cohort_week`                     |
| **Executive Questions** | What % of users are still trading at D7/D30? How does retention decay? Which cohorts retained best? |

**Cohort Logic:**
- `cohort_week` = DATE_TRUNC('week', registration_timestamp)
- `cohort_month` = DATE_TRUNC('month', registration_timestamp)
- `days_since_first_trade` = DATEDIFF('day', first_trade_ts, activity_ts)
- D1/D7/D30 flags based on activity within retention windows

---

### 5.4 mart_behavior_segments

| Attribute           | Value                                               |
|---------------------|-----------------------------------------------------|
| **Purpose**         | Behavioral feature matrix for every user            |
| **Grain**           | 1 row per user_id                                   |
| **Primary Key**     | `user_id`                                           |
| **Executive Questions** | What behaviors predict activation? Do mobile users activate at different rates? How does watchlist creation correlate with first trade? |

**Behavioral Features:**
- `sessions_before_deposit` — engagement depth before funding
- `sessions_before_first_trade` — deliberation depth
- `assets_viewed` — research engagement
- `watchlist_created_flag` — high-intent signal
- `order_review_abandons` — friction signal
- `preferred_device` — mobile vs desktop classification
- `avg_session_duration_seconds`
- `has_used_search` — discovery behavior
- `has_set_price_alert` — commitment signal

---

### 5.5 mart_revenue

| Attribute           | Value                                               |
|---------------------|-----------------------------------------------------|
| **Purpose**         | Per-user revenue and monetization analytics         |
| **Grain**           | 1 row per user_id                                   |
| **Primary Key**     | `user_id`                                           |
| **Executive Questions** | What is ARPU? ARPPU? Which asset classes drive the most revenue? What does the LTV curve look like? |

**Measures:**
- `total_fees_paid` = SUM(fee_amount) for confirmed orders
- `total_trades` = COUNT confirmed orders
- `total_deposit_amount` = SUM confirmed deposit amounts
- `is_paying_user` = total_fees_paid > 0
- `avg_fee_per_trade`
- `first_trade_ts`, `last_trade_ts`
- `trading_days` = COUNT DISTINCT(DATE(order_timestamp))
- `arpu_contribution`, `arppu_contribution`

---

## 6. Cross-Table Relationship Map

```
silver_users_clean (PK: user_id)
    │
    ├── silver_kyc_clean (FK: user_id)
    ├── silver_deposits_clean (FK: user_id)
    ├── silver_orders_clean (FK: user_id)
    ├── silver_events_clean (FK: user_id)
    └── silver_sessions_clean (FK: user_id)

silver_acquisition_clean (PK: campaign_id × date)
    │
    └── silver_users_clean (join on campaign_id)

GOLD MARTS — derived from Silver:
    mart_funnel           ← users + kyc + deposits + orders + events
    mart_channel_economics ← users + acquisition + orders (fees)
    mart_retention         ← users + orders + events
    mart_behavior_segments ← users + events + sessions
    mart_revenue           ← users + orders + deposits
```

---

## 7. Design Principles

### 7.1 Why User-Grain for mart_funnel?
The funnel mart must answer: "Of all users who registered, how many reached each
stage?" This requires one row per user so that COUNT(*) at any filter gives exact
headcounts. Aggregating to channel-grain at funnel level loses the ability to
cross-filter by behavioral segment, device, region, or profile.

### 7.2 Why Cohort Logic in mart_retention?
Retention without cohort context is meaningless. A 40% D7 retention rate for
January cohort vs 28% for March cohort tells a fundamentally different story than
a single blended number. Cohort logic allows before/after comparisons for product
changes and campaign experiments.

### 7.3 Why Separate mart_channel_economics?
Marketing spend data has a different grain (channel × campaign × date) than user
data (user × event). Joining them requires aggregation first. The economics mart
pre-computes CAC and CPFT so BI tools do not perform expensive on-the-fly joins
across 50K users × 1.8K spend rows. Pre-aggregation is a core warehouse engineering
principle.

### 7.4 Why Bronze Preserves Raw?
Bronze tables are never modified after ingestion. They are the audit trail. If a
Silver transformation rule is wrong, you can re-derive Silver from Bronze without
re-ingesting from the source system. This is the "immutable raw" principle.
