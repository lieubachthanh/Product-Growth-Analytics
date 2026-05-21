# KPI Dictionary
## Product Growth Analytics Initiative — Retail Trading Platform
### Metric Governance Document | Classification: Internal

---

> **Document Purpose**
> This dictionary is the authoritative reference for all metrics used in the Product Growth Analytics
> Initiative. Every KPI defined here maps to a business outcome, has a single agreed formula, and
> is governed by explicit SQL logic derived from the platform's medallion data architecture
> (Bronze → Silver → Gold). No metric should be computed, reported, or used in an executive
> presentation unless it conforms to the definitions in this document.
>
> **Governing Principle:** A metric that cannot be traced to a financial or growth outcome is not
> a KPI — it is a vanity metric. Every entry in this dictionary satisfies the traceability requirement.

---

## Document Structure

Each KPI entry follows a standardised schema:

| Field | Description |
|---|---|
| **KPI Name** | Official metric name used in all reports and dashboards |
| **Formal Definition** | Precise, unambiguous definition in business language |
| **Business Meaning** | Why this metric matters to the organisation |
| **Formula** | Symbolic representation of the calculation |
| **SQL Logic** | Production-grade query logic referencing Gold-layer mart tables |
| **Numerator** | Exact definition of the count or sum in the top of the formula |
| **Denominator** | Exact definition of the count or sum in the bottom of the formula |
| **Grain** | The unit at which this metric is computed (user, cohort, channel, day) |
| **Interpretation** | How to read the number — what is good, bad, and requires investigation |
| **Common Pitfalls** | Known errors, double-counting risks, and misinterpretation patterns |
| **Example Calculation** | Worked numeric example using platform-realistic figures |
| **Executive Use Case** | The specific decision this metric informs at the leadership level |

---

## Tier Classification

All KPIs are assigned a tier that determines reporting frequency and ownership:

- **Tier 1 — Business Financial KPIs:** Reviewed by CFO, Head of Growth, and VP Product. Weekly cadence minimum.
- **Tier 2 — Operational KPIs:** Owned by Head of Product and Growth Manager. Reviewed daily or weekly.
- **Tier 3 — Behavioural Product KPIs:** Owned by Product Analyst. Monitored daily as leading indicators of Tier 2 movement.

---
---

# SECTION 1: FUNNEL CONVERSION METRICS

---

## KPI 01 — Registration Rate

**Tier:** 3 — Behavioural Product KPI
**Owner:** Product Analyst
**Reporting Frequency:** Daily

---

### Formal Definition
Registration Rate is the proportion of unique users who load the platform's registration page and successfully complete the account creation form within a defined time window, expressed as a percentage.

### Business Meaning
Registration Rate measures the efficiency of the top-of-funnel acquisition experience. It is the first conversion gate in the platform lifecycle and reflects the combined effect of channel intent quality, landing page design, and registration form friction. A declining registration rate signals either a deterioration in traffic quality (channel mix shift) or an increase in product-side friction (form changes, page speed, identity requirement exposure at signup). Because all downstream funnel economics are denominated per registration, a compression in registration rate amplifies cost at every subsequent stage.

### Formula

```
Registration Rate = (Completed Registrations / Registration Page Loads) × 100
```

### Numerator
Count of distinct `user_id` values with `event_name = 'registration_complete'` within the measurement window, deduplicated at the user level.

### Denominator
Count of distinct `session_id` values with `event_name = 'registration_page_load'` within the measurement window. Sessions without a subsequent registration start are included; bots and internal traffic must be excluded via `channel_source NOT IN ('internal', 'bot')`.

### Grain
Session-to-user conversion. Computed daily, aggregated to weekly and monthly cohorts. Channel-level breakdowns are standard.

### SQL Logic

```sql
-- Source: mart_funnel (Gold layer)
-- Grain: daily, by acquisition channel

WITH page_loads AS (
    SELECT
        DATE(event_timestamp)           AS event_date,
        channel_source,
        COUNT(DISTINCT session_id)      AS registration_page_loads
    FROM funnel_events_clean
    WHERE event_name = 'registration_page_load'
      AND channel_source NOT IN ('internal', 'bot')
    GROUP BY 1, 2
),

completions AS (
    SELECT
        DATE(registration_timestamp)    AS event_date,
        acquisition_channel             AS channel_source,
        COUNT(DISTINCT user_id)         AS completed_registrations
    FROM users_enriched
    GROUP BY 1, 2
)

SELECT
    pl.event_date,
    pl.channel_source,
    pl.registration_page_loads,
    COALESCE(c.completed_registrations, 0)                          AS completed_registrations,
    ROUND(
        COALESCE(c.completed_registrations, 0) * 100.0
        / NULLIF(pl.registration_page_loads, 0), 2
    )                                                               AS registration_rate_pct
FROM page_loads pl
LEFT JOIN completions c
    ON pl.event_date = c.event_date
    AND pl.channel_source = c.channel_source
ORDER BY pl.event_date, pl.channel_source;
```

### Interpretation
A registration rate of 40–60% is typical for a mid-market retail trading platform with a standard registration form. Rates below 30% indicate significant top-of-funnel friction or poor traffic quality. Rates above 70% may indicate that traffic is already pre-qualified (e.g., direct referral links) or that the registration form has been simplified to the point of attracting low-intent users. Always segment by channel before drawing conclusions — a blended rate masks wide channel-level variance.

### Common Pitfalls
- **Bot inflation of page loads:** Unfiltered crawler and bot traffic inflates the denominator and artificially suppresses the rate. Always apply traffic quality filters.
- **Session deduplication failures:** A single user loading the registration page across multiple sessions generates multiple denominator entries. The denominator should be session-level; the numerator should be user-level. Mismatched grains produce nonsensical rates.
- **Attribution window mismatch:** A user who loads the registration page on Day 1 and completes registration on Day 3 will appear in different daily cohorts for numerator and denominator unless a lookback window is applied.
- **Treating this metric in isolation:** Registration rate has limited actionability without downstream funnel context. A high registration rate from a low-intent channel may be worse than a lower registration rate from a high-intent channel.

### Example Calculation
- Registration page loads in the week: 12,400 unique sessions
- Completed registrations in the week: 5,580 unique users
- **Registration Rate = (5,580 / 12,400) × 100 = 45.0%**

### Executive Use Case
Used by the Head of Growth to assess whether a new paid campaign or landing page change is improving or degrading top-of-funnel efficiency. A week-over-week drop in registration rate from a new creative variant is an early signal to pause or revert before downstream CAC is affected.

---

## KPI 02 — KYC Approval Rate

**Tier:** 2 — Operational KPI
**Owner:** Growth Manager / Head of Product
**Reporting Frequency:** Daily

---

### Formal Definition
KYC Approval Rate is the percentage of users who initiate the Know Your Customer identity verification process and receive a final approved status from the identity verification system, within a defined completion window (standard: 7 calendar days from KYC flow start).

### Business Meaning
KYC Approval Rate is the conversion rate of the highest-abandonment stage in the onboarding funnel. Because KYC is a mandatory regulatory step, every user who fails to complete it is permanently blocked from funding or trading. There is no revenue recovery path for a KYC dropout. The platform has already spent its full Customer Acquisition Cost on these users, making KYC the stage with the highest financial cost per dropout. KYC Approval Rate is a direct driver of Funded Account Ratio, Trading Participation Rate, and ultimately Activation Rate.

### Formula

```
KYC Approval Rate = (KYC Approved Users / KYC Initiated Users) × 100
```

### Numerator
Count of distinct `user_id` values in `kyc_final_status` where `final_outcome = 'approved'` and `approval_timestamp` falls within 7 days of `kyc_start_timestamp`.

### Denominator
Count of distinct `user_id` values with at least one event where `kyc_step = 'kyc_flow_start'` in the measurement window, sourced from `kyc_raw`.

### Grain
User-level, with breakdowns by: device type (mobile vs. desktop), acquisition channel, KYC failure reason, and registration cohort week.

### SQL Logic

```sql
-- Source: kyc_final_status (Silver), users_enriched (Silver)
-- Grain: weekly cohort, by device type

WITH kyc_initiated AS (
    SELECT
        u.user_id,
        DATE_TRUNC('week', u.registration_timestamp)    AS cohort_week,
        u.device_at_registration                        AS device_type,
        u.acquisition_channel,
        k.kyc_start_timestamp
    FROM users_enriched u
    INNER JOIN kyc_final_status k
        ON u.user_id = k.user_id
    WHERE k.kyc_start_timestamp IS NOT NULL
),

kyc_outcomes AS (
    SELECT
        ki.cohort_week,
        ki.device_type,
        ki.acquisition_channel,
        COUNT(DISTINCT ki.user_id)                                          AS kyc_initiated,
        COUNT(DISTINCT CASE
            WHEN kf.final_outcome = 'approved'
             AND kf.approval_timestamp <= ki.kyc_start_timestamp + INTERVAL '7 days'
            THEN ki.user_id END)                                            AS kyc_approved,
        COUNT(DISTINCT CASE
            WHEN kf.final_outcome = 'rejected'
            THEN ki.user_id END)                                            AS kyc_rejected,
        COUNT(DISTINCT CASE
            WHEN kf.final_outcome = 'pending'
            THEN ki.user_id END)                                            AS kyc_pending
    FROM kyc_initiated ki
    LEFT JOIN kyc_final_status kf
        ON ki.user_id = kf.user_id
    GROUP BY 1, 2, 3
)

SELECT
    cohort_week,
    device_type,
    acquisition_channel,
    kyc_initiated,
    kyc_approved,
    kyc_rejected,
    kyc_pending,
    ROUND(kyc_approved * 100.0 / NULLIF(kyc_initiated, 0), 2)   AS kyc_approval_rate_pct,
    ROUND(kyc_rejected * 100.0 / NULLIF(kyc_initiated, 0), 2)   AS kyc_rejection_rate_pct,
    ROUND(kyc_pending  * 100.0 / NULLIF(kyc_initiated, 0), 2)   AS kyc_pending_rate_pct
FROM kyc_outcomes
ORDER BY cohort_week DESC, device_type;
```

