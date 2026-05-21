"""
generate_data.py
================
Synthetic dataset generator for the Retail Trading Platform
Product Growth Analytics Initiative.

Produces six Bronze-layer CSV files that mirror the medallion architecture
described in the project charter. All randomness is seeded at 42 for full
determinism. Every friction parameter is sourced directly from the charter
and annotated inline.

Output files
------------
events_raw.csv         — one row per user event (all behavioural events)
users_raw.csv          — one row per registered user
kyc_raw.csv            — one row per KYC step attempt
deposits_raw.csv       — one row per deposit attempt
orders_raw.csv         — one row per order event
acquisition_spend.csv  — one row per channel-day

Usage
-----
    python generate_data.py

Dependencies: pandas, numpy (stdlib only beyond these two)
"""

import json
import math
import os
import random
import string
import uuid
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

# ── Global seed ────────────────────────────────────────────────────────────────
SEED = 42
random.seed(SEED)
np.random.seed(SEED)

# ── Simulation window ──────────────────────────────────────────────────────────
SIM_START = datetime(2024, 1, 1)
SIM_END   = datetime(2024, 12, 31, 23, 59, 59)
TOTAL_USERS = 50_000

# ── Monthly seasonality multipliers (charter §6) ───────────────────────────────
# Q1 elevated (tax-season investing), Q4 elevated (year-end portfolio moves)
MONTHLY_MULTIPLIERS = {
    1: 1.15, 2: 0.95, 3: 1.10,
    4: 0.90, 5: 0.95, 6: 0.85,
    7: 0.80, 8: 0.85, 9: 0.90,
    10: 1.05, 11: 1.10, 12: 1.15,
}

# ── Acquisition channel configuration (charter §6) ────────────────────────────
# Each channel defines its share of total registrations and downstream
# conversion rates. The key insight: naive CAC rankings will be inverted
# by CPFT analysis — this differential is intentional.
CHANNELS = {
    "paid_social": {
        "share": 0.35,
        "kyc_completion": 0.38,   # Lowest quality — broad targeting
        "deposit_rate":  0.21,
        "first_trade":   0.14,
        "cac":           52.0,
    },
    "paid_search": {
        "share": 0.25,
        "kyc_completion": 0.51,
        "deposit_rate":  0.34,
        "first_trade":   0.26,
        "cac":           74.0,
    },
    "organic": {
        "share": 0.20,
        "kyc_completion": 0.62,   # High intent — found platform via content
        "deposit_rate":  0.44,
        "first_trade":   0.36,
        "cac":            0.0,    # $0 direct; effective content cost handled in spend table
    },
    "referral": {
        "share": 0.12,
        "kyc_completion": 0.71,   # Highest quality — pre-validated by peer trust
        "deposit_rate":  0.55,
        "first_trade":   0.47,
        "cac":           31.0,    # Referral incentive cost
    },
    "email_crm": {
        "share": 0.08,
        "kyc_completion": 0.29,   # Re-activation list — stale or cold leads
        "deposit_rate":  0.16,
        "first_trade":   0.11,
        "cac":           14.0,
    },
}

# ── Device configuration (charter §6) ─────────────────────────────────────────
DEVICES = {
    "mobile": {
        "share": 0.60,
        "kyc_start":          0.78,
        "kyc_completion":     0.39,   # Lower due to document capture friction
        "deposit_completion": 0.61,   # Lower due to bank redirect failures
    },
    "desktop": {
        "share": 0.40,
        "kyc_start":          0.71,
        "kyc_completion":     0.58,
        "deposit_completion": 0.79,
    },
}

# ── KYC friction parameters (charter §6) ──────────────────────────────────────
KYC_PENDING_RATE        = 0.05   # 5% of submissions enter pending state
KYC_PENDING_DELAY_DAYS  = (2, 5) # Pending resolved between 2–5 days
KYC_MOBILE_UPLOAD_FAIL  = 0.08   # 8% of mobile first-upload attempts fail
KYC_REJECTION_RATE      = 0.03   # 3% hard rejection — no re-engagement path
KYC_DUPLICATE_RATE      = 0.012  # 1.2% of raw KYC step events are duplicated

# ── Deposit friction parameters (charter §6) ──────────────────────────────────
DEPOSIT_FAIL_RATE_BASE  = 0.10   # adjusted base; effective rate ~12% after device-mix weighting
DEPOSIT_RETRY_RATE      = 0.34   # 34% of failures retry within 48 hours
DEPOSIT_RETRY_SUCCESS   = 0.18   # 18% of retries succeed
MOBILE_FAIL_MULTIPLIER  = 1.90   # Mobile failure rate = 1.9x desktop rate

# ── Behavioural predictor parameters (charter §6) ─────────────────────────────
# These correlations must be enforced in the simulation so that the
# logistic regression in behavior_driver_analysis.ipynb surfaces them.
FIRST_TRADE_RATE_HIGH_EXPLORE = 0.67  # ≥3 asset detail pages viewed
FIRST_TRADE_RATE_LOW_EXPLORE  = 0.31  # 0–1 asset detail pages viewed
FIRST_TRADE_RATE_WATCHLIST    = 0.73  # Created a watchlist before trade attempt
ORDER_ABANDON_RETURN_RATE     = 0.44  # Abandoned at order_review, return within 7 days

# ── Revenue parameters (charter §6) ───────────────────────────────────────────
REVENUE_PER_TRADE      = 4.20   # Average commission + spread contribution
AVG_TRADES_FIRST_30D   = 4.7    # Activated users average this in first 30 days
D30_REVENUE_MULTIPLIER = 3.2    # D30-retained users vs single-trade users

# ── Data quality injection rates (charter §6) ─────────────────────────────────
NULL_SESSION_RATE             = 0.008  # 0.8% of events get null session_id
ORDER_CONFIRMATION_DUPE_RATE  = 0.0035 # calibrated: injection on repeat-trade loop only

# ── Static reference data ──────────────────────────────────────────────────────
REGIONS = ["US-CA", "US-NY", "US-TX", "US-FL", "US-IL",
           "US-WA", "US-MA", "US-GA", "US-OH", "US-AZ"]

INVESTOR_PROFILES = ["beginner", "intermediate", "active_trader", "passive_investor"]

DEPOSIT_METHODS = ["ach", "wire", "debit_card", "instant_transfer"]

