# Product Growth Analytics — Retail Trading Platform

> **Classification:** Internal | Product Analytics / Growth Analytics
> **Industry:** Retail Securities Brokerage / Trading Platform

---

## Governing Business Question

> *Where in the onboarding and activation funnel are we losing funded potential, which user segments are most recoverable, and what specific product changes will generate the highest incremental revenue per acquisition dollar in the next 90 days?*

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Strategic Objectives](#2-strategic-objectives)
3. [Repository Structure](#3-repository-structure)
4. [Data Architecture](#4-data-architecture)
5. [KPI Framework](#5-kpi-framework)
6. [Analytical Modules](#6-analytical-modules)
7. [Dashboard Blueprint](#7-dashboard-blueprint)
8. [Key Findings & Recommendations](#8-key-findings--recommendations)
9. [Experimentation Framework](#9-experimentation-framework)
10. [Getting Started](#10-getting-started)
11. [Documentation Index](#11-documentation-index)

---

## 1. Project Overview

A retail trading platform acquires users at **$52–$74 per registration** depending on channel. Only **18%** of those users ever execute a trade, making the effective cost per activated trader **$214 on average**. The gap between registration and first trade is where growth efficiency is won or lost.

This initiative treats the onboarding and activation funnel as a **financial allocation problem** — not a UX problem. Every funnel stage consumes acquisition spend; only users who trade generate return on that spend. The cumulative lost acquisition value across a 12-month cohort of 50,000 registered users is approximately **$4.7M** in spend deployed against users who never trade.

The project is scoped to three deliverables:
- A **funnel diagnostic** that quantifies dropout by stage, channel, and device in dollar terms
- A **behavioral driver analysis** that identifies which in-product actions predict activation
- A **prioritized intervention roadmap** with financial models and A/B experiment designs

---

## 2. Strategic Objectives

The initiative is organized around four interconnected objectives that form a causal chain:

| Objective | Definition | Primary KPI | 90-Day Target |
|---|---|---|---|
| **Activation Efficiency** | Increase share of registered users who complete KYC, fund, and trade | Activation Rate | 18% → 22% |
| **Monetization Conversion** | Increase funded accounts that become active traders | Trading Participation Rate; RPFU | 52% → 59% funded-to-trade |
| **Acquisition Economics** | Restate channel performance from cost-per-registration to cost-per-activated-trader | CPFT by Channel; Blended CPFT | $214 → $196 blended CPFT |
| **Retention Quality** | Identify behavioral predictors of D7/D30 retention; translate to onboarding interventions | D7 & D30 Retention Rate | D30: 40% → 45% |

---

## 3. Repository Structure

```
product-growth-analytics/
│
├── dashboard/
│   └── Product Growth Dashboard.pbix        # Power BI dashboard (4 views)
│
├── data/
│   ├── bronze/                               # Raw event layer (source tables)
│   ├── silver/                               # Cleaned & enriched tables
│   └── gold/                                 # Analytical marts
│
├── docs/
│   ├── Business_Context.md                   # ← Start here: business logic & revenue model
│   ├── data_dictionary.md                    # Schema definitions for all tables
│   ├── erd_design.md                         # Entity-relationship diagram
│   ├── KPI_Dictionary.md                     # Authoritative metric definitions & SQL logic
│   └── metric_dictionary.md                  # Supplementary metric reference
│
├── notebooks/
│   ├── 01_funnel_analysis.ipynb              # Module 1: Stage-to-stage conversion rates
│   ├── 02_channel_economics.ipynb            # Module 5: CAC restatement & channel ranking
│   ├── 03_retention_analysis.ipynb           # Module 4: Cohort retention curves
│   └── 04_behavior_driver_analysis.ipynb     # Module 3: Behavioral predictors of activation
│
├── presentation/
│   ├── executive_summary.md                  # Narrative arc & key findings
│   └── Product_Growth_Analytics.pptx         # Stakeholder presentation deck
│
├── sql/
│   └── build_warehouse.sql                   # Full medallion layer build script
│
├── src/
│   ├── generate_data.py                      # Synthetic dataset generator (50k users)
│   └── run_pipeline.py                       # End-to-end pipeline orchestrator
│
└── README.md
```

---

## 4. Data Architecture

The project follows a **medallion (Bronze → Silver → Gold)** pattern.

### Bronze — Raw Event Layer

| Table | Description |
|---|---|
| `events_raw` | One row per user event: `user_id`, `event_name`, `event_timestamp`, `session_id`, `device_type`, `platform`, `channel_source`, `campaign_id`, `properties` (JSON) |
| `users_raw` | One row per registered user: registration metadata, acquisition channel, device, region, investor profile |
| `kyc_raw` | One row per KYC step attempt: step name, outcome, failure reason |
| `deposits_raw` | One row per deposit attempt: method, amount, outcome, failure code |
| `orders_raw` | One row per order event: asset, order type, status, execution price, fee |
| `acquisition_spend` | One row per channel-day: impressions, clicks, spend |

### Silver — Cleaned & Enriched Layer

| Table | Description |
|---|---|
| `users_enriched` | User-level table joining registration, first funnel events, and acquisition metadata |
| `funnel_events_clean` | Deduplicated event stream — one canonical event per user per stage |
| `kyc_final_status` | Final KYC outcome per user with attempt count and failure classification |
| `deposits_enriched` | First deposit metadata and final outcome per user |
| `orders_enriched` | Trade-level table with user context and order economics |

### Gold — Analytical Marts

| Table | Description | Primary Use |
|---|---|---|
| `mart_funnel` | User-grain funnel with binary stage flags, timestamps, and time-deltas | All funnel analysis |
| `mart_cohorts` | Weekly registration cohorts with activation, retention, and revenue metrics | Cohort & retention analysis |
| `mart_segments` | User-level segment assignments with behavioral flags and economics summary | Driver & segment analysis |
| `mart_channel_economics` | Channel-level funnel counts, spend, and cost-per-outcome metrics | Channel restatement |
| `mart_revenue` | User-level revenue attribution: trading fees, spread, margin interest, float | Revenue & LTV modeling |

> All dashboard panels are powered by Gold mart queries, not raw event queries.

---

## 5. KPI Framework

Metrics are organized into three tiers. **No metric is tracked unless it maps to a financial or growth outcome at a higher tier.**

### Tier 1 — Business Financial KPIs *(CFO, Head of Growth)*
- Revenue Per Funded User (RPFU)
- Customer Acquisition Cost (CAC)
- Cost Per Funded Account (CPFA)
- **Cost Per First Trade (CPFT)** — the governing channel efficiency metric
- CAC Payback Period
- Gross Contribution Per Activated User

### Tier 2 — Operational KPIs *(Head of Product, Growth Manager)*
- Activation Rate (Registration → First Trade)
- Funded Account Ratio
- Trading Participation Rate
- Time-to-First-Trade (median)
- D7 / D30 Retention Rate
- Repeat Trade Rate

### Tier 3 — Behavioral Product KPIs *(Product Analyst, daily monitoring)*
- KYC Start / Completion / Abandonment Rate (by step)
- Deposit Initiation / Completion Rate
- Asset Exploration Rate
- Watchlist Creation Rate
- Order Attempt Rate
- First Trade Completion Rate

> Full definitions, formulas, SQL logic, and worked examples for every KPI are in [`docs/KPI_Dictionary.md`](docs/KPI_Dictionary.md).

---

## 6. Analytical Modules

### Module 1 — Funnel Diagnostic Analysis
`notebooks/01_funnel_analysis.ipynb`

Computes stage-to-stage conversion rates for the overall population and by channel, device type, and investor profile. Identifies the highest-dropout stages by both absolute volume and acquisition spend consumed. Produces a "lost acquisition value" figure per bottleneck stage.

### Module 2 — Segment Economics Analysis
`notebooks/02_channel_economics.ipynb`

Builds the full economics table per channel and behavioral segment: registration count, CAC, CPFA, CPFT, 30-day revenue, gross contribution, and CAC payback. The key output is the **channel efficiency matrix** that inverts the naive CAC ranking.

| Channel | Reg. Share | CAC (raw) | CPFT (true) |
|---|---|---|---|
| Paid Social | 35% | $52 | **$371** |
| Paid Search | 25% | $74 | ~$285 |
| Organic / SEO | 20% | $8 eff. | ~$22 |
| **Referral** | 12% | $31 | **$66** |
| Email / CRM | 8% | $14 | ~$127 |

### Module 3 — Behavioral Driver Analysis
`notebooks/04_behavior_driver_analysis.ipynb`

Logistic regression on `first_trade_completed` using behavioral features: assets viewed, watchlist created, order ticket opened, time since funding, device type, deposit amount tier. Key findings:

| Behavior | First Trade Completion Rate | Lift |
|---|---|---|
| Viewed 3+ asset pages | 67% | 2.2× vs. 0–1 pages (31%) |
| Created a watchlist | 73% | 2.4× vs. no watchlist |
| Opened order ticket (any) | 44% return & complete within 7 days | Leading intent signal |

### Module 4 — Cohort Retention Analysis
`notebooks/03_retention_analysis.ipynb`

Builds weekly registration cohorts. Tracks D7, D14, D30, D60 retention. Identifies the **D3 drop-off pattern**: users who do not return within 3 days of their first trade show significantly lower D7 retention. D30-retained users generate **3.2× the revenue** of single-trade users.

### Module 5 — Channel Economics Restatement
*(incorporated in `notebooks/02_channel_economics.ipynb`)*

Restates raw CAC as CPFA and CPFT. The marginal dollar of paid social generates 1 first trade per **$1,310**. The marginal dollar of referral generates 1 first trade per **$198** — 6.6× more efficient.

---

## 7. Dashboard Blueprint

The Power BI dashboard (`dashboard/Product Growth Dashboard.pbix`) contains four views:

| View | Audience | Primary Question |
|---|---|---|
| **Growth Funnel Command Center** | Head of Growth | Where is the funnel leaking the most money today? |
| **Segment Economics Dashboard** | Product & Growth | Which segments are worth more investment? |
| **Behavioral Activation Analysis** | Product Manager | What product surfaces are driving or blocking activation? |
| **Retention & Revenue Dashboard** | Product & Finance | What is the revenue value of improving early retention? |

---

## 8. Key Findings & Recommendations

Three Tier 1 interventions are immediately executable (0–30 days) with a combined **90-day revenue impact of ~$504,500**.

### Rec 1 — Post-Deposit Asset Exploration Module *(Priority Score: 4.5)*
**Problem:** 41% of funded users view zero asset pages before their first order attempt. These users complete their first trade at 31% vs. 67% for users who view 3+ assets.

**Intervention:** Personalized asset discovery module triggered at deposit confirmation — surfaces 3–5 assets based on investor profile, requires a single interaction before dismissal.

**Impact:** +735 incremental first traders annually. 90-day revenue: **~$46,000**.

---

### Rec 2 — Order Review Fee Display Consolidation *(Priority Score: 4.0)*
**Problem:** 28% of users who reach order review abandon without submitting. Abandonment reaches 34% for users with deposits under $200, for whom the fee line-item represents a high psychological percentage.

**Intervention:** Replace itemized fee display on first-trade order review with a single consolidated total-cost figure. Requires compliance sign-off before launch.

**Impact:** +520 recovered order abandonments annually. 90-day revenue: **~$32,500**.

---

### Rec 3 — Referral Budget Reallocation *(Priority Score: 4.5)*
**Problem:** Paid social (35% of registrations, $52 CAC) has CPFT of $371 — the worst of any channel. Referral (12% of registrations, $31 CAC) has CPFT of $66 — the best.

**Intervention:** Reallocate 15% of paid social budget ($480,000) to referral program investment (higher incentive per referral, UI improvements, post-trade referral prompts).

**Impact:** Net +540 incremental first traders/year. Blended CPFT improves from $214 → $196 (−8.4%). 90-day revenue: **~$425,000**.

---

### Rec 4 — Mobile KYC Guided Capture *(Priority Score: 3.0 — 30–90 day)*
**Problem:** Mobile KYC completion is 39% vs. 58% on desktop. 8% of mobile users fail document upload on first attempt; of those who do not retry within 24 hours, only 4% ever complete KYC.

**Intervention:** Guided capture overlay with real-time image quality feedback (blur, lighting, edge detection) + 2-hour re-engagement trigger for non-retryers.

**Impact:** Mobile KYC completion 39% → 48%. 90-day revenue: **~$18,400**.

---

## 9. Experimentation Framework

Each recommendation has a formally specified A/B experiment before full rollout.

| Experiment | Randomization Unit | Primary Metric | MDE | Est. Runtime |
|---|---|---|---|---|
| Mobile KYC Guided Capture | `user_id` at KYC entry (mobile only) | 7-day mobile KYC completion rate | +4pp absolute (39%→43%) | 3–4 weeks |
| Post-Deposit Asset Module | `user_id` at deposit confirmation | 14-day first trade completion rate | +4pp absolute (52%→56%) | 2–3 weeks |
| Order Review Fee Display | `user_id` at first order ticket open | Order review → submission rate | +5% relative | 1–2 weeks |

> All experiments require **95% confidence** and guardrail metric checks (no increase in KYC rejection rate, no decrease in deposit completion rate, compliance sign-off for fee display).

---

## 10. Getting Started

### Prerequisites
- Python 3.9+
- dbt (for Silver/Gold layer builds) or a compatible SQL runner
- Power BI Desktop (for dashboard)

### 1. Generate Synthetic Data

```bash
python src/generate_data.py
```

Generates 50,000 synthetic users over a 12-month period with realistic channel distributions, device behavior differentials, KYC/deposit friction, and behavioral predictor logic. Output lands in `data/bronze/`.

### 2. Build the Data Warehouse

```bash
python src/run_pipeline.py
# or run the SQL directly:
psql -f sql/build_warehouse.sql
```

Executes the full Bronze → Silver → Gold medallion pipeline. All mart tables are created in a single pass.

### 3. Run the Analytical Notebooks

Execute notebooks in order:

```
01_funnel_analysis.ipynb          # ~15 min
02_channel_economics.ipynb        # ~10 min
03_retention_analysis.ipynb       # ~10 min
04_behavior_driver_analysis.ipynb # ~20 min (includes model fitting)
```

### 4. Open the Dashboard

Open `dashboard/Product Growth Dashboard.pbix` in Power BI Desktop and point the data source to your Gold mart tables.

---

## 11. Documentation Index

| Document | Purpose | Read When |
|---|---|---|
| [`docs/Business_Context.md`](docs/Business_Context.md) | Business model, revenue streams, lifecycle stages, channel characterizations, product risks | **Before touching any data** |
| [`docs/KPI_Dictionary.md`](docs/KPI_Dictionary.md) | Authoritative definitions, formulas, SQL logic, and worked examples for all KPIs | Before writing any metric query |
| [`docs/data_dictionary.md`](docs/data_dictionary.md) | Schema definitions for all Bronze, Silver, and Gold tables | Before writing any SQL |
| [`docs/erd_design.md`](docs/erd_design.md) | Entity-relationship diagram for the full data model | When joining tables |
| [`docs/metric_dictionary.md`](docs/metric_dictionary.md) | Supplementary metric reference and edge case handling | For metric edge cases |
| [`presentation/executive_summary.md`](presentation/executive_summary.md) | Portfolio narrative arc and key findings | When preparing stakeholder presentations |

---

## Revenue Impact Summary

| Intervention | Effort | Confidence | 90-Day Revenue Impact |
|---|---|---|---|
| Post-deposit asset exploration module | Low–Medium | Very High | ~$46,000 |
| Order review fee display consolidation | Low | Medium | ~$32,500 |
| Referral budget reallocation | Low–Medium | High | ~$425,000 |
| Mobile KYC guided capture | Medium | High | ~$18,400 |
| **Combined Tier 1 (0–30 days)** | | | **~$504,500** |

---