### Interpretation
Mobile KYC Approval Rate of 39% versus Desktop of 58% represents a 19 percentage-point structural gap driven by document capture friction. A blended KYC Approval Rate below 45% indicates a systemic product problem requiring investigation by device type, failure reason, and step-level abandonment. A rate above 65% is achievable with guided mobile capture and proactive retry nudges. Pending rates above 7% indicate an identity verification provider SLA issue requiring vendor escalation.

### Common Pitfalls
- **Conflating approval rate with start rate:** Users who register but never start KYC are not in the denominator of this metric. A separate KYC Start Rate metric must be tracked to capture pre-KYC dropout.
- **Ignoring the 7-day window:** Computing approval rate without a time window inflates the rate by including users who eventually approved weeks later, masking real-time funnel health.
- **Pending state misclassification:** Users in a pending state who later approve or reject must be reclassified at outcome. Snapshots taken mid-pending inflate the denominator without a corresponding numerator change.
- **Channel-level suppression:** The blended rate obscures channel-specific problems. Email/CRM reactivation users have a 29% KYC completion rate; including them in a blended metric dilutes the signal for higher-quality channels.

### Example Calculation
- KYC initiated in the cohort: 8,200 users
- KYC approved within 7 days: 3,936 users
- **KYC Approval Rate = (3,936 / 8,200) × 100 = 48.0%**
- Breakdown: Mobile 39% | Desktop 58% | Referral channel 71%

### Executive Use Case
Reviewed by the Head of Product to monitor the impact of mobile KYC guided capture improvements. A 9-percentage-point improvement in mobile KYC Approval Rate (39% to 48%) generates approximately 1,575 incremental KYC completions annually, translating to an estimated $18,400 in 90-day incremental revenue after applying downstream funded and first-trade conversion rates.

---

## KPI 03 — Funding Rate

**Tier:** 2 — Operational KPI
**Owner:** Growth Manager / Head of Product
**Reporting Frequency:** Daily

---

### Formal Definition
Funding Rate is the percentage of KYC-approved users who successfully complete at least one deposit into their trading account within a defined window (standard: 30 calendar days from KYC approval).

### Business Meaning
Funding Rate measures the conversion of verified identities into economic participants on the platform. A KYC-approved user who does not fund generates no commission revenue and minimal float revenue. Funding is the prerequisite for trading — without a funded balance, order submission is mechanically blocked. Funding Rate is therefore the second critical gate in the activation chain. A funded user who does not trade is still a partial revenue contributor (float income on deposit balance), which distinguishes this dropout state from KYC dropout, where there is zero revenue recovery.

### Formula

```
Funding Rate = (Users with Confirmed Deposit / KYC-Approved Users) × 100
```

### Numerator
Count of distinct `user_id` values in `deposits_enriched` where `final_deposit_outcome = 'confirmed'` and `deposit_confirmation_timestamp` falls within 30 days of the user's `kyc_approval_timestamp`.

### Denominator
Count of distinct `user_id` values in `kyc_final_status` where `final_outcome = 'approved'`, filtered to the measurement cohort window.

### Grain
User-level, with breakdowns by: acquisition channel, device type, deposit method, deposit amount tier, and registration cohort week.

### SQL Logic

```sql
-- Source: mart_funnel (Gold), deposits_enriched (Silver)
-- Grain: weekly cohort, by acquisition channel

WITH kyc_approved AS (
    SELECT
        u.user_id,
        DATE_TRUNC('week', u.registration_timestamp)    AS cohort_week,
        u.acquisition_channel,
        u.device_at_registration,
        kf.approval_timestamp                           AS kyc_approval_timestamp
    FROM users_enriched u
    INNER JOIN kyc_final_status kf
        ON u.user_id = kf.user_id
    WHERE kf.final_outcome = 'approved'
),

funded_users AS (
    SELECT DISTINCT
        ka.user_id,
        ka.cohort_week,
        ka.acquisition_channel,
        de.amount                                       AS first_deposit_amount,
        de.method                                       AS deposit_method
    FROM kyc_approved ka
    INNER JOIN deposits_enriched de
        ON ka.user_id = de.user_id
        AND de.final_deposit_outcome = 'confirmed'
        AND de.deposit_confirmation_timestamp
            <= ka.kyc_approval_timestamp + INTERVAL '30 days'
)

SELECT
    ka.cohort_week,
    ka.acquisition_channel,
    COUNT(DISTINCT ka.user_id)                                      AS kyc_approved_users,
    COUNT(DISTINCT fu.user_id)                                      AS funded_users,
    ROUND(COUNT(DISTINCT fu.user_id) * 100.0
        / NULLIF(COUNT(DISTINCT ka.user_id), 0), 2)                 AS funding_rate_pct,
    ROUND(AVG(fu.first_deposit_amount), 2)                          AS avg_first_deposit_amount
FROM kyc_approved ka
LEFT JOIN funded_users fu
    ON ka.user_id = fu.user_id
GROUP BY 1, 2
ORDER BY 1 DESC, 2;
```

### Interpretation
Funding Rate varies significantly by channel: Referral (55%) and Organic/SEO (44%) lead, while Email/CRM Reactivation (16%) and Paid Social (21%) trail. A blended Funding Rate below 30% warrants investigation into deposit UX, method availability, and post-KYC messaging. A funding rate above 50% from a high-volume channel is a strong signal that the channel delivers high-intent users worth further investment.

### Common Pitfalls
- **Ignoring the 30-day window:** Computing funding rate without a time window creates a permanently inflating metric that makes cohort comparisons meaningless.
- **Including failed deposit attempts:** Only confirmed deposits count. A user who initiates and fails a deposit is not a funded user.
- **Deposit method availability by region:** If certain deposit methods (e.g., open banking) are unavailable in specific regions, the regional funding rate will be structurally suppressed. Ensure geographic segmentation before drawing channel conclusions.
- **Confusing deposit initiation rate with funding rate:** These are distinct metrics. Deposit Initiation Rate (KYC-approved → deposit attempted) is a separate Tier 3 metric. Funding Rate requires deposit confirmation.

### Example Calculation
- KYC-approved users in cohort: 3,936
- Users with confirmed deposit within 30 days: 1,574
- **Funding Rate = (1,574 / 3,936) × 100 = 40.0%**
- Referral channel funding rate: 55% | Paid social funding rate: 21%

### Executive Use Case
Used by the Head of Product to quantify the revenue opportunity in the KYC-to-funding gap. Moving funding rate from 40% to 45% generates approximately 197 incremental funded users per cohort, of which an estimated 52% will execute a first trade — producing approximately 102 incremental traders per cohort period.

---

## KPI 04 — Activation Rate

**Tier:** 1 — Business Financial KPI
**Owner:** Head of Growth / VP Product
**Reporting Frequency:** Weekly

---

### Formal Definition
Activation Rate is the percentage of users who complete account registration and subsequently execute at least one successful trade on the platform within a defined window (standard: 90 calendar days from registration).

### Business Meaning
Activation Rate is the governing efficiency metric of the entire acquisition programme. It is the single number that most directly determines whether the platform's customer acquisition economics are positive or negative. At an Activation Rate of 18%, 82% of every acquisition dollar is deployed against users who never generate commission revenue. Every percentage point of Activation Rate improvement is a direct multiplier on CAC efficiency: if CAC is $60 and Activation Rate improves from 18% to 20%, the effective cost per activated trader falls from $333 to $300 — an 11% improvement in unit economics without changing acquisition spend.

### Formula

```
Activation Rate = (Users with First Trade Completed / Total Registered Users) × 100
```

### Numerator
Count of distinct `user_id` values in `mart_funnel` where `first_trade_timestamp IS NOT NULL` and `first_trade_timestamp <= registration_timestamp + INTERVAL '90 days'`.

### Denominator
Count of distinct `user_id` values in `mart_funnel` where `registration_timestamp` falls within the cohort window. Users registered less than 90 days ago are excluded or reported separately to avoid window truncation bias.

### Grain
User-level. Primary grain: registration cohort week. Secondary breakdowns: acquisition channel, device type, investor profile type.

### SQL Logic

```sql
-- Source: mart_funnel (Gold)
-- Grain: weekly registration cohort

SELECT
    DATE_TRUNC('week', registration_timestamp)          AS cohort_week,
    acquisition_channel,
    device_at_registration                              AS device_type,
    COUNT(DISTINCT user_id)                             AS total_registered,

    COUNT(DISTINCT CASE
        WHEN kyc_approved_timestamp IS NOT NULL
        THEN user_id END)                               AS kyc_approved,

    COUNT(DISTINCT CASE
        WHEN first_deposit_timestamp IS NOT NULL
        THEN user_id END)                               AS funded,

    COUNT(DISTINCT CASE
        WHEN first_trade_timestamp IS NOT NULL
         AND first_trade_timestamp
             <= registration_timestamp + INTERVAL '90 days'
        THEN user_id END)                               AS activated,

    ROUND(COUNT(DISTINCT CASE
            WHEN kyc_approved_timestamp IS NOT NULL THEN user_id END)
        * 100.0 / NULLIF(COUNT(DISTINCT user_id), 0), 2)    AS reg_to_kyc_pct,

    ROUND(COUNT(DISTINCT CASE
            WHEN first_deposit_timestamp IS NOT NULL THEN user_id END)
        * 100.0 / NULLIF(COUNT(DISTINCT user_id), 0), 2)    AS reg_to_funded_pct,

    ROUND(COUNT(DISTINCT CASE
            WHEN first_trade_timestamp IS NOT NULL
             AND first_trade_timestamp
                 <= registration_timestamp + INTERVAL '90 days'
            THEN user_id END)
        * 100.0 / NULLIF(COUNT(DISTINCT user_id), 0), 2)    AS activation_rate_pct

FROM mart_funnel
WHERE registration_timestamp <= CURRENT_DATE - INTERVAL '90 days'
GROUP BY 1, 2, 3
ORDER BY 1 DESC, 2;
```

