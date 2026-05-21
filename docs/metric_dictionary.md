# Metric Dictionary
## Retail Trading Platform | Product Growth Analytics Initiative
### KPI Governance Reference | Classification: Internal

---

> **Governing Principle:** A metric that cannot be traced to a financial or growth
> outcome is not a KPI — it is a vanity metric. Every entry here satisfies the
> traceability requirement. Metric definitions are authoritative. No dashboard,
> report, or executive presentation may compute these differently.

---

## Tier Classification

| Tier   | Description                              | Owner              | Cadence  |
|--------|------------------------------------------|--------------------|----------|
| Tier 1 | Business Financial KPIs                  | CFO, Head of Growth | Weekly  |
| Tier 2 | Operational KPIs                         | VP Product, Growth Manager | Daily |
| Tier 3 | Behavioural Product KPIs (leading indicators) | Product Analyst | Daily |

---

---

## KPI 01 — Registration Rate

**Tier:** 3 | **Owner:** Product Analyst | **Cadence:** Daily

| Field        | Value |
|--------------|-------|
| **Formula**  | `Completed Registrations / Registration Page Loads × 100` |
| **Numerator** | COUNT DISTINCT user_id WHERE event_name = 'registration_complete' |
| **Denominator** | COUNT DISTINCT session_id WHERE event_name = 'page_load' AND page = 'registration' |
| **Grain**    | Daily or by channel |
| **Gold Table** | mart_funnel (numerator) + silver_events_clean (denominator) |

**Business Meaning:**
Measures the efficiency of the top-of-funnel experience. Because all downstream
funnel costs (KYC, deposit) are denominated per registration, compression in
registration rate amplifies cost at every subsequent stage. A 1pp improvement in
registration rate compounds through the funnel.

**Interpretation:**
- > 60%: Strong — channel intent quality is high; form friction is low
- 40–60%: Average — investigate form length, page speed, mobile rendering
- < 40%: Critical — potential channel quality issue or product friction spike

**Common Pitfalls:**
- Including bot traffic in denominator (inflates page loads → deflates rate)
- Counting `registration_start` instead of `registration_complete` in numerator
- Not deduplicating sessions (multi-tab users inflate denominator)

**Example:** 50,000 registrations / 95,000 registration page load sessions = 52.6%

---

## KPI 02 — KYC Approval Rate

**Tier:** 2 | **Owner:** Head of Product | **Cadence:** Daily

| Field        | Value |
|--------------|-------|
| **Formula**  | `KYC Approved Users / Registered Users × 100` |
| **Numerator** | COUNT DISTINCT user_id WHERE is_kyc_approved = TRUE |
| **Denominator** | COUNT DISTINCT user_id in silver_users_clean |
| **Grain**    | User; aggregated by channel / cohort |
| **Gold Table** | mart_funnel |

**Business Meaning:**
The KYC gate is the highest-friction regulatory step. Unlike registration, KYC
requires real identity documents and a compliance review. The KYC Approval Rate
measures how many registered users successfully pass this gate. A user who fails
KYC cannot deposit, trade, or generate revenue. KYC drop-off is one of the two
largest levers in funnel economics (alongside activation rate).

**Interpretation:**
- > 85%: Excellent — minimal unnecessary friction in KYC flow
- 70–85%: Normal range — some ID verification failures expected
- < 70%: Investigate — potential product flow issue or high-fraud channel traffic

**Common Pitfalls:**
- Using `kyc_submission` event count as numerator (over-counts attempts, not approvals)
- Not deduplicating KYC events — a user who retries adds duplicate rows
- Computing rate against KYC starters only (loses visibility into users who never started KYC)

**Example:** 17,101 approved / 50,000 registered = 34.2% (based on events data)

---

## KPI 03 — Funding Rate

**Tier:** 2 | **Owner:** Head of Product | **Cadence:** Daily

| Field        | Value |
|--------------|-------|
| **Formula**  | `Funded Users / KYC Approved Users × 100` |
| **Numerator** | COUNT DISTINCT user_id WHERE is_funded = TRUE |
| **Denominator** | COUNT DISTINCT user_id WHERE is_kyc_approved = TRUE |
| **Grain**    | User; aggregated by channel / cohort / deposit method |
| **Gold Table** | mart_funnel |

**Business Meaning:**
Funding Rate measures the bridge between regulatory approval and commercial
commitment. A user who is KYC-approved but does not fund has passed all friction
gates and still did not commit capital — this represents a product or motivation
failure, not a compliance failure. Funding Rate is the key lever between KYC
and revenue generation.