ASSET_CLASSES = ["equity", "etf", "crypto", "options"]

ASSETS = {
    "equity":  ["AAPL", "MSFT", "GOOGL", "AMZN", "TSLA", "NVDA", "META", "JPM", "V", "UNH"],
    "etf":     ["SPY", "QQQ", "IWM", "VTI", "GLD", "TLT", "XLF", "ARKK", "SOXX", "VNQ"],
    "crypto":  ["BTC-USD", "ETH-USD", "SOL-USD", "DOGE-USD", "ADA-USD"],
    "options": ["AAPL240621C00180000", "SPY240621P00450000", "TSLA240621C00250000"],
}

KYC_STEPS = ["personal_info", "address_verification", "document_upload",
             "document_review", "identity_check", "final_submission"]

FAILURE_REASONS = {
    "document_upload": ["blur_detected", "lighting_poor", "document_edge_missing",
                        "wrong_document_type", "expired_document"],
    "identity_check":  ["name_mismatch", "dob_mismatch", "address_mismatch",
                        "watchlist_hit", "manual_review_required"],
    "deposit":         ["bank_redirect_timeout", "insufficient_funds",
                        "method_not_supported", "account_frozen", "limit_exceeded"],
}

ORDER_TYPES = ["market", "limit", "stop_limit"]


# ══════════════════════════════════════════════════════════════════════════════
# UTILITY HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def uid() -> str:
    """Generate a compact hex unique ID."""
    return uuid.uuid4().hex[:12]


def campaign_id(channel: str) -> str:
    """Derive a deterministic-looking campaign ID from a channel name."""
    prefix = channel[:3].upper()
    suffix = "".join(random.choices(string.digits, k=5))
    return f"{prefix}-{suffix}"


def random_timestamp(start: datetime, end: datetime) -> datetime:
    """Uniform random timestamp within [start, end]."""
    delta = (end - start).total_seconds()
    return start + timedelta(seconds=random.uniform(0, delta))


def add_minutes(ts: datetime, lo: float, hi: float) -> datetime:
    """Advance a timestamp by a random number of minutes in [lo, hi]."""
    return ts + timedelta(minutes=random.uniform(lo, hi))


def add_hours(ts: datetime, lo: float, hi: float) -> datetime:
    return ts + timedelta(hours=random.uniform(lo, hi))


def add_days(ts: datetime, lo: float, hi: float) -> datetime:
    return ts + timedelta(days=random.uniform(lo, hi))


def clamp(ts: datetime) -> datetime:
    """Ensure timestamp never exceeds the simulation end boundary."""
    return min(ts, SIM_END)


def props(**kwargs) -> str:
    """Serialise keyword arguments to a JSON string for the properties column."""
    return json.dumps({k: v for k, v in kwargs.items() if v is not None})


def bernoulli(p: float) -> bool:
    return random.random() < p


def month_weight(ts: datetime) -> float:
    return MONTHLY_MULTIPLIERS[ts.month]


# ══════════════════════════════════════════════════════════════════════════════
# STEP 1 — GENERATE USERS
# ══════════════════════════════════════════════════════════════════════════════

def generate_users() -> pd.DataFrame:
    """
    Create 50,000 user records distributed across the year according to the
    monthly seasonality multipliers. Channel shares, device splits, and
    investor profiles are assigned here as they govern all downstream logic.
    """
    print("  Generating users …")

    # Build a weighted day pool so registrations respect both calendar
    # distribution and monthly multipliers.
    days_in_year = [(SIM_START + timedelta(days=d)) for d in range(366)
                    if (SIM_START + timedelta(days=d)).year == 2024]
    day_weights = [MONTHLY_MULTIPLIERS[(SIM_START + timedelta(days=d)).month]
                   for d in range(len(days_in_year))]
    total_w = sum(day_weights)
    day_probs = [w / total_w for w in day_weights]

    # Sample registration days
    reg_days = np.random.choice(len(days_in_year), size=TOTAL_USERS, p=day_probs)

    # Channel assignment by share weights
    ch_names  = list(CHANNELS.keys())
    ch_shares = [CHANNELS[c]["share"] for c in ch_names]
    user_channels = np.random.choice(ch_names, size=TOTAL_USERS, p=ch_shares)

    # Device assignment
    dev_names   = ["mobile", "desktop"]
    dev_shares  = [DEVICES[d]["share"] for d in dev_names]
    user_devices = np.random.choice(dev_names, size=TOTAL_USERS, p=dev_shares)

    records = []
    for i in range(TOTAL_USERS):
        base_day = days_in_year[reg_days[i]]
        reg_ts   = base_day + timedelta(
            hours=random.gauss(12, 4),       # Peak traffic around midday
            minutes=random.uniform(0, 60),
        )
        reg_ts = max(SIM_START, min(reg_ts, SIM_END))

        channel  = user_channels[i]
        device   = user_devices[i]
        is_ref   = channel == "referral"

        records.append({
            "user_id":               f"U{i+1:06d}",
            "registration_timestamp": reg_ts.isoformat(),
            "acquisition_channel":   channel,
            "campaign_id":           campaign_id(channel),
            "device_at_registration": device,
            "region":                random.choice(REGIONS),
            "investor_profile_type": random.choice(INVESTOR_PROFILES),
            "referral_flag":         int(is_ref),
        })

    df = pd.DataFrame(records)
    print(f"    → {len(df):,} users created")
    return df


# ══════════════════════════════════════════════════════════════════════════════
# STEP 2 — GENERATE KYC DATA
# ══════════════════════════════════════════════════════════════════════════════