### Interpretation
Platform-level Activation Rate of 18% is the current baseline. The 90-day target is 22%, driven by three product interventions: post-deposit asset module, order review fee consolidation, and referral budget reallocation. Channel-level activation rates should always be compared: Referral (47%) and Organic/SEO (36%) outperform the blended average; Paid Social (14%) and Email/CRM (11%) significantly underperform. A flat or declining activation rate trend across consecutive cohorts indicates either channel mix degradation or product regression.

### Common Pitfalls
- **Immature cohort inclusion:** Including cohorts registered less than 90 days ago creates a mechanically low Activation Rate that will self-correct as the cohort matures. Always filter to cohorts with at least 90 days of maturity.
- **Blending channels:** The blended Activation Rate is useful for executive reporting but meaningless for product decisions. Always break down by channel before diagnosing causes.
- **Counting trades, not traders:** Activation Rate is a user-level metric. A user who places 10 trades counts once in the numerator. Do not sum trade counts.
- **Confusing Activation Rate with Trading Participation Rate:** Activation Rate is computed over all registrants. Trading Participation Rate (funded users → first trade) is computed over funded users only. These answer different questions and must never be substituted for each other.

### Example Calculation
- Registered users in cohort (90+ days mature): 4,200
- Users with a confirmed first trade within 90 days: 756
- **Activation Rate = (756 / 4,200) × 100 = 18.0%**
- Target: 22.0% | Gap: 4 percentage points | Incremental traders required: ~168

### Executive Use Case
Reviewed weekly by VP Product and Head of Growth as the primary growth efficiency indicator. Activation Rate is the denominator of the CAC efficiency argument: any product investment must demonstrate a credible path to improving this rate to be prioritised over acquisition spend increases.

---

## KPI 05 — D1 / D7 / D30 Retention Rate

**Tier:** 2 — Operational KPI
**Owner:** Head of Product / Growth Manager
**Reporting Frequency:** Weekly (D7, D30); Daily monitoring (D1)

---

### Formal Definition
Retention Rate at day N (D1, D7, D30) is the percentage of users who completed their first trade and subsequently recorded a qualifying activity — defined as a trade execution or an active platform session of ≥60 seconds — within a rolling window ending on day N after their first trade date.

- **D1 Retention:** Qualifying activity on calendar day 1 following first trade
- **D7 Retention:** Qualifying activity on any day within days 1–7 post-first-trade
- **D30 Retention:** Qualifying activity on any day within days 1–30 post-first-trade

### Business Meaning
Retention metrics are the compounding asset of the platform's revenue model. D30 retained users generate 3.2 times the revenue of users who complete only a single trade. This multiplier captures repeat trading, increasing trade size as users build platform familiarity, and the growing probability of margin and premium product adoption. Each retention tier is also a leading indicator of the next: users who are D1 retained are structurally more likely to be D7 retained; D7 retained users are more likely to be D30 retained. Improving retention at any tier has cascading revenue effects downstream.

### Formula

```
Retention Rate (Dn) = (Activated Users with Qualifying Activity by Day N / Total Activated Users) × 100
```

### Numerator
Count of distinct `user_id` values where `first_trade_timestamp IS NOT NULL` AND at least one event with `event_name IN ('trade_executed', 'session_start')` and `session_duration_seconds >= 60` occurs within the defined day window post-first-trade.

### Denominator
Count of distinct `user_id` values where `first_trade_timestamp IS NOT NULL` and the first trade occurred at least N days ago (mature cohort only).

### Grain
User-level, anchored to first-trade date. Aggregated to weekly first-trade cohorts for trend analysis.

### SQL Logic

```sql
-- Source: mart_funnel (Gold), funnel_events_clean (Silver)
-- Grain: weekly first-trade cohort, D1 / D7 / D30 flags

WITH activated_users AS (
    SELECT
        user_id,
        DATE_TRUNC('week', first_trade_timestamp)   AS first_trade_cohort_week,
        first_trade_timestamp,
        acquisition_channel
    FROM mart_funnel
    WHERE first_trade_timestamp IS NOT NULL
),

retention_events AS (
    SELECT
        fec.user_id,
        fec.event_timestamp,
        fec.event_name,
        fec.properties->>'session_duration_seconds' AS session_duration_seconds
    FROM funnel_events_clean fec
    WHERE fec.event_name IN ('trade_executed', 'session_start')
),

user_retention AS (
    SELECT
        au.user_id,
        au.first_trade_cohort_week,
        au.acquisition_channel,

        MAX(CASE
            WHEN re.event_timestamp::DATE
                 = au.first_trade_timestamp::DATE + INTERVAL '1 day'
             AND (re.event_name = 'trade_executed'
                  OR CAST(re.session_duration_seconds AS INT) >= 60)
            THEN 1 ELSE 0 END)                      AS retained_d1,

        MAX(CASE
            WHEN re.event_timestamp::DATE
                 BETWEEN au.first_trade_timestamp::DATE + INTERVAL '1 day'
                     AND au.first_trade_timestamp::DATE + INTERVAL '7 days'
             AND (re.event_name = 'trade_executed'
                  OR CAST(re.session_duration_seconds AS INT) >= 60)
            THEN 1 ELSE 0 END)                      AS retained_d7,

        MAX(CASE
            WHEN re.event_timestamp::DATE
                 BETWEEN au.first_trade_timestamp::DATE + INTERVAL '1 day'
                     AND au.first_trade_timestamp::DATE + INTERVAL '30 days'
             AND (re.event_name = 'trade_executed'
                  OR CAST(re.session_duration_seconds AS INT) >= 60)
            THEN 1 ELSE 0 END)                      AS retained_d30

    FROM activated_users au
    LEFT JOIN retention_events re ON au.user_id = re.user_id
    GROUP BY 1, 2, 3
)

SELECT
    first_trade_cohort_week,
    acquisition_channel,
    COUNT(user_id)                                                  AS activated_users,
    SUM(retained_d1)                                                AS retained_d1_count,
    SUM(retained_d7)                                                AS retained_d7_count,
    SUM(retained_d30)                                               AS retained_d30_count,
    ROUND(SUM(retained_d1)  * 100.0 / NULLIF(COUNT(user_id),0),2)  AS d1_retention_pct,
    ROUND(SUM(retained_d7)  * 100.0 / NULLIF(COUNT(user_id),0),2)  AS d7_retention_pct,
    ROUND(SUM(retained_d30) * 100.0 / NULLIF(COUNT(user_id),0),2)  AS d30_retention_pct
FROM user_retention
GROUP BY 1, 2
ORDER BY 1 DESC;
```

### Interpretation
Retail trading platforms typically see D7 retention of 25–40% and D30 retention of 15–30%. The key structural pattern is the D3 cliff: users who do not return within three days of their first trade have significantly degraded D7 retention probability. D30 retained users generating 3.2× the revenue of single-trade users means a 5-percentage-point improvement in D30 retention from 40% to 45% across 10,500 funded users annually represents approximately $386,000 in incremental 90-day revenue.

### Common Pitfalls
- **Undefined qualifying activity:** Without a precise definition, analysts may count page views or background API calls as retention events, artificially inflating the metric. The definition must specify minimum session duration.
- **Immature cohort inclusion:** Users whose first trade occurred fewer than N days ago cannot have a meaningful Dn retention calculation. Always filter to mature cohorts.
- **Event deduplication failures:** Duplicate session events (1.1% raw duplication rate) must be handled at the Silver layer before retention queries execute.
- **Confusing D7 retention with "active in week 1":** D7 retention is cumulative — any qualifying event in the 7-day window counts. Ensure the definition in code matches the definition reported to stakeholders.

### Example Calculation
- Activated users in first-trade cohort: 210
- Users with D1 qualifying activity: 97 → **D1 Retention = 46.2%**
- Users with D7 qualifying activity: 84 → **D7 Retention = 40.0%**
- Users with D30 qualifying activity: 63 → **D30 Retention = 30.0%**

### Executive Use Case
Used by Head of Product to evaluate the revenue impact of retention interventions. D30 Retention is a leading indicator of 90-day revenue per cohort. A cohort with D30 Retention of 45% versus 30% will generate approximately 60% more revenue over the subsequent 60 days — making it the highest-leverage metric for product investment justification after Activation Rate.

---
---

# SECTION 2: ACQUISITION ECONOMICS METRICS

---

## KPI 06 — Customer Acquisition Cost (CAC)

**Tier:** 1 — Business Financial KPI
**Owner:** CFO / Head of Growth
**Reporting Frequency:** Weekly

---

### Formal Definition
Customer Acquisition Cost (CAC) is the total marketing and sales expenditure incurred to acquire one new registered user, computed as total acquisition spend in a defined period divided by the total number of new user registrations in the same period.

> **Important:** This document also defines Adjusted CAC, which restates CAC relative to activated users (first-trade completions) rather than registrations. In all executive reporting, both metrics must be presented together.