**Interpretation:**
- > 70%: Strong — effective post-KYC deposit nudge
- 50–70%: Average — investigate deposit method friction, minimum deposit thresholds
- < 50%: Critical — examine whether deposit CTA is prominent, minimum deposit too high

**Pitfalls:**
- Including failed deposit attempts in numerator (only confirmed deposits count)
- Computing against all registered users (loses specificity — KYC-approved is correct denominator)

---

## KPI 04 — Activation Rate

**Tier:** 1 | **Owner:** Head of Growth | **Cadence:** Weekly

| Field        | Value |
|--------------|-------|
| **Formula**  | `First Trade Users / Funded Users × 100` |
| **Numerator** | COUNT DISTINCT user_id WHERE is_first_trade = TRUE |
| **Denominator** | COUNT DISTINCT user_id WHERE is_funded = TRUE |
| **Grain**    | User; aggregated by channel / cohort / investor profile |
| **Gold Table** | mart_funnel |

**Business Meaning:**
Activation Rate is the most commercially critical conversion metric in the
platform. A funded user who has not traded is a zero-commission user. They
generate only float revenue (idle cash interest). The first trade is the moment
the platform's primary revenue stream switches on. At this platform, the stated
target rate is 18% of all registered users — Activation Rate against funded users
is the precise operational lever.

**Interpretation:**
- > 80% of funded users trading: Best-in-class — indicates minimal post-deposit friction
- 60–80%: Competitive range
- < 60%: Critical — investigate: is discovery flow sufficient? Are order flows too complex?

**Pitfalls:**
- Using `order_submitted` event as proxy for execution (includes failed/abandoned orders)
- Only `order_status = 'confirmed'` from silver_orders_clean is a valid trade
- Not excluding paper/demo trades if they exist in the order table

---

## KPI 05 — D1 Retention

**Tier:** 2 | **Owner:** Head of Product | **Cadence:** Weekly

| Field        | Value |
|--------------|-------|
| **Formula**  | `Users Active on Day 1 After First Trade / Activated Users × 100` |
| **Numerator** | COUNT user_id with event or order on DATE(first_trade_at) + 1 day |
| **Denominator** | COUNT user_id WHERE is_first_trade = TRUE |
| **Grain**    | Cohort-week |
| **Gold Table** | mart_retention |

**Business Meaning:**
D1 Retention is a leading indicator of the first-trade experience quality.
A user who does not return the day after their first trade likely had a
disappointing or confusing experience. D1 Retention predicts D7 and D30: it is
the earliest signal in the retention decay curve.

---

## KPI 06 — D7 Retention

**Tier:** 1 | **Owner:** Head of Growth | **Cadence:** Weekly

| Field        | Value |
|--------------|-------|
| **Formula**  | `Users Active in Days 2–7 After First Trade / Activated Users × 100` |
| **Numerator** | COUNT user_id with event or order within 7 days of first_trade_at |
| **Denominator** | COUNT user_id WHERE is_first_trade = TRUE |
| **Grain**    | Cohort-week / cohort-month |
| **Gold Table** | mart_retention |

**Business Meaning:**
D7 Retention is the primary retention KPI for the platform. A trader who returns
within the first week has formed a habit. Trading behavior follows a power-law:
users who trade in week 1 are significantly more likely to trade in months 2–6.
D7 Retention is the leading indicator of LTV.

**Interpretation:**
- > 45%: Strong trading platform retention
- 30–45%: Average
- < 30%: Investigate new user onboarding and post-first-trade communication

---

## KPI 07 — D30 Retention

**Tier:** 1 | **Owner:** CFO / Head of Growth | **Cadence:** Monthly

| Field        | Value |
|--------------|-------|
| **Formula**  | `Users Active in Days 8–30 After First Trade / Activated Users × 100` |
| **Numerator** | COUNT user_id with trade or event within 30 days of first_trade_at |
| **Denominator** | COUNT user_id WHERE is_first_trade = TRUE |
| **Grain**    | Cohort-month |
| **Gold Table** | mart_retention |

**Business Meaning:**
D30 Retention is the indicator of whether the platform has generated a habit
trader versus an impulse trader. Users retained at D30 are candidates for margin
product upsell, referral program participation, and premium feature conversion.
D30 Retention is the primary input to LTV modelling.

---

## KPI 08 — Customer Acquisition Cost (CAC)

**Tier:** 1 | **Owner:** CFO / Head of Growth | **Cadence:** Weekly