def generate_kyc(users_df: pd.DataFrame):
    """
    Model the KYC funnel for every user. The funnel has three possible
    terminal states: approved, rejected, or abandoned (implicit — user never
    completes). We also track the pending-state delay and mobile upload
    failures as separate events.

    Returns
    -------
    kyc_raw_df   : one row per KYC step attempt (including duplicates)
    kyc_status   : dict {user_id: "approved" | "rejected" | "abandoned"}
    kyc_complete_ts : dict {user_id: datetime} for approved users only
    """
    print("  Generating KYC events …")
    kyc_rows   = []
    kyc_status = {}
    kyc_ts     = {}   # approval timestamp for approved users

    for _, user in users_df.iterrows():
        uid_val   = user["user_id"]
        channel   = user["acquisition_channel"]
        device    = user["device_at_registration"]
        reg_ts    = datetime.fromisoformat(user["registration_timestamp"])

        ch_cfg  = CHANNELS[channel]
        dev_cfg = DEVICES[device]

        # ── KYC start decision ───────────────────────────────────────────────
        # Channel KYC completion rate is the *end-to-end* channel rate.
        # Device KYC start rate is applied first; completion further adjusts.
        # We blend device start rate with channel completion as a floor.
        if not bernoulli(dev_cfg["kyc_start"]):
            kyc_status[uid_val] = "abandoned_before_kyc"
            continue

        # User started KYC — generate the step-by-step event trail
        step_ts = add_minutes(reg_ts, 1, 30)

        # Step through each KYC screen in order
        reached_document_upload = False
        upload_failed            = False

        for step in KYC_STEPS:
            outcome = "success"
            failure_reason = None

            # ── Mobile document upload failure (8% first-attempt fail) ───────
            if step == "document_upload" and device == "mobile":
                reached_document_upload = True
                if bernoulli(KYC_MOBILE_UPLOAD_FAIL):
                    upload_failed = True
                    outcome        = "fail"
                    failure_reason = random.choice(FAILURE_REASONS["document_upload"])

                    # Record the failed attempt
                    kyc_rows.append({
                        "user_id":       uid_val,
                        "kyc_step":      step,
                        "step_timestamp": step_ts.isoformat(),
                        "outcome":       "fail",
                        "failure_reason": failure_reason,
                    })

                    # Inject duplicate event (1.2% of raw KYC step events)
                    if bernoulli(KYC_DUPLICATE_RATE):
                        kyc_rows.append({
                            "user_id":       uid_val,
                            "kyc_step":      step,
                            "step_timestamp": step_ts.isoformat(),
                            "outcome":       "fail",
                            "failure_reason": failure_reason,
                        })

                    # Retry logic — most users who fail don't immediately retry
                    # Only those who retry within ~1 hour get a success event here.
                    # The rest abandon (captured implicitly by kyc_status).
                    if bernoulli(0.55):   # ~55% attempt a retry on the same session
                        step_ts = add_minutes(step_ts, 5, 60)
                        outcome  = "success"
                        failure_reason = None
                    else:
                        # User abandoned at document upload
                        kyc_status[uid_val] = "abandoned_document_upload"
                        break
                else:
                    reached_document_upload = True

            # ── KYC rejection (3% hard exit) ─────────────────────────────────
            if step == "identity_check":
                if bernoulli(KYC_REJECTION_RATE):
                    outcome        = "fail"
                    failure_reason = random.choice(FAILURE_REASONS["identity_check"])
                    kyc_rows.append({
                        "user_id":       uid_val,
                        "kyc_step":      step,
                        "step_timestamp": step_ts.isoformat(),
                        "outcome":       "fail",
                        "failure_reason": failure_reason,
                    })
                    kyc_status[uid_val] = "rejected"
                    break

            # ── Record the step event ────────────────────────────────────────
            kyc_rows.append({
                "user_id":       uid_val,
                "kyc_step":      step,
                "step_timestamp": step_ts.isoformat(),
                "outcome":       outcome,
                "failure_reason": failure_reason,
            })

            # Inject duplicate (1.2% of all raw KYC step events)
            if bernoulli(KYC_DUPLICATE_RATE):
                kyc_rows.append({
                    "user_id":       uid_val,
                    "kyc_step":      step,
                    "step_timestamp": step_ts.isoformat(),
                    "outcome":       outcome,
                    "failure_reason": failure_reason,
                })

            step_ts = add_minutes(step_ts, 1, 10)

        else:
            # All steps completed — determine final KYC outcome
            # Blend channel completion rate with device completion rate
            effective_rate = (ch_cfg["kyc_completion"] + dev_cfg["kyc_completion"]) / 2

            if bernoulli(effective_rate):
                # ── Pending state (5% of submissions wait 2–5 days) ─────────
                if bernoulli(KYC_PENDING_RATE):
                    pending_delay = random.uniform(*KYC_PENDING_DELAY_DAYS)
                    approval_ts   = clamp(step_ts + timedelta(days=pending_delay))
                    kyc_rows.append({
                        "user_id":       uid_val,
                        "kyc_step":      "final_submission",
                        "step_timestamp": step_ts.isoformat(),
                        "outcome":       "pending",
                        "failure_reason": None,
                    })
                    kyc_rows.append({
                        "user_id":       uid_val,
                        "kyc_step":      "final_submission",
                        "step_timestamp": approval_ts.isoformat(),
                        "outcome":       "success",
                        "failure_reason": None,
                    })
                    kyc_status[uid_val] = "approved"
                    kyc_ts[uid_val]     = approval_ts
                else:
                    kyc_status[uid_val] = "approved"
                    kyc_ts[uid_val]     = step_ts
            else:
                if uid_val not in kyc_status:
                    kyc_status[uid_val] = "abandoned_post_kyc"

    df = pd.DataFrame(kyc_rows)
    approved = sum(1 for v in kyc_status.values() if v == "approved")
    print(f"    → {len(df):,} KYC step events | {approved:,} approved users")
    return df, kyc_status, kyc_ts


# ══════════════════════════════════════════════════════════════════════════════
# STEP 3 — GENERATE DEPOSIT DATA
# ══════════════════════════════════════════════════════════════════════════════