### Business Meaning
CAC is the fundamental unit economics metric of any acquisition-dependent business. In the retail trading context, raw CAC (per registration) systematically understates the true cost of acquiring a revenue-generating user, because most registrants never trade. Raw CAC is useful for comparing spend efficiency within a channel (e.g., evaluating creative variants). It is insufficient for cross-channel budget allocation decisions, which require Adjusted CAC or Cost Per First Trade (CPFT).

### Formula

```
CAC = Total Acquisition Spend / Total New Registrations

Adjusted CAC = Total Acquisition Spend / Total First-Trade Completions
```

### Numerator
Sum of `spend` from `acquisition_spend` for the measurement period, filtered to the channel(s) under analysis.

### Denominator
Count of distinct `user_id` values in `users_enriched` where `registration_timestamp` falls within the measurement period, attributed to the same channel(s).

### Grain
Channel-campaign level. Computed daily, aggregated weekly and monthly. Cross-channel blended CAC is a reporting-layer aggregate, not a mart-level computation.

### SQL Logic

```sql
-- Source: mart_channel_economics (Gold)
-- Grain: channel, weekly

SELECT
    DATE_TRUNC('week', spend_date)          AS spend_week,
    channel,
    campaign_id,
    SUM(spend)                              AS total_spend,
    SUM(registrations)                      AS total_registrations,
    SUM(first_trade_completions)            AS total_first_trades,

    ROUND(SUM(spend)
        / NULLIF(SUM(registrations), 0), 2)             AS cac_per_registration,

    ROUND(SUM(spend)
        / NULLIF(SUM(first_trade_completions), 0), 2)   AS cac_per_first_trade

FROM mart_channel_economics
GROUP BY 1, 2, 3
ORDER BY 1 DESC, cac_per_first_trade ASC;
```

### Interpretation
Channel-level CAC (per registration): Paid Social $52 | Paid Search $74 | Organic $8 effective | Referral $31 | Email/CRM $14. The naive ranking inverts entirely when restated as Adjusted CAC per first trade: Referral $66 | Organic $22 effective | Paid Search $285 | Email/CRM $127 | Paid Social $371. Budget allocation must follow Adjusted CAC, not raw CAC.

### Common Pitfalls
- **Period mismatch:** Spend occurs in the acquisition period; activations occur over the following weeks. A strict same-period calculation understates CAC during growth phases. Use cohort-level attribution where possible.
- **Excluding content and overhead costs from organic CAC:** Organic CAC is not zero. Content production, SEO tooling, and associated headcount must be included.
- **Treating blended CAC as actionable:** The blended CAC is a reporting metric. Decisions must be made at channel and campaign level.

### Example Calculation
- Paid Social spend (month): $218,400
- Paid Social registrations (month): 4,200
- Paid Social first-trade completions (month): 588
- **Raw CAC = $218,400 / 4,200 = $52.00**
- **Adjusted CAC (CPFT) = $218,400 / 588 = $371.43**

### Executive Use Case
Reviewed by CFO monthly as the primary acquisition efficiency indicator. The gap between Raw CAC and Adjusted CAC is the executive summary of the platform's activation problem: the platform pays $52 to acquire a user with a 14% probability of generating revenue. Closing the activation gap from 14% to 20% on paid social would reduce Adjusted CAC from $371 to $260 without changing spend.

---

## KPI 07 — Cost Per First Trade (CPFT)

**Tier:** 1 — Business Financial KPI
**Owner:** CFO / Head of Growth
**Reporting Frequency:** Weekly

---

### Formal Definition
Cost Per First Trade (CPFT) is the total acquisition spend required to generate one user who executes a confirmed first trade on the platform, computed as total channel spend divided by the number of first-trade completions attributable to that channel in the same cohort period.

### Business Meaning
CPFT is the definitive channel efficiency metric for a trading platform. It is the financial answer to the question: "What does it actually cost to acquire a revenue-generating customer?" Unlike CAC (per registration), CPFT accounts for the full downstream funnel quality of each channel. CPFT is the metric that reveals the true economic ranking of acquisition channels and drives budget reallocation decisions.

### Formula

```
CPFT = Total Channel Spend / First-Trade Completions Attributed to Channel
```

### Numerator
Sum of `spend` from `mart_channel_economics` for the channel and period.

### Denominator
Count of distinct `user_id` values in `mart_funnel` where `first_trade_timestamp IS NOT NULL`, `acquisition_channel` matches the channel, and the cohort window aligns with the spend period (90-day activation window applied).

### Grain
Channel-campaign level. The 90-day activation window must be applied consistently: spend in month M is matched against first-trade completions from users registered in month M who activate within 90 days.

### SQL Logic

```sql
-- Source: mart_channel_economics (Gold)
-- Grain: channel, monthly spend cohort with 90-day activation window

WITH channel_spend AS (
    SELECT
        channel,
        DATE_TRUNC('month', spend_date)     AS spend_month,
        SUM(spend)                          AS total_spend
    FROM acquisition_spend
    GROUP BY 1, 2
),

channel_activations AS (
    SELECT
        acquisition_channel                             AS channel,
        DATE_TRUNC('month', registration_timestamp)     AS registration_month,
        COUNT(DISTINCT user_id)                         AS registrations,
        COUNT(DISTINCT CASE
            WHEN first_trade_timestamp IS NOT NULL
             AND first_trade_timestamp
                 <= registration_timestamp + INTERVAL '90 days'
            THEN user_id END)                           AS first_trades
    FROM mart_funnel
    WHERE registration_timestamp <= CURRENT_DATE - INTERVAL '90 days'
    GROUP BY 1, 2
)

SELECT
    cs.channel,
    cs.spend_month,
    cs.total_spend,
    ca.registrations,
    ca.first_trades,
    ROUND(cs.total_spend / NULLIF(ca.registrations, 0), 2)      AS cac_raw,
    ROUND(cs.total_spend / NULLIF(ca.first_trades, 0), 2)       AS cpft
FROM channel_spend cs
LEFT JOIN channel_activations ca
    ON cs.channel = ca.channel
    AND cs.spend_month = ca.registration_month
ORDER BY cs.spend_month DESC, cpft ASC;
```

### Interpretation
CPFT ranking (lowest = most efficient): Referral $66 | Organic/SEO $22 effective | Paid Search $285 | Email/CRM $127 | Paid Social $371. The marginal dollar of paid social generates one first trade per $1,310; the marginal dollar of referral generates one first trade per $198. Reallocating 15% of paid social budget ($480,000) to referral is expected to generate approximately 540 net incremental first traders annually and reduce blended CPFT from $214 to $196.

### Common Pitfalls
- **Using raw registration period instead of activation-adjusted cohort:** Matching spend to same-period registrations ignores that activation takes up to 90 days. Always allow the activation window to mature.
- **Referral incentive exclusion:** The referral CAC of $31 and CPFT of $66 include the referral incentive paid per referral. Incentive cost must be included in spend.
- **Organic CAC of $0:** Organic is never truly free. Content production, tooling, and headcount must be allocated to produce an honest CPFT comparison.

### Example Calculation
- Referral programme spend (quarter): $93,000
- Referral first-trade completions in cohort (90-day window): 1,409
- **CPFT = $93,000 / 1,409 = $66.00**
- vs. Paid Social CPFT: $371.43
- Efficiency ratio: Referral is 5.6× more efficient than Paid Social per first trade

### Executive Use Case
Used by Head of Growth and CFO to drive channel budget reallocation. CPFT is the financial input to the reallocation recommendation: shifting $480,000 from Paid Social to Referral generates approximately $425,000 in incremental 90-day revenue — a positive ROI on reallocation within the same quarter.

---

## KPI 08 — Return on Advertising Spend (ROAS)

**Tier:** 1 — Business Financial KPI
**Owner:** Head of Growth / CFO
**Reporting Frequency:** Weekly

---

### Formal Definition
Return on Advertising Spend (ROAS) is the ratio of revenue attributable to a specific advertising channel or campaign to the total spend of that channel or campaign in the same attribution window. For a trading platform, revenue is defined as the sum of trading-related income (commissions, spread revenue) generated by users acquired through the channel within a defined revenue attribution window (standard: 90 days from first trade).

### Business Meaning
ROAS converts channel spend into a revenue return ratio, enabling direct comparison across channels with different cost structures and conversion profiles. A ROAS of 2.0× means the channel returns $2 in revenue for every $1 spent. For a trading platform, ROAS below 1.0× means the channel is destroying value in the short term. ROAS is the complement of CPFT: where CPFT measures the cost of acquiring a trader, ROAS measures the revenue return on that acquisition cost.

### Formula

```
ROAS = 90-Day Attributed Revenue / Total Channel Spend
```

### Numerator
Sum of `total_revenue_90d` from `mart_revenue`, filtered to users whose `acquisition_channel` matches the channel, and whose `first_trade_timestamp` is within the cohort window. Revenue includes commissions, spread, and margin interest; excludes float income (not driven by advertising).

### Denominator
Sum of `spend` from `acquisition_spend` for the channel and cohort period.

### Grain
Channel-campaign level. 90-day attribution window applied consistently to all revenue.

### SQL Logic

```sql
-- Source: mart_channel_economics (Gold), mart_revenue (Gold)
-- Grain: channel, monthly registration cohort

SELECT
    mce.channel,
    mce.registration_month,
    mce.total_spend,
    COALESCE(SUM(mr.revenue_90d), 0)                        AS attributed_revenue_90d,
    ROUND(COALESCE(SUM(mr.revenue_90d), 0)
        / NULLIF(mce.total_spend, 0), 4)                    AS roas_90d
FROM mart_channel_economics mce
LEFT JOIN mart_revenue mr
    ON mce.channel = mr.acquisition_channel
    AND mce.registration_month
        = DATE_TRUNC('month', mr.registration_timestamp)
GROUP BY 1, 2, 3
ORDER BY 1, roas_90d DESC;
```