| Field        | Value |
|--------------|-------|
| **Formula**  | `Total Marketing Spend / Total Registered Users` |
| **Numerator** | SUM(spend) from silver_acquisition_clean for the measurement period |
| **Denominator** | COUNT DISTINCT user_id in silver_users_clean for same period |
| **Grain**    | Channel × campaign × cohort_month |
| **Gold Table** | mart_channel_economics |

**Business Meaning:**
CAC is the average cost to acquire one registered user. It is the cost basis
against which all downstream revenue must be evaluated. CAC per se is not a
decision metric — it must always be evaluated relative to LTV. A high CAC from
a channel with 90% activation is better economics than a low CAC from a channel
with 5% activation.

**Segmented View:** CAC should always be broken down by channel. Blended CAC
obscures the fact that organic users have near-zero CAC while paid social users
may cost $50+ per registration.

**Common Pitfalls:**
- Using all-time spend ÷ current user count (survivorship bias)
- Not matching spend period to registration cohort period
- Including organic/referral users in denominator when computing paid CAC specifically

**Example:** $9,060 spend / 180 registrations from paid_social = $50.33 CAC (paid social)

---

## KPI 09 — Cost Per First Trade (CPFT)

**Tier:** 1 | **Owner:** CFO / Head of Growth | **Cadence:** Weekly

| Field        | Value |
|--------------|-------|
| **Formula**  | `Total Marketing Spend / Total First-Trade Users` |
| **Numerator** | SUM(spend) for the measurement period |
| **Denominator** | COUNT DISTINCT user_id WHERE is_first_trade = TRUE, for same period/channel |
| **Grain**    | Channel × campaign × cohort_month |
| **Gold Table** | mart_channel_economics |

**Business Meaning:**
CPFT is the economically meaningful acquisition cost — it is the cost to acquire
a revenue-generating user (i.e., one who has actually traded). CAC measures the
cost to acquire a registered user, which may never trade. CPFT collapses the
entire funnel efficiency into a single number: the true cost of acquiring a
commission-generating customer.

**Interpretation:**
- Platform reference: $214 effective cost per trading customer (Business Context)
- Channels with CPFT below $150 are highly efficient
- Channels with CPFT above $400 should be scrutinised for ROI

**Pitfall:** Do not use `order_submitted` or `order_review` as the trade proxy —
only `order_status = 'confirmed'` represents a true first trade.

---

## KPI 10 — Return on Ad Spend (ROAS)

**Tier:** 1 | **Owner:** Head of Growth / CFO | **Cadence:** Weekly

| Field        | Value |
|--------------|-------|
| **Formula**  | `Total Revenue from Channel / Total Ad Spend for Channel` |
| **Numerator** | SUM(fee_amount) for users acquired from channel (confirmed orders) |
| **Denominator** | SUM(spend) from silver_acquisition_clean for channel |
| **Grain**    | Channel × campaign × cohort_month |
| **Gold Table** | mart_channel_economics |

**Business Meaning:**
ROAS is the direct revenue-per-dollar-spent measure for each acquisition channel.
It is the commercial return signal that determines whether to scale or cut a
channel. Note that fee_amount from orders is a revenue proxy — full platform
revenue would include spread and float, but these are not captured in the order
table.

**Interpretation:**
- ROAS > 1.5×: Channel is generating more revenue than its direct acquisition cost (positive, but LTV perspective needed)
- ROAS < 1.0×: Losing money on direct revenue alone — may still be justified if LTV is long
- Note: ROAS is a short-horizon metric; LTV/CAC is the long-horizon metric

---

## KPI 11 — Average Revenue Per User (ARPU)

**Tier:** 1 | **Owner:** CFO | **Cadence:** Monthly

| Field        | Value |
|--------------|-------|
| **Formula**  | `Total Fee Revenue / Total Registered Users` |
| **Numerator** | SUM(fee_amount) across all confirmed orders |
| **Denominator** | COUNT DISTINCT user_id in silver_users_clean |
| **Grain**    | Cohort-month; channel |
| **Gold Table** | mart_revenue |

**Business Meaning:**
ARPU measures the average revenue contribution of every registered user,
including non-payers (users who never traded). It is the broadest revenue
efficiency metric. Its primary use is cohort comparison: is a February cohort
generating more ARPU at 90 days than the January cohort? ARPU dilution (from
large numbers of non-trading users) is a direct signal of activation gap.

---

## KPI 12 — Average Revenue Per Paying User (ARPPU)