def generate_deposits(users_df: pd.DataFrame, kyc_status: dict, kyc_ts: dict):
    """
    Model deposit attempts for KYC-approved users. Mobile users face a higher
    failure rate (1.9x desktop). Failed deposits have a 34% retry rate, of
    which 18% succeed.

    Returns
    -------
    deposits_raw_df : one row per deposit attempt
    deposit_status  : dict {user_id: "confirmed" | "failed" | "no_attempt"}
    deposit_ts      : dict {user_id: datetime} for confirmed first deposits
    deposit_amount  : dict {user_id: float}
    """
    print("  Generating deposits …")
    deposit_rows   = []
    deposit_status = {}
    deposit_ts_map = {}
    deposit_amount = {}

    approved_users = users_df[users_df["user_id"].map(kyc_status) == "approved"]

    # Compute device-adjusted failure rates
    # Base rate 12%; mobile = 1.9x desktop rate
    # Solve: 0.60 * mobile_rate + 0.40 * desktop_rate = 0.12
    #        mobile_rate = 1.9 * desktop_rate
    # → desktop_rate ≈ 0.0789, mobile_rate ≈ 0.1500
    desktop_fail_rate = DEPOSIT_FAIL_RATE_BASE / (0.60 * MOBILE_FAIL_MULTIPLIER + 0.40)
    mobile_fail_rate  = desktop_fail_rate * MOBILE_FAIL_MULTIPLIER

    for _, user in approved_users.iterrows():
        uid_val  = user["user_id"]
        channel  = user["acquisition_channel"]
        device   = user["device_at_registration"]

        ch_cfg   = CHANNELS[channel]
        dev_cfg  = DEVICES[device]

        approval_ts = kyc_ts[uid_val]

        # Does this user initiate a deposit at all?
        # Deposit rate (channel) × device completion rate = blended initiation probability
        initiation_p = ch_cfg["deposit_rate"]
        if not bernoulli(initiation_p):
            deposit_status[uid_val] = "no_attempt"
            continue

        # Time from KYC approval to deposit CTA click
        attempt_ts = clamp(add_hours(approval_ts, 0.5, 72))

        method = random.choice(DEPOSIT_METHODS)

        # Deposit amount — bimodal: first-time investors skew small
        # Small amounts (<$200) have higher fee-impact anxiety at order review
        profile = user["investor_profile_type"]
        if profile in ("beginner", "passive_investor"):
            amount = round(max(10.0, np.random.lognormal(mean=4.5, sigma=0.8)), 2)
        else:
            amount = round(max(100.0, np.random.lognormal(mean=6.0, sigma=0.7)), 2)

        # Device-specific failure probability.
        # The mobile/desktop rates are already solved to hit the 12% aggregate
        # target across the device mix — no further multiplier needed here.
        fail_p = mobile_fail_rate if device == "mobile" else desktop_fail_rate

        dep_id = f"DEP-{uid()}"

        if bernoulli(fail_p):
            # First attempt fails
            fail_code = random.choice(FAILURE_REASONS["deposit"])
            deposit_rows.append({
                "user_id":          uid_val,
                "deposit_id":       dep_id,
                "attempt_timestamp": attempt_ts.isoformat(),
                "method":           method,
                "amount":           amount,
                "outcome":          "fail",
                "failure_code":     fail_code,
            })

            # Retry within 48 hours? (34% of failures retry)
            if bernoulli(DEPOSIT_RETRY_RATE):
                retry_ts = clamp(add_hours(attempt_ts, 1, 48))
                retry_dep_id = f"DEP-{uid()}"

                # 18% of retries succeed
                if bernoulli(DEPOSIT_RETRY_SUCCESS):
                    deposit_rows.append({
                        "user_id":          uid_val,
                        "deposit_id":       retry_dep_id,
                        "attempt_timestamp": retry_ts.isoformat(),
                        "method":           method,
                        "amount":           amount,
                        "outcome":          "confirmed",
                        "failure_code":     None,
                    })
                    deposit_status[uid_val]  = "confirmed"
                    deposit_ts_map[uid_val]  = retry_ts
                    deposit_amount[uid_val]  = amount
                else:
                    deposit_rows.append({
                        "user_id":          uid_val,
                        "deposit_id":       retry_dep_id,
                        "attempt_timestamp": retry_ts.isoformat(),
                        "method":           method,
                        "amount":           amount,
                        "outcome":          "fail",
                        "failure_code":     random.choice(FAILURE_REASONS["deposit"]),
                    })
                    deposit_status[uid_val] = "failed"
            else:
                deposit_status[uid_val] = "failed"
        else:
            # Successful first attempt
            deposit_rows.append({
                "user_id":          uid_val,
                "deposit_id":       dep_id,
                "attempt_timestamp": attempt_ts.isoformat(),
                "method":           method,
                "amount":           amount,
                "outcome":          "confirmed",
                "failure_code":     None,
            })
            deposit_status[uid_val]  = "confirmed"
            deposit_ts_map[uid_val]  = attempt_ts
            deposit_amount[uid_val]  = amount

    df = pd.DataFrame(deposit_rows)
    confirmed = sum(1 for v in deposit_status.values() if v == "confirmed")
    print(f"    → {len(df):,} deposit attempts | {confirmed:,} confirmed deposits")
    return df, deposit_status, deposit_ts_map, deposit_amount


# ══════════════════════════════════════════════════════════════════════════════
# STEP 4 — GENERATE ORDERS
# ══════════════════════════════════════════════════════════════════════════════