### Interpretation
A ROAS of 1.0× is breakeven on direct 90-day revenue. Referral and Organic channels are expected to deliver 90-day ROAS of 2.0–3.5×. Paid Social is expected to deliver below 1.0× given its low activation quality. A ROAS below 1.0× on a channel receiving more than 20% of acquisition budget requires either an activation improvement plan or a budget reallocation recommendation within the same planning cycle.

### Common Pitfalls
- **Ignoring the revenue attribution window:** A ROAS computed at 30 days significantly understates the true return for retained users. Always specify the window when reporting.
- **Including float revenue in the ROAS numerator:** Float income is not driven by advertising. Including it overstates advertising return.
- **Platform-level ROAS blending:** Blended ROAS obscures channel-level variation. Always report by channel.

### Example Calculation
- Referral channel spend (quarter): $93,000
- 90-day attributed revenue from referral cohort: $279,000
- **ROAS = $279,000 / $93,000 = 3.0×**
- Paid Social: $218,400 spend / $98,280 revenue = **0.45× ROAS** (value-destroying at 90-day window)

### Executive Use Case
Used by CFO and Head of Growth to evaluate whether paid channels generate positive economic returns within the planning horizon. A sustained ROAS below 1.0× is the quantitative trigger for a budget reallocation proposal to the executive team.

---
---

# SECTION 3: REVENUE PER USER METRICS

---

## KPI 09 — Average Revenue Per User (ARPU)

**Tier:** 1 — Business Financial KPI
**Owner:** CFO / Head of Product
**Reporting Frequency:** Monthly

---

### Formal Definition
Average Revenue Per User (ARPU) is the total trading-related revenue generated in a defined period divided by the total number of registered users in the same period, regardless of whether those users traded. ARPU includes all revenue streams attributable to users: commissions, spread, margin interest, and float income.

### Business Meaning
ARPU is an aggregate platform health metric. Because it includes non-trading users in the denominator, ARPU is structurally suppressed by low Activation Rate. A platform with an 18% Activation Rate will have an ARPU approximately 5.5× lower than a platform with 100% activation and the same revenue per trader. ARPU is most useful for period-over-period comparison and investor reporting. It is not useful for product-level decisions without segmentation.

### Formula

```
ARPU = Total Revenue (Period) / Total Registered Users (Period)
```

### Numerator
Sum of all revenue items in `mart_revenue` where `revenue_timestamp` falls within the measurement period.

### Denominator
Count of distinct `user_id` values in `users_enriched` where `registration_timestamp` falls within the measurement period, or a rolling active user count — the basis must be explicitly stated in all report outputs.

### Grain
Platform-level monthly. Can be broken down by acquisition channel and cohort month.

### SQL Logic

```sql
-- Source: mart_revenue (Gold), users_enriched (Silver)
-- Grain: monthly

SELECT
    DATE_TRUNC('month', r.revenue_timestamp)        AS revenue_month,
    COUNT(DISTINCT u.user_id)                        AS registered_users,
    ROUND(SUM(r.total_revenue), 2)                   AS total_revenue,
    ROUND(SUM(r.total_revenue)
        / NULLIF(COUNT(DISTINCT u.user_id), 0), 4)   AS arpu
FROM users_enriched u
LEFT JOIN mart_revenue r
    ON u.user_id = r.user_id
    AND DATE_TRUNC('month', r.revenue_timestamp)
        = DATE_TRUNC('month', u.registration_timestamp)
GROUP BY 1
ORDER BY 1 DESC;
```

### Interpretation
ARPU is most meaningful as a trend metric. A rising ARPU against a stable registered user base indicates improving activation or retention. A falling ARPU against a growing registered user base may indicate acquisition of lower-quality cohorts. ARPU alone does not distinguish between "more users trading" and "same users trading more" — segmentation is required to determine the driver.

### Common Pitfalls
- **Period mismatch between revenue and user counts:** Revenue in a month includes revenue from users registered in prior months. Ensure the denominator is all active or registered users in the period, not just new registrations.
- **Confusing ARPU with ARPPU:** ARPU includes all users; ARPPU includes only paying users. Substituting one for the other misrepresents monetisation efficiency.

### Example Calculation
- Total registered users (month): 4,800
- Total revenue generated (month): $43,680
- **ARPU = $43,680 / 4,800 = $9.10 per user per month**

### Executive Use Case
Reported to investors and the board as a top-line efficiency indicator. Used by CFO to monitor whether per-user revenue is expanding or contracting relative to prior periods and to benchmark against publicly reported peer metrics.

---

## KPI 10 — Average Revenue Per Paying User (ARPPU)

**Tier:** 1 — Business Financial KPI
**Owner:** CFO / Head of Product
**Reporting Frequency:** Monthly

---

### Formal Definition
Average Revenue Per Paying User (ARPPU) is the total trading-related revenue generated in a defined period divided by the number of users who generated at least one revenue event (trade execution, margin charge, or fee payment) in the same period. ARPPU excludes non-trading, non-revenue users from the denominator.

### Business Meaning
ARPPU isolates the revenue productivity of the platform's active economic participants — users who are actually generating returns on the platform's acquisition investment. Where ARPU is diluted by non-trading users, ARPPU reflects the true revenue intensity of activated traders. A rising ARPPU indicates that active traders are trading more frequently, in larger sizes, or are adopting higher-value features (margin, options). ARPPU is the revenue metric most closely connected to product depth and trading experience quality.

### Formula

```
ARPPU = Total Revenue (Period) / Paying Users (Period)
```

### Numerator
Sum of all `total_revenue` values in `mart_revenue` for the measurement period.

### Denominator
Count of distinct `user_id` values in `mart_revenue` with `total_revenue > 0` in the measurement period.

### Grain
Platform-level monthly. Breakdowns by acquisition channel and first-trade cohort quarter are standard.

### SQL Logic

```sql
-- Source: mart_revenue (Gold)
-- Grain: monthly

SELECT
    DATE_TRUNC('month', revenue_timestamp)          AS revenue_month,
    COUNT(DISTINCT user_id)                          AS paying_users,
    ROUND(SUM(total_revenue), 2)                     AS total_revenue,
    ROUND(SUM(total_revenue)
        / NULLIF(COUNT(DISTINCT user_id), 0), 4)     AS arppu
FROM mart_revenue
WHERE total_revenue > 0
GROUP BY 1
ORDER BY 1 DESC;
```

### Interpretation
At $4.20 average revenue per trade and 4.7 trades in the first month, expected first-month ARPPU for newly activated users is approximately $19.74. D30 retained users who trade through month two and beyond will show ARPPU of $60–$80+ as trade frequency compounds. A sustained decline in ARPPU among existing traders signals either a reduction in trade frequency (churn precursor) or fee compression (competitive pressure on commission structure).

### Common Pitfalls
- **Float-only users inflating paying user count:** If float income is included in revenue and a funded non-trader earns minimal float, they count as a "paying user" and dilute ARPPU. Define "paying user" strictly as a user with a trade-related revenue event unless float reporting is explicitly separated.
- **Not separating first-month traders from repeat traders:** New traders have a different ARPPU profile from retained traders. Blending cohorts obscures whether ARPPU is driven by activation volume or retention depth.

### Example Calculation
- Paying users in month (users with ≥1 trade revenue event): 2,200
- Total trading revenue in month: $43,450
- **ARPPU = $43,450 / 2,200 = $19.75 per paying user per month**

### Executive Use Case
Used by the Head of Product to evaluate whether product improvements are increasing the depth of engagement among active traders. A post-launch ARPPU increase following the introduction of a new asset class or order type signals that traders are expanding activity, not merely continuing existing patterns.

---
---

# SECTION 4: LIFETIME VALUE METRICS

---

## KPI 11 — Lifetime Value (LTV)

**Tier:** 1 — Business Financial KPI
**Owner:** CFO / Head of Growth
**Reporting Frequency:** Monthly (modelled); Quarterly (validated against actuals)

---

### Formal Definition
Lifetime Value (LTV) is the total net revenue expected to be generated by a user over their entire relationship with the platform, from first trade to churn. LTV is a modelled forward-looking metric, not an observed metric. It is computed using observed 90-day revenue and a cohort-based retention multiplier that projects future revenue based on historical retention curves.

### Business Meaning
LTV is the financial ceiling of what a user relationship is worth to the platform. When compared to CAC, it determines whether the platform's acquisition economics are fundamentally positive or negative. LTV is the primary input to budget expansion decisions: if LTV > CAC, acquisition is creating value; if LTV < CAC, acquisition is destroying value regardless of growth rate. For a trading platform, LTV is critically sensitive to D30 retention: users retained at D30 generate 3.2× the revenue of single-trade users, making every retention investment a direct LTV improvement.

### Formula

```
LTV = ARPPU × Average Trading Lifetime (months) × Gross Margin

90-Day Observed Proxy:
LTV_90 = First-Month Revenue × D30 Retention Multiplier
       = $19.74 × [1 + (retention_rate × 2.2)]
```

### Numerator
Modelled: ARPPU per month × average active months before churn (from cohort survival analysis).
Observed proxy: 90-day cumulative revenue per user from `mart_revenue`.

### Denominator
Not applicable — LTV is a per-user metric, not a ratio.

### Grain
User-level model input; reported at cohort level (registration quarter) and channel level.

### SQL Logic