**Tier:** 1 | **Owner:** CFO | **Cadence:** Monthly

| Field        | Value |
|--------------|-------|
| **Formula**  | `Total Fee Revenue / Total Paying Users` |
| **Numerator** | SUM(fee_amount) across all confirmed orders |
| **Denominator** | COUNT DISTINCT user_id WHERE total_fees_paid > 0 |
| **Grain**    | Cohort-month |
| **Gold Table** | mart_revenue |

**Business Meaning:**
ARPPU isolates the revenue generated by active traders. Unlike ARPU (which
is diluted by non-traders), ARPPU reflects the monetization effectiveness
of the activated user base. Comparing ARPU and ARPPU reveals the activation
gap: a large spread between the two numbers means most users are non-paying,
which is an activation problem.

**Example:**
- Total revenue: $78,400 | Total users: 50,000 | Total paying users: 8,200
- ARPU = $1.57 | ARPPU = $9.56
- The gap reveals ~83.6% of users generate zero trading revenue

---

## KPI 13 — Lifetime Value (LTV)

**Tier:** 1 | **Owner:** CFO / Head of Growth | **Cadence:** Monthly

| Field        | Value |
|--------------|-------|
| **Formula**  | `ARPPU × Average Customer Lifetime (months)` |
| **Component 1** | ARPPU (as defined above) |
| **Component 2** | 1 / Monthly Churn Rate (derived from D30 retention cohort analysis) |
| **Grain**    | Cohort-month; channel |
| **Gold Table** | mart_revenue + mart_retention |

**Business Meaning:**
LTV is the expected total revenue from an average paying user over their full
lifetime on the platform. Combined with CAC, it is the governing metric for
acquisition investment decisions. If LTV > 3× CAC, the acquisition model is
commercially sound. If LTV < 2× CAC, the model is at risk.

**Important Caveat:** LTV is an estimate. For platforms with < 24 months of
cohort data, LTV must be modelled (projection), not observed. The Gold marts
provide the inputs but LTV itself requires a cohort survival model.

---

## KPI 14 — LTV/CAC Ratio

**Tier:** 1 | **Owner:** CFO | **Cadence:** Monthly

| Field        | Value |
|--------------|-------|
| **Formula**  | `LTV / CAC` |
| **Grain**    | Channel; cohort-month |
| **Gold Table** | mart_channel_economics + mart_revenue |

**Business Meaning:**
LTV/CAC is the single most important metric for evaluating whether the business's
acquisition model is economically sustainable. It answers the question: for every
dollar spent acquiring a user, how many dollars of lifetime revenue does that user
generate?

**Interpretation:**
- > 3.0×: Healthy — the business can scale acquisition
- 2.0–3.0×: Marginal — scaling requires operational efficiency improvement
- < 2.0×: Unsustainable — must improve funnel conversion or reduce acquisition cost
- < 1.0×: Destroying value with every dollar of ad spend

**Pitfall:** Never report LTV/CAC blended across channels. A 4× ratio for organic
paired with a 0.8× ratio for paid_social is not a 2.4× business — it is a business
with a broken paid acquisition channel that organic traffic is subsidising.

---

## Summary KPI Reference Table

| # | KPI | Formula | Gold Table | Tier |
|---|-----|---------|------------|------|
| 01 | Registration Rate | Registrations / Page Loads | mart_funnel + events | T3 |
| 02 | KYC Approval Rate | KYC Approved / Registered | mart_funnel | T2 |
| 03 | Funding Rate | Funded / KYC Approved | mart_funnel | T2 |
| 04 | Activation Rate | First Trade / Funded | mart_funnel | T1 |
| 05 | D1 Retention | Active D1 / Activated | mart_retention | T2 |
| 06 | D7 Retention | Active D7 / Activated | mart_retention | T1 |
| 07 | D30 Retention | Active D30 / Activated | mart_retention | T1 |
| 08 | CAC | Spend / Registrations | mart_channel_economics | T1 |
| 09 | CPFT | Spend / First Trades | mart_channel_economics | T1 |
| 10 | ROAS | Revenue / Spend | mart_channel_economics | T1 |
| 11 | ARPU | Revenue / All Users | mart_revenue | T1 |
| 12 | ARPPU | Revenue / Paying Users | mart_revenue | T1 |
| 13 | LTV | ARPPU × Lifetime | mart_revenue + mart_retention | T1 |
| 14 | LTV/CAC | LTV / CAC | cross-mart | T1 |