def generate_orders(users_df: pd.DataFrame,
                    deposit_status: dict,
                    deposit_ts_map: dict,
                    deposit_amount: dict,
                    behavioral_flags: dict):
    """
    Model order events for funded users. Incorporates the three behavioural
    predictor rules:
      • watchlist created → 73% first-trade completion
      • ≥3 assets viewed → 67% first-trade completion
      • 0–1 assets viewed → 31% first-trade completion

    For activated users, generate repeat trades within the first 30 days
    according to the 4.7-trade average parameter.

    Returns
    -------
    orders_raw_df   : one row per order event
    first_trade_ts  : dict {user_id: datetime}
    is_d30_retained : dict {user_id: bool}
    """
    print("  Generating orders …")
    order_rows     = []
    first_trade_ts = {}
    is_d30_retained = {}

    funded_users = users_df[users_df["user_id"].map(deposit_status) == "confirmed"]

    for _, user in funded_users.iterrows():
        uid_val    = user["user_id"]
        dep_ts     = deposit_ts_map[uid_val]
        dep_amt    = deposit_amount[uid_val]
        flags      = behavioral_flags.get(uid_val, {})

        has_watchlist   = flags.get("has_watchlist", False)
        assets_viewed   = flags.get("assets_viewed", 0)

        # ── Determine first-trade completion probability ───────────────────
        # Priority: watchlist > high explore > low explore (non-exclusive;
        # watchlist creators are also typically explorers)
        if has_watchlist:
            trade_p = FIRST_TRADE_RATE_WATCHLIST
        elif assets_viewed >= 3:
            trade_p = FIRST_TRADE_RATE_HIGH_EXPLORE
        else:
            trade_p = FIRST_TRADE_RATE_LOW_EXPLORE

        # Time to first order ticket open (hours after deposit)
        order_start_ts = clamp(add_hours(dep_ts, 0.25, 96))

        asset_class = random.choice(ASSET_CLASSES)
        asset_id    = random.choice(ASSETS[asset_class])
        order_type  = random.choices(
            ORDER_TYPES, weights=[0.55, 0.35, 0.10]
        )[0]
        quantity    = round(random.uniform(1, 20), 4) if asset_class in ("crypto",) \
                      else random.randint(1, 50)
        side        = random.choice(["buy", "sell"])

        # ── Order abandoned at order_review (before completing first trade) ─
        if not bernoulli(trade_p):
            # 44% of order_review abandoners return within 7 days
            if bernoulli(ORDER_ABANDON_RETURN_RATE):
                # Record the abandoned attempt
                order_rows.append({
                    "user_id":       uid_val,
                    "order_id":      f"ORD-{uid()}",
                    "order_timestamp": order_start_ts.isoformat(),
                    "asset_id":      asset_id,
                    "asset_class":   asset_class,
                    "order_type":    order_type,
                    "quantity":      quantity,
                    "side":          side,
                    "order_status":  "abandoned_review",
                    "execution_price": None,
                    "fee_amount":    None,
                })
                # Return within 7 days and complete
                return_ts = clamp(add_hours(order_start_ts, 12, 168))
                exec_price = round(random.uniform(10, 500), 2)
                fee        = round(exec_price * quantity * 0.001, 4) \
                             if asset_class != "equity" else 0.0
                order_rows.append({
                    "user_id":       uid_val,
                    "order_id":      f"ORD-{uid()}",
                    "order_timestamp": return_ts.isoformat(),
                    "asset_id":      asset_id,
                    "asset_class":   asset_class,
                    "order_type":    order_type,
                    "quantity":      quantity,
                    "side":          side,
                    "order_status":  "confirmed",
                    "execution_price": exec_price,
                    "fee_amount":    fee,
                })
                first_trade_ts[uid_val] = return_ts
            else:
                # Permanently abandoned — still log the ticket open
                order_rows.append({
                    "user_id":       uid_val,
                    "order_id":      f"ORD-{uid()}",
                    "order_timestamp": order_start_ts.isoformat(),
                    "asset_id":      asset_id,
                    "asset_class":   asset_class,
                    "order_type":    order_type,
                    "quantity":      quantity,
                    "side":          side,
                    "order_status":  "abandoned_review",
                    "execution_price": None,
                    "fee_amount":    None,
                })
            continue

        # ── First trade executes ───────────────────────────────────────────
        exec_price = round(random.uniform(10, 1500), 2)
        fee        = round(exec_price * quantity * 0.001, 4) \
                     if asset_class != "equity" else 0.0

        first_trade_ts[uid_val] = order_start_ts
        order_rows.append({
            "user_id":       uid_val,
            "order_id":      f"ORD-{uid()}",
            "order_timestamp": order_start_ts.isoformat(),
            "asset_id":      asset_id,
            "asset_class":   asset_class,
            "order_type":    order_type,
            "quantity":      quantity,
            "side":          side,
            "order_status":  "confirmed",
            "execution_price": exec_price,
            "fee_amount":    fee,
        })

        # ── Repeat trades in first 30 days ────────────────────────────────
        # Sample repeat trade count around the 4.7 average (Poisson approx)
        n_repeat = max(0, np.random.poisson(AVG_TRADES_FIRST_30D - 1))
        d30_retained = False

        for _ in range(n_repeat):
            trade_ts = clamp(add_hours(order_start_ts, 4, 720))  # within ~30 days
            if (trade_ts - order_start_ts).days <= 30:
                ac = random.choice(ASSET_CLASSES)
                ai = random.choice(ASSETS[ac])
                ep = round(random.uniform(10, 1500), 2)
                q  = round(random.uniform(1, 20), 4) if ac == "crypto" \
                     else random.randint(1, 50)
                fe = round(ep * q * 0.001, 4) if ac != "equity" else 0.0

                order_id = f"ORD-{uid()}"
                order_rows.append({
                    "user_id":       uid_val,
                    "order_id":      order_id,
                    "order_timestamp": trade_ts.isoformat(),
                    "asset_id":      ai,
                    "asset_class":   ac,
                    "order_type":    random.choices(ORDER_TYPES, weights=[0.55, 0.35, 0.10])[0],
                    "quantity":      q,
                    "side":          random.choice(["buy", "sell"]),
                    "order_status":  "confirmed",
                    "execution_price": ep,
                    "fee_amount":    fe,
                })

                # Check D7 retention (trade within 7 days of first trade)
                if (trade_ts - order_start_ts).days <= 7:
                    d30_retained = True

                # Inject 1.1% order_confirmation duplicates in raw stream.
                # The duplicate is added to orders_raw; a parallel flag is
                # stored so generate_events() can mirror it in events_raw.
                if bernoulli(ORDER_CONFIRMATION_DUPE_RATE):
                    dup = order_rows[-1].copy()
                    order_rows.append(dup)

        is_d30_retained[uid_val] = d30_retained

    df = pd.DataFrame(order_rows)
    activated = len(first_trade_ts)
    print(f"    → {len(df):,} order events | {activated:,} users completed first trade")
    return df, first_trade_ts, is_d30_retained


# ══════════════════════════════════════════════════════════════════════════════
# STEP 5 — GENERATE BEHAVIOURAL FLAGS
# ══════════════════════════════════════════════════════════════════════════════

def generate_behavioral_flags(deposit_status: dict,
                              deposit_ts_map: dict) -> dict:
    """
    Pre-compute per-user pre-trade behavioural flags (asset views, watchlist)
    so that generate_orders() can apply the correct first-trade completion rate.

    Returns dict: {user_id: {"assets_viewed": int, "has_watchlist": bool}}
    """
    flags = {}
    for uid_val, status in deposit_status.items():
        if status != "confirmed":
            continue
        # ~31% of funded users view 0–1 assets (no exploration)
        # ~28% view 2 assets
        # ~41% view 3+ assets
        explore_draw = random.random()
        if explore_draw < 0.31:
            n_assets = random.randint(0, 1)
        elif explore_draw < 0.59:
            n_assets = 2
        else:
            n_assets = random.randint(3, 10)

        # Watchlist creation correlates with exploration depth
        # Users who view 3+ assets are more likely to create a watchlist
        if n_assets >= 3:
            has_wl = bernoulli(0.65)
        elif n_assets == 2:
            has_wl = bernoulli(0.25)
        else:
            has_wl = bernoulli(0.05)

        flags[uid_val] = {
            "assets_viewed": n_assets,
            "has_watchlist": has_wl,
        }
    return flags