```sql
-- Source: mart_cohorts (Gold), mart_revenue (Gold)
-- Grain: registration quarter cohort — observed 90-day LTV proxy

WITH cohort_revenue AS (
    SELECT
        DATE_TRUNC('quarter', u.registration_timestamp)     AS cohort_quarter,
        u.acquisition_channel,
        u.user_id,
        COALESCE(SUM(r.total_revenue), 0)                   AS revenue_90d
    FROM users_enriched u
    LEFT JOIN mart_revenue r
        ON u.user_id = r.user_id
        AND r.revenue_timestamp
            <= u.registration_timestamp + INTERVAL '90 days'
    WHERE u.registration_timestamp <= CURRENT_DATE - INTERVAL '90 days'
    GROUP BY 1, 2, 3
)

SELECT
    cohort_quarter,
    acquisition_channel,
    COUNT(user_id)                                          AS cohort_size,
    ROUND(SUM(revenue_90d), 2)                             AS total_revenue_90d,
    ROUND(AVG(revenue_90d), 4)                             AS avg_ltv_90d_proxy,
    ROUND(PERCENTILE_CONT(0.5)
        WITHIN GROUP (ORDER BY revenue_90d), 4)            AS median_ltv_90d_proxy
FROM cohort_revenue
GROUP BY 1, 2
ORDER BY 1 DESC, avg_ltv_90d_proxy DESC;
```

### Interpretation
For the platform's activated user base — single-trade users (non-D30 retained): LTV proxy ≈ $19.74. D30 retained users: LTV proxy ≈ $63.17 (3.2× multiplier). The LTV difference between retained and non-retained users ($43.43 per user) is the financial argument for every D30 retention investment. Moving D30 retention from 40% to 45% across 10,500 funded users annually adds approximately 525 retained users, each generating an incremental $43.43, yielding approximately $22,800 in additional LTV annually.

### Common Pitfalls
- **Treating 90-day LTV as full LTV:** The 90-day proxy significantly understates true LTV for long-tenured traders active for years. Always label the time horizon explicitly.
- **Using average LTV without acknowledging skew:** LTV distributions in trading are heavily right-skewed. Report both mean and median.
- **Not applying gross margin:** LTV should be stated as net revenue contribution (after variable servicing costs), not gross revenue.

### Example Calculation
- Activated user, D30 retained: 4.7 trades × $4.20 = $19.74 first-month revenue
- D30 retention multiplier: $19.74 × 3.2 = **$63.17 estimated 90-day LTV**
- Non-retained activated user: **$19.74 estimated 90-day LTV**
- LTV uplift from D30 retention: **$43.43 per user**

### Executive Use Case
Used by CFO and Head of Growth as the primary input to acquisition budget justification. LTV is the ceiling on sustainable CAC: if LTV is $63, the platform can justify a CPFT up to $63 before unit economics become negative. LTV trajectory by cohort is also used to evaluate whether product changes are improving or degrading long-term monetisation.

---

## KPI 12 — LTV / CAC Ratio

**Tier:** 1 — Business Financial KPI
**Owner:** CFO / Head of Growth
**Reporting Frequency:** Monthly

---

### Formal Definition
LTV/CAC Ratio is the ratio of the estimated Lifetime Value of an acquired user to the Customer Acquisition Cost of acquiring that user. It measures the return multiple generated per dollar of acquisition investment and is the fundamental indicator of whether the platform's acquisition programme is creating or destroying enterprise value.

### Business Meaning
LTV/CAC is the single number that answers whether the platform's growth model is economically sustainable. A ratio of 1.0× means the platform recovers exactly its acquisition cost over the user's lifetime — zero economic profit from acquisition. A ratio of 3.0× is the conventional fintech benchmark for a healthy acquisition programme. A ratio below 1.0× means the platform is systematically destroying value through growth — it would be more profitable to stop acquiring customers than to continue at current efficiency levels.

### Formula

```
LTV/CAC = Estimated User LTV / Blended CAC (per registration)

By channel:
LTV/CAC (channel) = Channel LTV / Channel CAC
```

### Numerator
LTV per user (from KPI 11 model, at the relevant time horizon — standard: 90-day proxy for operational reporting, full-model LTV for strategic planning).

### Denominator
CAC per registration (from KPI 06) for the same channel and cohort period.

### Grain
Channel-level. Platform blended LTV/CAC is a weighted average across channels by registration volume.

### SQL Logic

```sql
-- Source: mart_channel_economics (Gold) joined to LTV estimates
-- Grain: channel, quarterly

WITH channel_cac AS (
    SELECT
        channel,
        DATE_TRUNC('quarter', spend_date)           AS spend_quarter,
        SUM(spend)                                   AS total_spend,
        SUM(registrations)                           AS total_registrations,
        ROUND(SUM(spend)
            / NULLIF(SUM(registrations), 0), 2)      AS cac
    FROM mart_channel_economics
    GROUP BY 1, 2
),

channel_ltv AS (
    SELECT
        acquisition_channel                                         AS channel,
        DATE_TRUNC('quarter', registration_timestamp)               AS cohort_quarter,
        ROUND(AVG(revenue_90d), 4)                                  AS avg_ltv_90d
    FROM (
        SELECT
            u.user_id,
            u.acquisition_channel,
            u.registration_timestamp,
            COALESCE(SUM(r.total_revenue), 0) AS revenue_90d
        FROM users_enriched u
        LEFT JOIN mart_revenue r
            ON u.user_id = r.user_id
            AND r.revenue_timestamp
                <= u.registration_timestamp + INTERVAL '90 days'
        WHERE u.registration_timestamp <= CURRENT_DATE - INTERVAL '90 days'
        GROUP BY 1, 2, 3
    ) sub
    GROUP BY 1, 2
)

SELECT
    cc.channel,
    cc.spend_quarter,
    cc.cac,
    cl.avg_ltv_90d,
    ROUND(cl.avg_ltv_90d / NULLIF(cc.cac, 0), 4)   AS ltv_cac_ratio
FROM channel_cac cc
LEFT JOIN channel_ltv cl
    ON cc.channel = cl.channel
    AND cc.spend_quarter = cl.cohort_quarter
ORDER BY cc.spend_quarter DESC, ltv_cac_ratio DESC;
```

### Interpretation
Referral channel: LTV/CAC expected at 2.0–2.5× (LTV ~$63 / CAC $31). Organic channel: LTV/CAC expected at 7.0–8.0× (LTV ~$63 / effective CAC $8). Paid Social: LTV/CAC below 0.5× at 90-day LTV horizon ($28 expected LTV / CAC $52). The LTV/CAC gap between Referral (2.0×) and Paid Social (0.5×) is the quantitative foundation of the referral budget reallocation recommendation.

### Common Pitfalls
- **Using the same LTV time horizon across channels:** A high-D30-retention channel shows dramatically higher LTV at 12 months than at 90 days. Ensure the time horizon is consistent and clearly labelled.
- **Ignoring CAC payback period:** A high LTV/CAC ratio is insufficient if the payback period exceeds the planning horizon. LTV/CAC must be read alongside CAC Payback Period.
- **Not distinguishing LTV/CAC from ROAS:** ROAS measures advertising return over a defined window; LTV/CAC measures full economic return over the user's lifetime. These are complementary, not interchangeable.

### Example Calculation
- Referral channel CAC: $31.00
- Referral channel 90-day LTV: $63.17
- **LTV/CAC = $63.17 / $31.00 = 2.04×**
- Paid Social LTV/CAC = $28.00 / $52.00 = **0.54×**
- Platform target LTV/CAC: 3.0× (requires improving activation rate or LTV per user)

### Executive Use Case
Used by CFO as the primary capital allocation input. A channel with LTV/CAC below 1.0× receives no incremental budget without a product-led activation improvement plan. A channel with LTV/CAC above 3.0× is a candidate for budget expansion in the next planning cycle.

---
---

# SECTION 5: FRICTION AND FAILURE METRICS

---

## KPI 13 — Order Abandonment Rate

**Tier:** 3 — Behavioural Product KPI (leading indicator of Activation Rate)
**Owner:** Product Analyst
**Reporting Frequency:** Daily

---

### Formal Definition
Order Abandonment Rate is the percentage of users who open an order ticket and do not submit a completed order within the same session, resulting in no trade execution. For first-trade analysis, the denominator is restricted to users attempting their first-ever order.

### Business Meaning
Order Abandonment Rate measures the conversion efficiency of the final stage before revenue is generated. A user who has registered, completed KYC, funded their account, and opened an order ticket has consumed the full cost of acquisition and onboarding — and is one action away from becoming a revenue-generating trader. Abandonment at this stage is the highest-value per-user dropout in the funnel. At 28% order review abandonment, the platform is losing approximately 28 cents of every funded-user investment at the last conversion gate. The primary drivers — order type confusion and fee line-item visibility — are both addressable through product changes requiring no backend engineering.

### Formula

```
Order Abandonment Rate = (Order Tickets Opened Without Submission / Total Order Tickets Opened) × 100
```

### Numerator
Count of distinct `session_id` values where `event_name = 'order_ticket_open'` exists AND no `event_name = 'order_submission'` follows within the same session.

### Denominator
Count of distinct `session_id` values where `event_name = 'order_ticket_open'` exists in the measurement window.

### Grain
Session-level for daily monitoring. User-level (first-trade attempt only) for activation analysis. Breakdowns: deposit amount tier, device type, order type attempted (market vs. limit), abandonment step (type selection / quantity entry / order review).

### SQL Logic