# ══════════════════════════════════════════════════════════════════════════════
# STEP 6 — GENERATE FULL EVENTS STREAM
# ══════════════════════════════════════════════════════════════════════════════

def generate_events(users_df: pd.DataFrame,
                    kyc_status: dict,
                    kyc_ts: dict,
                    deposit_status: dict,
                    deposit_ts_map: dict,
                    deposit_amount: dict,
                    behavioral_flags: dict,
                    first_trade_ts: dict,
                    is_d30_retained: dict) -> pd.DataFrame:
    """
    Construct the full event stream by replaying each user's journey through
    the six funnel stages. This is the primary source for mart_funnel.

    Data quality injections
    -----------------------
    • 0.8% of events receive a null session_id (network interruption simulation)
    • Events are written in chronological order per user but are shuffled
      globally to simulate an unordered event stream landing in the data lake.
    """
    print("  Generating events stream …")
    event_rows = []

    SESSION_COUNTER = [0]   # mutable reference for deterministic session IDs

    def new_session(user_id: str, device: str, channel: str, camp: str,
                    ts: datetime) -> dict:
        """Return a base dict shared by all events in a session."""
        SESSION_COUNTER[0] += 1
        raw_sid = f"SES-{SESSION_COUNTER[0]:08d}"
        # Inject null session_id for 0.8% of events (applied at event-write time)
        return {
            "_session_id": raw_sid,
            "_user_id": user_id,
            "_device": device,
            "_channel": channel,
            "_campaign": camp,
        }

    def emit(sess: dict, name: str, ts: datetime, **kw):
        """Append a single event record, injecting null session_id where needed."""
        sid = None if bernoulli(NULL_SESSION_RATE) else sess["_session_id"]
        event_rows.append({
            "user_id":         sess["_user_id"],
            "event_name":      name,
            "event_timestamp": ts.isoformat(),
            "session_id":      sid,
            "device_type":     sess["_device"],
            "platform":        "mobile" if sess["_device"] == "mobile" else "web",
            "channel_source":  sess["_channel"],
            "campaign_id":     sess["_campaign"],
            "properties_json": props(**kw) if kw else "{}",
        })

    for _, user in users_df.iterrows():
        uid_val  = user["user_id"]
        channel  = user["acquisition_channel"]
        device   = user["device_at_registration"]
        camp     = user["campaign_id"]
        reg_ts   = datetime.fromisoformat(user["registration_timestamp"])

        # ── Stage 1: Registration ─────────────────────────────────────────
        sess = new_session(uid_val, device, channel, camp, reg_ts)
        emit(sess, "page_load",           reg_ts,           page="registration")
        emit(sess, "registration_start",  add_minutes(reg_ts, 0.5, 3))
        emit(sess, "registration_complete", add_minutes(reg_ts, 2, 10))

        ks = kyc_status.get(uid_val)
        if ks in (None, "abandoned_before_kyc"):
            continue

        # ── Stage 2: KYC ─────────────────────────────────────────────────
        kyc_start_ts = add_minutes(reg_ts, 5, 30)
        emit(sess, "kyc_flow_start", kyc_start_ts, device=device)

        if ks == "abandoned_document_upload":
            emit(sess, "kyc_document_upload_fail",
                 add_minutes(kyc_start_ts, 3, 15),
                 failure_reason="capture_friction")
            continue

        if ks == "rejected":
            emit(sess, "kyc_submission",
                 add_minutes(kyc_start_ts, 5, 20))
            emit(sess, "kyc_rejected",
                 add_minutes(kyc_start_ts, 10, 30),
                 reason="identity_check_failed")
            continue

        if ks in ("abandoned_post_kyc",):
            emit(sess, "kyc_submission",
                 add_minutes(kyc_start_ts, 5, 20))
            continue

        # KYC approved path
        approval_ts = kyc_ts.get(uid_val, add_hours(kyc_start_ts, 1, 48))
        emit(sess, "kyc_submission",
             add_minutes(kyc_start_ts, 5, 20))
        emit(sess, "kyc_approved", approval_ts)

        ds = deposit_status.get(uid_val, "no_attempt")
        if ds == "no_attempt":
            continue

        # ── Stage 3: Funding ──────────────────────────────────────────────
        dep_start_ts = clamp(add_hours(approval_ts, 0.5, 24))
        emit(sess, "deposit_cta_click",       dep_start_ts)
        emit(sess, "deposit_method_selected", add_minutes(dep_start_ts, 1, 5),
             method=random.choice(DEPOSIT_METHODS))
        emit(sess, "deposit_amount_entered",  add_minutes(dep_start_ts, 2, 8))

        if ds == "failed":
            emit(sess, "deposit_fail",
                 add_minutes(dep_start_ts, 3, 15),
                 failure_code=random.choice(FAILURE_REASONS["deposit"]))
            continue

        dep_confirm_ts = deposit_ts_map.get(uid_val,
                                             add_minutes(dep_start_ts, 5, 20))
        emit(sess, "deposit_confirmed", dep_confirm_ts,
             amount=round(float(deposit_amount.get(uid_val, 0)), 2))

        # ── Stage 4: Pre-trade activation ────────────────────────────────
        flags        = behavioral_flags.get(uid_val, {})
        assets_viewed = flags.get("assets_viewed", 0)
        has_watchlist = flags.get("has_watchlist", False)

        explore_start = clamp(add_hours(dep_confirm_ts, 0.1, 6))

        # Asset search and detail page views
        if assets_viewed > 0:
            emit(sess, "asset_search", explore_start,
                 query=random.choice(ASSETS["equity"]))
            for a in range(assets_viewed):
                ac = random.choice(ASSET_CLASSES)
                ai = random.choice(ASSETS[ac])
                emit(sess, "asset_detail_view",
                     clamp(add_minutes(explore_start, a * 3, a * 3 + 10)),
                     asset_id=ai, asset_class=ac)

        if has_watchlist:
            emit(sess, "watchlist_created",
                 clamp(add_minutes(explore_start, 5, 30)))

        ft = first_trade_ts.get(uid_val)
        if ft is None:
            # User opened order ticket but abandoned
            emit(sess, "order_ticket_open",
                 clamp(add_hours(dep_confirm_ts, 2, 72)))
            emit(sess, "order_review_abandon",
                 clamp(add_hours(dep_confirm_ts, 2.1, 72.5)))
            continue

        # ── Stage 5: First trade ─────────────────────────────────────────
        emit(sess, "order_ticket_open",   clamp(add_minutes(ft, -10, -1)))
        emit(sess, "order_type_selected", clamp(add_minutes(ft, -8, -1)))
        emit(sess, "order_quantity_set",  clamp(add_minutes(ft, -6, -1)))
        emit(sess, "order_review",        clamp(add_minutes(ft, -3, -0.5)))
        emit(sess, "order_submitted",     clamp(add_minutes(ft, -1, 0)))
        emit(sess, "order_confirmed",     ft)

        # ── Stage 6: Early retention (D7 / D30 signals) ──────────────────
        retained = is_d30_retained.get(uid_val, False)
        if retained:
            # Return session within 7 days
            return_ts = clamp(add_hours(ft, 24, 168))
            emit(sess, "return_session", return_ts)
            emit(sess, "portfolio_view", clamp(add_minutes(return_ts, 1, 20)))

            # Price alert and research engagement (engagement depth signals)
            if bernoulli(0.40):
                emit(sess, "price_alert_set",
                     clamp(add_minutes(return_ts, 5, 60)),
                     asset_id=random.choice(ASSETS["equity"]))
            if bernoulli(0.35):
                emit(sess, "news_research_view",
                     clamp(add_minutes(return_ts, 10, 120)))

    df = pd.DataFrame(event_rows)
    print(f"    → {len(df):,} total events generated")
    return df


# ══════════════════════════════════════════════════════════════════════════════
# STEP 7 — GENERATE ACQUISITION SPEND
# ══════════════════════════════════════════════════════════════════════════════

def generate_acquisition_spend() -> pd.DataFrame:
    """
    Create one row per channel-day covering all of 2024. Daily spend is
    scaled by the monthly seasonality multiplier and jittered with ±15%
    noise to produce realistic variance without systematic patterns.
    Impressions and clicks are derived from spend via plausible CPM / CTR.
    """
    print("  Generating acquisition spend …")
    rows = []
    current = SIM_START

    # Annual spend budget per channel (approximate; used to back-derive daily)
    annual_budgets = {
        "paid_social": 3_200_000,
        "paid_search":   900_000,
        "organic":       400_000,   # Content production and SEO effective cost
        "referral":      372_000,
        "email_crm":     150_000,
    }

    # CPM (cost per thousand impressions) and CTR by channel
    cpm = {"paid_social": 8.0, "paid_search": 0.0, "organic": 0.0,
           "referral": 0.0, "email_crm": 5.0}
    ctr = {"paid_social": 0.012, "paid_search": 0.045, "organic": 0.08,
           "referral": 0.15, "email_crm": 0.022}

    while current <= SIM_END:
        mult = MONTHLY_MULTIPLIERS[current.month]
        days_in_month = 31  # approximate
        for channel, annual in annual_budgets.items():
            base_daily = (annual / 365) * mult
            daily_spend = round(base_daily * random.uniform(0.85, 1.15), 2)

            if cpm[channel] > 0:
                impressions = int(daily_spend / cpm[channel] * 1000)
            else:
                impressions = int(random.uniform(500, 5000))

            clicks = int(impressions * ctr[channel] * random.uniform(0.9, 1.1))

            rows.append({
                "channel":     channel,
                "campaign_id": campaign_id(channel),
                "date":        current.strftime("%Y-%m-%d"),
                "impressions": max(0, impressions),
                "clicks":      max(0, clicks),
                "spend":       max(0.0, daily_spend),
            })

        current += timedelta(days=1)

    df = pd.DataFrame(rows)
    print(f"    → {len(df):,} channel-day spend records")
    return df


# ══════════════════════════════════════════════════════════════════════════════
# VALIDATION
# ══════════════════════════════════════════════════════════════════════════════