```sql
-- Source: funnel_events_clean (Silver), orders_enriched (Silver)
-- Grain: daily, by deposit amount tier and abandonment step

WITH order_tickets AS (
    SELECT
        fec.user_id,
        fec.session_id,
        DATE(fec.event_timestamp)                   AS event_date,
        de.amount                                    AS deposit_amount,
        CASE
            WHEN de.amount < 200    THEN 'Under $200'
            WHEN de.amount < 500    THEN '$200-$499'
            ELSE '$500+'
        END                                          AS deposit_tier,
        ROW_NUMBER() OVER (
            PARTITION BY fec.user_id
            ORDER BY fec.event_timestamp
        )                                            AS ticket_sequence
    FROM funnel_events_clean fec
    LEFT JOIN deposits_enriched de ON fec.user_id = de.user_id
    WHERE fec.event_name = 'order_ticket_open'
),

order_submissions AS (
    SELECT DISTINCT
        user_id,
        session_id
    FROM funnel_events_clean
    WHERE event_name = 'order_submission'
)

SELECT
    ot.event_date,
    ot.deposit_tier,
    COUNT(DISTINCT ot.session_id)                               AS order_tickets_opened,
    COUNT(DISTINCT CASE
        WHEN os.session_id IS NULL THEN ot.session_id END)      AS abandoned_tickets,
    ROUND(COUNT(DISTINCT CASE
        WHEN os.session_id IS NULL THEN ot.session_id END)
        * 100.0 / NULLIF(COUNT(DISTINCT ot.session_id), 0), 2) AS order_abandonment_rate_pct
FROM order_tickets ot
LEFT JOIN order_submissions os
    ON ot.session_id = os.session_id
GROUP BY 1, 2
ORDER BY 1 DESC, ot.deposit_tier;
```

### Interpretation
Overall order abandonment at 28% is the primary activation friction point after KYC dropout. Users with deposits under $200: 34% abandonment. Users with deposits over $500: 11% abandonment. Fee visibility is the primary driver — the fee represents a larger psychological proportion of the intended trade for small-deposit users. Replacing itemised fee display with a single total-cost figure on first-trade order review is projected to reduce abandonment from 28% to 20%, recovering approximately 520 order completions annually.

### Common Pitfalls
- **Session boundary ambiguity:** A user who abandons an order ticket and completes the trade in a subsequent session may be double-counted in the abandonment numerator. Ensure session IDs are correctly bounded.
- **Duplicate order confirmation events:** 1.1% of order confirmation events are duplicated in the raw stream (Silver layer cleaning required). Unhandled duplicates will undercount abandonment.
- **Not separating first-trade from repeat-trade abandonment:** First-trade abandonment has a different causal profile (unfamiliarity) from repeat-trade abandonment (friction with specific order type or asset class). Track separately.

### Example Calculation
- Order tickets opened by first-time traders (month): 6,500
- Sessions with no subsequent order submission: 1,820
- **Order Abandonment Rate = (1,820 / 6,500) × 100 = 28.0%**
- Under $200 deposit tier: 34.0% | $500+ deposit tier: 11.0%

### Executive Use Case
Reviewed by Product Manager daily and by the Head of Product weekly. A post-launch reduction in Order Abandonment Rate following the fee display consolidation experiment is the primary success metric for that intervention. A 5-percentage-point improvement generates approximately 325 incremental first trades monthly, worth approximately $6,400 in direct first-month revenue.

---

## KPI 14 — Deposit Failure Rate

**Tier:** 3 — Behavioural Product KPI (leading indicator of Funding Rate)
**Owner:** Product Analyst
**Reporting Frequency:** Daily

---

### Formal Definition
Deposit Failure Rate is the percentage of deposit initiation attempts that result in a failed deposit outcome — defined as any deposit initiation event not followed by a deposit confirmation event within 24 hours, with a confirmed failure code (bank redirect timeout, insufficient funds, method not supported, or system error).

### Business Meaning
Deposit Failure Rate measures the operational reliability of the funding flow. A failed deposit does not permanently prevent future funding attempts, but the recovery rate is low: only 34% of failed deposit users retry within 48 hours, and only 18% of those retries succeed — a net permanent loss rate of approximately 94% of initial failures. On mobile, deposit failure rate is 1.9× the desktop rate due to bank redirect flow interruptions, creating a device-specific product gap with quantifiable revenue consequences.

### Formula

```
Deposit Failure Rate = (Failed Deposit Attempts / Total Deposit Initiation Attempts) × 100
```

### Numerator
Count of `deposit_id` values in `deposits_raw` where `outcome = 'failed'` within the measurement window.

### Denominator
Count of `deposit_id` values in `deposits_raw` where `attempt_timestamp` falls within the measurement window. Each initiation event is counted independently.

### Grain
Attempt-level. Breakdowns by: deposit method, device type, failure code, platform (web/mobile), and acquisition channel.

### SQL Logic

```sql
-- Source: deposits_enriched (Silver)
-- Grain: daily, by device type and deposit method

SELECT
    DATE(de.attempt_timestamp)                      AS attempt_date,
    de.device_type,
    de.method                                       AS deposit_method,
    de.failure_code,
    COUNT(de.deposit_id)                            AS total_attempts,
    SUM(CASE WHEN de.final_deposit_outcome = 'failed'
        THEN 1 ELSE 0 END)                          AS failed_attempts,
    SUM(CASE WHEN de.final_deposit_outcome = 'confirmed'
        THEN 1 ELSE 0 END)                          AS successful_attempts,
    ROUND(SUM(CASE WHEN de.final_deposit_outcome = 'failed'
        THEN 1 ELSE 0 END)
        * 100.0 / NULLIF(COUNT(de.deposit_id), 0), 2)  AS deposit_failure_rate_pct,

    SUM(CASE
        WHEN de.final_deposit_outcome = 'failed'
         AND de.retry_within_48h = TRUE
        THEN 1 ELSE 0 END)                          AS failed_with_retry,
    SUM(CASE
        WHEN de.final_deposit_outcome = 'failed'
         AND de.retry_succeeded = TRUE
        THEN 1 ELSE 0 END)                          AS recovered_via_retry
FROM deposits_enriched de
GROUP BY 1, 2, 3, 4
ORDER BY 1 DESC, deposit_failure_rate_pct DESC;
```

### Interpretation
Platform-level deposit failure rate of 12% is within typical range for ACH-heavy platforms with mobile-first user bases. Mobile failure rate at approximately 22.8% (12% × 1.9) significantly exceeds the desktop rate. The primary failure codes are bank redirect timeout and insufficient funds flag. A failure rate above 15% on the primary deposit method warrants vendor escalation. Failure rate spikes on specific dates may indicate banking partner outages or rate-limit issues.

### Common Pitfalls
- **Null outcome records:** Deposits with null `outcome` (0.8% null session_id events in raw stream) must not be assumed to be failures or successes. Treat null outcomes as unknown and exclude from rate calculation until resolved.
- **Retry inflation of denominator:** A user who fails and retries generates two initiation events. The failure rate denominator counts attempts, not users. If a user-level failure rate is required, compute it explicitly as a separate metric.
- **Not segmenting by failure code:** Aggregated failure rate masks actionable signals. A spike in `bank_redirect_timeout` requires a mobile UX fix; a spike in `insufficient_funds` may indicate a market event affecting user liquidity.

### Example Calculation
- Total deposit initiation attempts (week): 2,100
- Failed attempts: 252
- **Deposit Failure Rate = (252 / 2,100) × 100 = 12.0%**
- Mobile failure rate: 22.8% | Desktop failure rate: 12.0%
- Failed attempts with retry within 48h: 86 (34.1%)
- Retry success rate: 18% → Net recoveries: 15 → Permanent failures: 237 (94%)

### Executive Use Case
Used by the Head of Product to monitor funding flow health and prioritise mobile deposit experience improvements. A 5-percentage-point improvement in mobile deposit failure rate (from 22.8% to 17.8%) at 17,500 mobile registrations annually generates approximately 500 additional funded users, of whom an estimated 52% will execute a first trade — producing approximately 260 incremental traders annually.

---
---

# SECTION 6: VELOCITY METRIC

---

## KPI 15 — Time to First Trade (TT1T)

**Tier:** 2 — Operational KPI
**Owner:** Head of Product / Growth Manager
**Reporting Frequency:** Weekly

---

### Formal Definition
Time to First Trade (TT1T) is the elapsed calendar time between a user's account registration timestamp and their first confirmed trade execution timestamp. It is reported as a median value (P50) and supplemented by P75 and P90 values to characterise the distribution. Users who never trade are excluded from this metric — they are captured by Activation Rate.

### Business Meaning
TT1T measures the velocity of the activation funnel. A long median TT1T indicates friction, hesitation, or structural delays in the onboarding flow. Each day a registered user delays their first trade is a day in which their intent to trade is exposed to decay — competing platforms, market sentiment changes, or simple loss of momentum. Platform cohort data shows that users who take more than 14 days to execute a first trade have significantly lower D7 and D30 retention rates, suggesting that fast activation is correlated with more committed traders. TT1T is also a diagnostic metric: segmenting by funnel stage identifies whether delay is concentrated in KYC processing, deposit clearing, or pre-trade exploration.

### Formula

```
TT1T (Median) = MEDIAN(first_trade_timestamp - registration_timestamp)
                for all users where first_trade_timestamp IS NOT NULL
```

### Numerator / Denominator
Not a ratio metric. Input is the vector of `(first_trade_timestamp - registration_timestamp)` in days, for all activated users in the cohort.

### Grain
User-level. Reported at: registration cohort week (primary), acquisition channel, device type, investor profile type.

### SQL Logic