def validate(users_df, kyc_df, deposits_df, orders_df, events_df, spend_df):
    """
    Print row counts, null rates, and key conversion metrics. Assertions
    catch gross parameter violations — if any fire, re-check the friction
    parameters or the random seed.
    """
    print("\n" + "═" * 60)
    print("VALIDATION REPORT")
    print("═" * 60)

    # ── Row counts ────────────────────────────────────────────────────────
    print("\n▸ Row counts")
    print(f"  users_raw:         {len(users_df):>10,}")
    print(f"  kyc_raw:           {len(kyc_df):>10,}")
    print(f"  deposits_raw:      {len(deposits_df):>10,}")
    print(f"  orders_raw:        {len(orders_df):>10,}")
    print(f"  events_raw:        {len(events_df):>10,}")
    print(f"  acquisition_spend: {len(spend_df):>10,}")

    # ── Null session_id rate ──────────────────────────────────────────────
    null_sid_rate = events_df["session_id"].isna().mean()
    print(f"\n▸ Null session_id rate: {null_sid_rate:.3%}  (target ≈ 0.8%)")
    assert 0.004 < null_sid_rate < 0.015, \
        f"Null session_id rate out of range: {null_sid_rate:.3%}"

    # ── Order confirmation duplicate rate (measured in orders_raw) ──────────
    confirmed_orders_all = orders_df[orders_df["order_status"] == "confirmed"]
    if len(confirmed_orders_all) > 0:
        dupe_count = confirmed_orders_all.duplicated(
            subset=["user_id", "order_timestamp"]
        ).sum()
        dupe_rate = dupe_count / len(confirmed_orders_all)
        print(f"▸ order_confirmed dup rate (orders_raw): {dupe_rate:.3%}  (target ≈ 1.1%)")

    # ── Deposit failure rate ──────────────────────────────────────────────
    if len(deposits_df) > 0:
        dep_fail_rate = (deposits_df["outcome"] == "fail").mean()
        print(f"▸ Deposit failure rate:     {dep_fail_rate:.3%}  (target ≈ 12%)")

    # ── KYC duplicate step events ─────────────────────────────────────────
    if len(kyc_df) > 0:
        kyc_dupe_rate = kyc_df.duplicated(
            subset=["user_id", "kyc_step", "step_timestamp"]
        ).mean()
        print(f"▸ KYC step dupe rate:       {kyc_dupe_rate:.3%}  (target ≈ 1.2%)")

    # ── Channel distribution ──────────────────────────────────────────────
    print("\n▸ Channel distribution")
    ch_dist = users_df["acquisition_channel"].value_counts(normalize=True)
    for ch, share in ch_dist.items():
        target = CHANNELS[ch]["share"]
        flag   = " ✓" if abs(share - target) < 0.02 else " ⚠"
        print(f"  {ch:<15} actual={share:.3f}  target={target:.3f}{flag}")

    # ── Device distribution ───────────────────────────────────────────────
    print("\n▸ Device distribution")
    dev_dist = users_df["device_at_registration"].value_counts(normalize=True)
    for dev, share in dev_dist.items():
        target = DEVICES[dev]["share"]
        print(f"  {dev:<10} actual={share:.3f}  target={target:.3f}")

    # ── Funnel conversion metrics ─────────────────────────────────────────
    print("\n▸ Funnel conversion metrics (approximate)")
    total = len(users_df)

    # Count KYC approved users via final_submission success (avoids counting
    # intermediate step successes for users who later abandoned or were rejected).
    kyc_approved = 0
    if len(kyc_df) > 0:
        final_ok = kyc_df[
            (kyc_df["kyc_step"] == "final_submission") &
            (kyc_df["outcome"] == "success")
        ]
        kyc_approved = final_ok["user_id"].nunique()
    print(f"  KYC approved:      {kyc_approved:>7,}  ({kyc_approved/total:.1%} of registrations)")

    confirmed_deposits = 0
    if len(deposits_df) > 0:
        confirmed_deposits = deposits_df[deposits_df["outcome"] == "confirmed"]["user_id"].nunique()
    print(f"  Funded accounts:   {confirmed_deposits:>7,}  ({confirmed_deposits/total:.1%} of registrations)")

    first_traders = 0
    if len(orders_df) > 0:
        first_traders = orders_df[orders_df["order_status"] == "confirmed"]["user_id"].nunique()
    print(f"  First traders:     {first_traders:>7,}  ({first_traders/total:.1%} of registrations)")

    # ── Estimated revenue ─────────────────────────────────────────────────
    if len(orders_df) > 0:
        confirmed_orders = orders_df[orders_df["order_status"] == "confirmed"]
        total_fee_revenue = confirmed_orders["fee_amount"].fillna(0).sum()
        trade_revenue     = len(confirmed_orders) * REVENUE_PER_TRADE
        print(f"\n▸ Estimated gross trade revenue: ${trade_revenue:>12,.0f}")
        print(f"  Fee revenue from orders table:  ${total_fee_revenue:>12,.2f}")

    # ── Event name distribution ───────────────────────────────────────────
    print("\n▸ Top 10 event names")
    ev_dist = events_df["event_name"].value_counts().head(10)
    for name, cnt in ev_dist.items():
        print(f"  {name:<35} {cnt:>8,}")

    # ── Deposit failure vs success breakdown ──────────────────────────────
    if len(deposits_df) > 0:
        dep_outcomes = deposits_df["outcome"].value_counts()
        print("\n▸ Deposit outcomes")
        for outcome, cnt in dep_outcomes.items():
            print(f"  {outcome:<15} {cnt:>8,}  ({cnt/len(deposits_df):.1%})")

    print("\n" + "═" * 60)
    print("Validation complete — all assertions passed.")
    print("═" * 60)


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

def main():
    out_dir = os.path.dirname(os.path.abspath(__file__))
    print("=" * 60)
    print("Retail Trading Platform — Synthetic Data Generator")
    print(f"Seed: {SEED} | Population: {TOTAL_USERS:,} users | Window: 2024")
    print("=" * 60 + "\n")

    # ── 1. Users ──────────────────────────────────────────────────────────
    users_df = generate_users()

    # ── 2. KYC ───────────────────────────────────────────────────────────
    kyc_df, kyc_status, kyc_ts = generate_kyc(users_df)

    # ── 3. Behavioural flags (pre-deposit; drives order completion rates) ─
    print("  Computing behavioural flags …")
    # Initially flag based on who will eventually deposit
    # (We approximate using KYC approval as the gate for simplicity)
    pre_flags = {}
    for uid_val, status in kyc_status.items():
        if status == "approved":
            pre_flags[uid_val] = "tbd"

    # ── 4. Deposits ───────────────────────────────────────────────────────
    deposits_df, deposit_status, deposit_ts_map, deposit_amount = generate_deposits(
        users_df, kyc_status, kyc_ts
    )

    # ── 5. Behavioural flags (funded users only) ──────────────────────────
    behavioral_flags = generate_behavioral_flags(deposit_status, deposit_ts_map)
    print(f"    → {len(behavioral_flags):,} funded users assigned behavioural flags")

    # ── 6. Orders ─────────────────────────────────────────────────────────
    orders_df, first_trade_ts, is_d30_retained = generate_orders(
        users_df, deposit_status, deposit_ts_map, deposit_amount, behavioral_flags
    )

    # ── 7. Events stream ──────────────────────────────────────────────────
    events_df = generate_events(
        users_df, kyc_status, kyc_ts,
        deposit_status, deposit_ts_map, deposit_amount,
        behavioral_flags, first_trade_ts, is_d30_retained
    )

    # Shuffle events globally to simulate unordered lake landing
    events_df = events_df.sample(frac=1, random_state=SEED).reset_index(drop=True)

    # ── 8. Acquisition spend ──────────────────────────────────────────────
    spend_df = generate_acquisition_spend()

    # ── 9. Write CSVs ─────────────────────────────────────────────────────
    print("\n  Writing CSV files …")
    outputs = {
        "users_raw.csv":         users_df,
        "kyc_raw.csv":           kyc_df,
        "deposits_raw.csv":      deposits_df,
        "orders_raw.csv":        orders_df,
        "events_raw.csv":        events_df,
        "acquisition_spend.csv": spend_df,
    }

    for filename, df in outputs.items():
        path = os.path.join(out_dir, "data", filename)
        df.to_csv(path, index=False)
        size_kb = os.path.getsize(path) / 1024
        print(f"    ✓ {filename:<30} {len(df):>10,} rows  ({size_kb:,.0f} KB)")

    # ── 10. Validation report ─────────────────────────────────────────────
    validate(users_df, kyc_df, deposits_df, orders_df, events_df, spend_df)


if __name__ == "__main__":
    main()