```sql
-- Source: mart_funnel (Gold)
-- Grain: weekly registration cohort, by channel

SELECT
    DATE_TRUNC('week', registration_timestamp)          AS cohort_week,
    acquisition_channel,
    device_at_registration                              AS device_type,
    COUNT(DISTINCT user_id)                             AS activated_users,

    ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (
        ORDER BY EXTRACT(EPOCH FROM
            (first_trade_timestamp - registration_timestamp)) / 86400
    ), 1)                                               AS ttt_p50_days,

    ROUND(PERCENTILE_CONT(0.75) WITHIN GROUP (
        ORDER BY EXTRACT(EPOCH FROM
            (first_trade_timestamp - registration_timestamp)) / 86400
    ), 1)                                               AS ttt_p75_days,

    ROUND(PERCENTILE_CONT(0.90) WITHIN GROUP (
        ORDER BY EXTRACT(EPOCH FROM
            (first_trade_timestamp - registration_timestamp)) / 86400
    ), 1)                                               AS ttt_p90_days,

    -- Stage-level time decomposition
    ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (
        ORDER BY EXTRACT(EPOCH FROM
            (kyc_approved_timestamp - registration_timestamp)) / 86400
    ), 1)                                               AS reg_to_kyc_p50_days,

    ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (
        ORDER BY EXTRACT(EPOCH FROM
            (first_deposit_timestamp - kyc_approved_timestamp)) / 86400
    ), 1)                                               AS kyc_to_deposit_p50_days,

    ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (
        ORDER BY EXTRACT(EPOCH FROM
            (first_trade_timestamp - first_deposit_timestamp)) / 86400
    ), 1)                                               AS deposit_to_trade_p50_days

FROM mart_funnel
WHERE first_trade_timestamp IS NOT NULL
GROUP BY 1, 2, 3
ORDER BY 1 DESC;
```

### Interpretation
A median TT1T of 4–7 days is typical for a mid-market retail trading platform with standard KYC and ACH funding flows. A median TT1T below 3 days indicates a high-intent, low-friction acquisition mix (heavy referral and organic). A median TT1T above 10 days indicates systemic onboarding delays requiring stage-level decomposition. Stage decomposition is essential: if the KYC stage accounts for 6 of the 8 days in median TT1T, the product intervention should target KYC processing speed, not deposit UX. Users with TT1T above 14 days are at significantly elevated churn risk even after first trade.

### Common Pitfalls
- **Using mean instead of median:** TT1T distributions are right-skewed — some users take weeks or months to trade. The mean is pulled upward by long-tail users and misrepresents the typical experience. Always report median (P50) as the primary statistic, with P75 and P90 for distribution context.
- **Including non-activated users:** Users who never trade have an undefined TT1T. Excluding them from this metric is correct; they are captured by Activation Rate. Including null first-trade timestamps as 0-day or max-day values distorts the distribution.
- **Not decomposing by funnel stage:** TT1T as a single number is directionally useful but not actionable. Decompose into registration-to-KYC, KYC-to-deposit, and deposit-to-trade sub-intervals to identify the delay source.
- **KYC pending state inflating TT1T:** Users who enter a KYC pending state (5% of submissions, 2–5 day delay) contribute significantly to median TT1T. This component is vendor-dependent and should be reported separately from product-controllable delay.

### Example Calculation

| Metric | Value |
|---|---|
| Activated users in cohort | 756 |
| Median TT1T (P50) | 6.2 days |
| P75 TT1T | 11.4 days |
| P90 TT1T | 18.7 days |
| Registration-to-KYC (P50) | 1.8 days |
| KYC-to-Deposit (P50) | 2.4 days |
| Deposit-to-First-Trade (P50) | 2.0 days |

### Executive Use Case
Reviewed by the Head of Product to evaluate whether activation velocity is improving across cohorts. A post-intervention reduction in median TT1T (e.g., from 6.2 to 4.8 days following the post-deposit asset exploration module launch) indicates that funded users are reaching first trade faster — which is correlated with higher D7 retention and higher 90-day LTV. TT1T trend direction is a leading indicator of Activation Rate trend direction by approximately 2–3 weeks.

---
---

# APPENDICES

---

## Appendix A: KPI Tier Summary

| KPI | Tier | Primary Owner | Reporting Frequency |
|---|---|---|---|
| Registration Rate | 3 | Product Analyst | Daily |
| KYC Approval Rate | 2 | Growth Manager | Daily |
| Funding Rate | 2 | Head of Product | Daily |
| Activation Rate | 1 | Head of Growth | Weekly |
| D1 / D7 / D30 Retention | 2 | Head of Product | Weekly |
| CAC | 1 | CFO / Head of Growth | Weekly |
| CPFT | 1 | CFO / Head of Growth | Weekly |
| ROAS | 1 | Head of Growth | Weekly |
| ARPU | 1 | CFO | Monthly |
| ARPPU | 1 | CFO / Head of Product | Monthly |
| LTV | 1 | CFO / Head of Growth | Monthly |
| LTV / CAC | 1 | CFO / Head of Growth | Monthly |
| Order Abandonment Rate | 3 | Product Analyst | Daily |
| Deposit Failure Rate | 3 | Product Analyst | Daily |
| Time to First Trade | 2 | Head of Product | Weekly |

---

## Appendix B: Metric Dependency Map

```
Registration Rate
    └──► KYC Approval Rate
              └──► Funding Rate
                        └──► Activation Rate ◄──────────────┐
                                  ├──► D1 Retention          │
                                  ├──► D7 Retention          │
                                  └──► D30 Retention         │
                                            └──► LTV         │
                                                  └──► LTV/CAC
                                                        ▲
CAC (Raw) ──────────────────────────────────────────────┤
CPFT ───────────────────────────────────────────────────┘
ROAS ◄──── CPFT + LTV

ARPU   ◄──── Activation Rate × ARPPU
ARPPU  ◄──── D30 Retention × Trade Frequency

Order Abandonment Rate ──► Activation Rate    (leading indicator)
Deposit Failure Rate   ──► Funding Rate       (leading indicator)
Time to First Trade    ──► Activation Rate + D30 Retention  (velocity)
```

---

## Appendix C: Data Source Reference

| Mart / Table | Layer | Primary KPIs Sourced |
|---|---|---|
| `mart_funnel` | Gold | Registration Rate, KYC Approval Rate, Funding Rate, Activation Rate, TT1T |
| `mart_cohorts` | Gold | D1/D7/D30 Retention, LTV proxy |
| `mart_channel_economics` | Gold | CAC, CPFT, ROAS, LTV/CAC |
| `mart_revenue` | Gold | ARPU, ARPPU, LTV, ROAS numerator |
| `mart_segments` | Gold | Behavioural driver inputs, segment-level KPIs |
| `deposits_enriched` | Silver | Deposit Failure Rate, Funding Rate |
| `kyc_final_status` | Silver | KYC Approval Rate |
| `funnel_events_clean` | Silver | Order Abandonment Rate, D1 Retention |
| `acquisition_spend` | Bronze/Silver | CAC, CPFT, ROAS denominator |

---

## Appendix D: Metric Governance Rules

1. **Single source of truth:** All KPIs must be computed from Gold-layer mart tables only. Raw or Bronze-layer queries in dashboards or executive reports are not permitted.

2. **Cohort maturity requirement:** Any KPI that uses a time window (Activation Rate: 90 days; Funding Rate: 30 days; Retention: D7/D30) must exclude immature cohorts. The data pipeline must enforce maturity flags at the mart level.

3. **Null handling standard:** `NULLIF(denominator, 0)` must be applied to all ratio computations. Division by zero must never propagate as an error or as infinity in any reporting layer.

4. **Deduplication requirement:** Event-level KPIs (Order Abandonment, Deposit Failure) must source from `funnel_events_clean` (Silver), which applies deduplication logic. Raw event tables (`events_raw`) must not be queried directly in KPI computations.

5. **Window labelling:** Any LTV, ROAS, or revenue metric must explicitly label its time window in all report outputs. "LTV" without a time horizon is not a compliant metric label under this governance framework.

6. **Version control:** This dictionary is version-controlled. Any change to a KPI formula, numerator, denominator, or grain requires a version increment, a changelog entry, and communication to all metric owners listed in Appendix A.

7. **Experiment isolation:** During A/B experiments, KPI computations must segment by `experiment_arm` to prevent treatment and control population mixing in reported metrics.

---

## Appendix E: Glossary of Terms

| Term | Definition |
|---|---|
| **Activated User** | A registered user who has completed at least one confirmed trade |
| **CAC Payback Period** | Months required for a user's cumulative revenue to recover their CAC |
| **Cohort** | A group of users sharing a common entry event (e.g., registration week) |
| **Confirmed Deposit** | A deposit with a `deposit_confirmed` event and no subsequent reversal |
| **First Trade** | The first confirmed `order_status = 'executed'` event for a given `user_id` |
| **Funded User** | A user with at least one confirmed deposit and a positive account balance |
| **Grain** | The unit at which a metric is computed (user, session, day, cohort) |
| **KYC** | Know Your Customer — mandatory regulatory identity verification process |
| **Mature Cohort** | A cohort for which the full measurement window has elapsed |
| **PFOF** | Payment for Order Flow — revenue from routing orders to market makers |
| **Qualifying Activity** | A trade execution or active session ≥60 seconds (used in retention definition) |
| **Registration** | A completed account creation event producing a unique `user_id` |
| **Retention Window** | The calendar days post-first-trade within which a qualifying activity must occur |
| **Trading Participation Rate** | Funded users → first-trade completions (distinct from Activation Rate) |

---

*End of KPI Dictionary — Version 1.0*
*Next document in series: Data Architecture & ERD*
*Classification: Internal | Product Analytics Initiative | Retail Trading Platform*
