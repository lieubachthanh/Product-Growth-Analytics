"""
run_pipeline.py
===============
Retail Trading Platform — Product Growth Analytics Pipeline
Architecture: Bronze → Silver → Gold (Medallion)
Engine: DuckDB

Responsibilities:
    1. Initialize project folder structure
    2. Validate raw input files exist and are non-empty
    3. Initialize DuckDB in-process database
    4. Execute build_warehouse.sql (full Bronze → Silver → Gold build)
    5. Run post-build validations (PK uniqueness, null checks, impossible sequences)
    6. Log all pipeline events with timestamps
    7. Report final summary with row counts and KPI spot-check
"""

import os
import sys
import logging
import time
import traceback
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd


# =============================================================================
# CONFIGURATION
# =============================================================================

# Resolve paths relative to this script's location
BASE_DIR = Path(__file__).resolve().parent.parent   # project root
DATA_DIR = BASE_DIR / "data"
SQL_DIR  = BASE_DIR / "sql"
LOG_DIR  = BASE_DIR / "logs"

# Required folder structure
REQUIRED_DIRS = [
    DATA_DIR / "raw",
    DATA_DIR / "silver",
    DATA_DIR / "gold",
    SQL_DIR,
    LOG_DIR,
    BASE_DIR / "src",
    BASE_DIR / "docs",
]

# Raw input files required before pipeline can run
REQUIRED_RAW_FILES = {
    "users_raw.csv":            DATA_DIR / "raw" / "users_raw.csv",
    "kyc_raw.csv":              DATA_DIR / "raw" / "kyc_raw.csv",
    "deposits_raw.csv":         DATA_DIR / "raw" / "deposits_raw.csv",
    "orders_raw.csv":           DATA_DIR / "raw" / "orders_raw.csv",
    "events_raw.csv":           DATA_DIR / "raw" / "events_raw.csv",
    "acquisition_spend_raw.csv": DATA_DIR / "raw" / "acquisition_spend_raw.csv",
}

# Expected Gold output files (validated post-build)
EXPECTED_GOLD_FILES = {
    "mart_funnel.csv":            DATA_DIR / "gold" / "mart_funnel.csv",
    "mart_channel_economics.csv": DATA_DIR / "gold" / "mart_channel_economics.csv",
    "mart_retention.csv":         DATA_DIR / "gold" / "mart_retention.csv",
    "mart_behavior_segments.csv": DATA_DIR / "gold" / "mart_behavior_segments.csv",
    "mart_revenue.csv":           DATA_DIR / "gold" / "mart_revenue.csv",
}

SQL_FILE = SQL_DIR / "build_warehouse.sql"

# DuckDB: in-memory for pipeline (no persistent .db file needed)
DUCKDB_THREADS = 4


# =============================================================================
# LOGGING SETUP
# =============================================================================

def setup_logging() -> logging.Logger:
    """
    Configure logging to both file (with timestamp) and stdout.
    Log file rotated per pipeline run to preserve history.
    """
    log_dir = LOG_DIR
    log_dir.mkdir(parents=True, exist_ok=True)

    run_ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = log_dir / f"pipeline_run_{run_ts}.log"

    logger = logging.getLogger("warehouse_pipeline")
    logger.setLevel(logging.DEBUG)

    # File handler — full DEBUG level for troubleshooting
    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    ))

    # Console handler — INFO level for operator visibility
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%H:%M:%S"
    ))

    logger.addHandler(fh)
    logger.addHandler(ch)
    logger.info(f"Pipeline log: {log_file}")
    return logger


# =============================================================================
# STEP 1: FOLDER INITIALISATION
# =============================================================================

def initialise_folders(logger: logging.Logger) -> None:
    """
    Create all required project directories if they do not exist.
    Idempotent: safe to re-run on an existing project.
    """
    logger.info("── STEP 1: Initialising folder structure ──")
    for directory in REQUIRED_DIRS:
        directory.mkdir(parents=True, exist_ok=True)
        logger.debug(f"  [OK] {directory}")
    logger.info("  Folder structure verified.")


# =============================================================================
# STEP 2: RAW FILE VALIDATION
# =============================================================================

def validate_raw_files(logger: logging.Logger) -> None:
    """
    Validate that all expected raw input CSV files:
      - Exist on disk
      - Are non-empty (> 0 bytes)
      - Have at least 2 lines (header + 1 data row)

    Raises FileNotFoundError or ValueError on failure.
    """
    logger.info("── STEP 2: Validating raw input files ──")
    errors = []

    for name, path in REQUIRED_RAW_FILES.items():
        if not path.exists():
            errors.append(f"  [MISSING] {name} — expected at: {path}")
            continue

        size = path.stat().st_size
        if size == 0:
            errors.append(f"  [EMPTY] {name} — file is 0 bytes")
            continue

        with open(path, "r", encoding="utf-8") as f:
            lines = sum(1 for _ in f)

        if lines < 2:
            errors.append(f"  [INSUFFICIENT] {name} — only {lines} line(s), need header + data")
        else:
            logger.info(f"  [OK] {name} — {size:,} bytes, {lines:,} lines")

    if errors:
        for e in errors:
            logger.error(e)
        raise FileNotFoundError(
            f"{len(errors)} raw file validation error(s). See log for details."
        )

    logger.info("  All raw files validated successfully.")


# =============================================================================
# STEP 3: DUCKDB INITIALISATION
# =============================================================================

def initialise_duckdb(logger: logging.Logger) -> duckdb.DuckDBPyConnection:
    """
    Create an in-process DuckDB connection.
    Using in-memory mode: the pipeline rebuilds all tables from CSV on each run.
    This is intentional — it ensures full reproducibility and eliminates
    stale-state bugs from persistent .db files.
    """
    logger.info("── STEP 3: Initialising DuckDB ──")
    con = duckdb.connect(database=":memory:", read_only=False)
    con.execute(f"PRAGMA threads={DUCKDB_THREADS}")

    # Set working directory to project root so relative paths in SQL work correctly
    os.chdir(BASE_DIR)
    logger.info(f"  Working directory set to: {BASE_DIR}")
    logger.info(f"  DuckDB version: {duckdb.__version__}")
    logger.info(f"  Threads: {DUCKDB_THREADS}")
    return con


# =============================================================================
# STEP 4: SQL PIPELINE EXECUTION
# =============================================================================

def execute_sql_pipeline(
    con: duckdb.DuckDBPyConnection,
    logger: logging.Logger
) -> None:
    """
    Read and execute build_warehouse.sql.

    The SQL file is executed as a single batch to leverage DuckDB's
    query planner across CTEs. Progress is tracked by extracting
    table creation statements from the SQL text for logging.
    """
    logger.info("── STEP 4: Executing build_warehouse.sql ──")

    if not SQL_FILE.exists():
        raise FileNotFoundError(f"SQL file not found: {SQL_FILE}")

    sql_text = SQL_FILE.read_text(encoding="utf-8")
    logger.info(f"  SQL file loaded: {SQL_FILE} ({len(sql_text):,} chars)")

    start_ts = time.time()

    # Execute the full SQL in one go — DuckDB handles the transaction
    try:
        con.execute(sql_text)
    except Exception as e:
        logger.error(f"  SQL execution failed: {e}")
        raise

    elapsed = time.time() - start_ts
    logger.info(f"  SQL execution complete. Elapsed: {elapsed:.1f}s")


# =============================================================================
# STEP 5: POST-BUILD VALIDATION
# =============================================================================

def validate_outputs(
    con: duckdb.DuckDBPyConnection,
    logger: logging.Logger
) -> dict:
    """
    Run a comprehensive suite of post-build quality checks:

    1.  Gold file existence on disk
    2.  Gold file non-empty
    3.  mart_funnel PK uniqueness (no duplicate user_id)
    4.  mart_funnel null check on critical columns
    5.  mart_funnel impossible funnel sequences
        (e.g., first_trade_at before first_funded_at)
    6.  mart_channel_economics negative CAC or CPFT check
    7.  mart_revenue negative fee check
    8.  Silver users PK uniqueness
    9.  Null timestamps in Silver KYC
    10. Row count summary
    """
    logger.info("── STEP 5: Post-build validation ──")
    issues   = []
    warnings = []
    stats    = {}

    # ── 1. Gold file existence ────────────────────────────────────────────────
    logger.info("  [CHECK 1] Gold output file existence")
    for name, path in EXPECTED_GOLD_FILES.items():
        if not path.exists():
            issues.append(f"    [FAIL] {name} not found at {path}")
        elif path.stat().st_size == 0:
            issues.append(f"    [FAIL] {name} is empty (0 bytes)")
        else:
            sz = path.stat().st_size
            logger.info(f"    [OK]   {name} — {sz:,} bytes")

    # ── 2. Row counts ─────────────────────────────────────────────────────────
    logger.info("  [CHECK 2] Table row counts")
    tables = [
        # Bronze
        "bronze_users_raw", "bronze_kyc_raw", "bronze_deposits_raw",
        "bronze_orders_raw", "bronze_events_raw", "bronze_acquisition_raw",
        # Silver
        "silver_users_clean", "silver_kyc_clean", "silver_deposits_clean",
        "silver_orders_clean", "silver_events_clean", "silver_sessions_clean",
        "silver_acquisition_clean",
        # Gold
        "mart_funnel", "mart_channel_economics", "mart_retention",
        "mart_behavior_segments", "mart_revenue",
    ]
    for tbl in tables:
        try:
            n = con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            stats[tbl] = n
            logger.info(f"    {tbl:<35} {n:>10,} rows")
            if n == 0:
                issues.append(f"    [FAIL] {tbl} has 0 rows — expected data")
        except Exception as e:
            issues.append(f"    [ERROR] Could not query {tbl}: {e}")

    # ── 3. mart_funnel PK uniqueness ──────────────────────────────────────────
    logger.info("  [CHECK 3] mart_funnel PK uniqueness (user_id)")
    dupes = con.execute("""
        SELECT COUNT(*) AS ct FROM (
            SELECT user_id, COUNT(*) AS n FROM mart_funnel
            GROUP BY user_id HAVING n > 1
        )
    """).fetchone()[0]
    if dupes > 0:
        issues.append(f"    [FAIL] mart_funnel has {dupes:,} duplicate user_id(s)")
    else:
        logger.info("    [OK]   mart_funnel user_id is unique")

    # ── 4. silver_users_clean PK uniqueness ──────────────────────────────────
    logger.info("  [CHECK 4] silver_users_clean PK uniqueness (user_id)")
    dupes_u = con.execute("""
        SELECT COUNT(*) FROM (
            SELECT user_id, COUNT(*) AS n FROM silver_users_clean
            GROUP BY user_id HAVING n > 1
        )
    """).fetchone()[0]
    if dupes_u > 0:
        issues.append(f"    [FAIL] silver_users_clean has {dupes_u:,} duplicate user_id(s)")
    else:
        logger.info("    [OK]   silver_users_clean user_id is unique")

    # ── 5. Null critical columns in mart_funnel ───────────────────────────────
    logger.info("  [CHECK 5] mart_funnel null critical columns")
    null_ts = con.execute("""
        SELECT COUNT(*) FROM mart_funnel WHERE registration_timestamp IS NULL
    """).fetchone()[0]
    if null_ts > 0:
        issues.append(f"    [FAIL] {null_ts:,} mart_funnel rows have NULL registration_timestamp")
    else:
        logger.info("    [OK]   No NULL registration_timestamp in mart_funnel")

    # ── 6. Impossible funnel sequences ──────────────────────────────────────
    logger.info("  [CHECK 6] Impossible funnel sequences")

    # first_trade before first_funded
    seq1 = con.execute("""
        SELECT COUNT(*) FROM mart_funnel
        WHERE first_trade_at IS NOT NULL
          AND first_funded_at IS NOT NULL
          AND first_trade_at < first_funded_at
    """).fetchone()[0]
    if seq1 > 0:
        warnings.append(f"    [WARN] {seq1:,} users with first_trade BEFORE first_funded — check data")
        logger.warning(f"    [WARN] {seq1:,} first_trade before first_funded")
    else:
        logger.info("    [OK]   No trade-before-deposit sequences")

    # KYC approved before KYC started
    seq2 = con.execute("""
        SELECT COUNT(*) FROM mart_funnel
        WHERE kyc_approved_at IS NOT NULL
          AND kyc_started_at IS NOT NULL
          AND kyc_approved_at < kyc_started_at
    """).fetchone()[0]
    if seq2 > 0:
        issues.append(f"    [FAIL] {seq2:,} users with kyc_approved BEFORE kyc_started")
    else:
        logger.info("    [OK]   No KYC approval-before-start sequences")

    # ── 7. Negative deposits ─────────────────────────────────────────────────
    logger.info("  [CHECK 7] Negative deposit amounts in silver")
    neg_dep = con.execute("""
        SELECT COUNT(*) FROM silver_deposits_clean WHERE amount < 0
    """).fetchone()[0]
    if neg_dep > 0:
        issues.append(f"    [FAIL] {neg_dep:,} negative deposit amounts in silver_deposits_clean")
    else:
        logger.info("    [OK]   No negative deposit amounts")

    # ── 8. Negative fees in orders ───────────────────────────────────────────
    logger.info("  [CHECK 8] Negative fees in silver_orders_clean")
    neg_fee = con.execute("""
        SELECT COUNT(*) FROM silver_orders_clean WHERE fee_amount < 0
    """).fetchone()[0]
    if neg_fee > 0:
        issues.append(f"    [FAIL] {neg_fee:,} negative fee amounts in silver_orders_clean")
    else:
        logger.info("    [OK]   No negative fee amounts")

    # ── 9. mart_channel_economics negative CAC/CPFT ──────────────────────────
    logger.info("  [CHECK 9] mart_channel_economics negative CAC/CPFT")
    neg_cac = con.execute("""
        SELECT COUNT(*) FROM mart_channel_economics WHERE cac < 0 OR cpft < 0
    """).fetchone()[0]
    if neg_cac > 0:
        issues.append(f"    [FAIL] {neg_cac:,} rows with negative CAC or CPFT in mart_channel_economics")
    else:
        logger.info("    [OK]   No negative CAC/CPFT values")

    # ── 10. KYC timestamp validity ──────────────────────────────────────────
    logger.info("  [CHECK 10] Null timestamps in silver_kyc_clean")
    null_kyc = con.execute("""
        SELECT COUNT(*) FROM silver_kyc_clean WHERE step_timestamp IS NULL
    """).fetchone()[0]
    if null_kyc > 0:
        warnings.append(f"    [WARN] {null_kyc:,} NULL step_timestamps in silver_kyc_clean (excluded from funnel)")
        logger.warning(f"    [WARN] {null_kyc:,} NULL step_timestamps in KYC")
    else:
        logger.info("    [OK]   No NULL step_timestamps in silver_kyc_clean")

    # ── Report validation summary ─────────────────────────────────────────────
    if issues:
        for issue in issues:
            logger.error(issue)
    if warnings:
        for warn in warnings:
            logger.warning(warn)

    if issues:
        raise ValueError(
            f"Post-build validation failed with {len(issues)} error(s). "
            f"Check log for details."
        )

    logger.info(f"  Validation complete. {len(warnings)} warning(s), 0 errors.")
    return stats


# =============================================================================
# STEP 6: KPI SPOT-CHECK REPORT
# =============================================================================

def print_kpi_summary(
    con: duckdb.DuckDBPyConnection,
    logger: logging.Logger
) -> None:
    """
    Print a concise executive KPI summary table to the log and stdout.
    These numbers should match the KPI dictionary definitions exactly.
    """
    logger.info("── STEP 6: KPI Summary ──")

    # ── Funnel conversion rates ───────────────────────────────────────────────
    funnel = con.execute("""
        SELECT
            COUNT(*)                                                            AS total_registered,
            SUM(CASE WHEN is_kyc_started   THEN 1 ELSE 0 END)                 AS kyc_started,
            SUM(CASE WHEN is_kyc_approved  THEN 1 ELSE 0 END)                 AS kyc_approved,
            SUM(CASE WHEN is_funded        THEN 1 ELSE 0 END)                 AS funded,
            SUM(CASE WHEN is_first_trade   THEN 1 ELSE 0 END)                 AS first_trade,
            SUM(CASE WHEN is_retained_d7   THEN 1 ELSE 0 END)                 AS retained_d7,
            SUM(CASE WHEN is_retained_d30  THEN 1 ELSE 0 END)                 AS retained_d30,
            ROUND(SUM(CASE WHEN is_kyc_approved THEN 1 ELSE 0 END)*100.0
                  / NULLIF(COUNT(*),0),1)                                      AS kyc_approval_rate,
            ROUND(SUM(CASE WHEN is_funded THEN 1 ELSE 0 END)*100.0
                  / NULLIF(SUM(CASE WHEN is_kyc_approved THEN 1 ELSE 0 END),0),1) AS funding_rate,
            ROUND(SUM(CASE WHEN is_first_trade THEN 1 ELSE 0 END)*100.0
                  / NULLIF(SUM(CASE WHEN is_funded THEN 1 ELSE 0 END),0),1)   AS activation_rate,
            ROUND(SUM(CASE WHEN is_retained_d7 THEN 1 ELSE 0 END)*100.0
                  / NULLIF(SUM(CASE WHEN is_first_trade THEN 1 ELSE 0 END),0),1) AS d7_retention_rate
        FROM mart_funnel
    """).fetchdf()

    # ── Platform revenue metrics ──────────────────────────────────────────────
    revenue = con.execute("""
        SELECT
            SUM(total_fees_paid)                                               AS total_revenue,
            COUNT(DISTINCT user_id)                                            AS total_users,
            COUNT(DISTINCT CASE WHEN is_paying_user THEN user_id END)         AS paying_users,
            ROUND(SUM(total_fees_paid)/NULLIF(COUNT(DISTINCT user_id),0),2)   AS arpu,
            ROUND(SUM(total_fees_paid)/NULLIF(
                COUNT(DISTINCT CASE WHEN is_paying_user THEN user_id END),0),2) AS arppu,
            ROUND(AVG(CASE WHEN total_trades > 0 THEN avg_fee_per_trade END),2) AS avg_fee_per_trade
        FROM mart_revenue
    """).fetchdf()

    # ── Channel economics summary ─────────────────────────────────────────────
    economics = con.execute("""
        SELECT
            channel,
            SUM(total_registrations)                                           AS registrations,
            ROUND(SUM(total_spend),0)                                          AS total_spend,
            ROUND(SUM(total_spend)/NULLIF(SUM(total_registrations),0),2)       AS blended_cac,
            ROUND(SUM(total_spend)/NULLIF(SUM(total_activated),0),2)           AS blended_cpft,
            ROUND(SUM(total_revenue)/NULLIF(SUM(total_spend),0),4)             AS roas
        FROM mart_channel_economics
        GROUP BY channel
        ORDER BY registrations DESC
    """).fetchdf()

    # ── Print to log ─────────────────────────────────────────────────────────
    logger.info("")
    logger.info("  ┌─────────────────────────────────────────────┐")
    logger.info("  │        PLATFORM KPI SUMMARY                 │")
    logger.info("  └─────────────────────────────────────────────┘")

    row = funnel.iloc[0]
    logger.info(f"  Registered Users   : {int(row['total_registered']):>10,}")
    logger.info(f"  KYC Started        : {int(row['kyc_started']):>10,}")
    logger.info(f"  KYC Approved       : {int(row['kyc_approved']):>10,}")
    logger.info(f"  Funded Users       : {int(row['funded']):>10,}")
    logger.info(f"  First Trade Users  : {int(row['first_trade']):>10,}")
    logger.info(f"  D7 Retained        : {int(row['retained_d7']):>10,}")
    logger.info(f"  D30 Retained       : {int(row['retained_d30']):>10,}")
    logger.info(f"  KYC Approval Rate  : {row['kyc_approval_rate']:>9.1f}%")
    logger.info(f"  Funding Rate       : {row['funding_rate']:>9.1f}%")
    logger.info(f"  Activation Rate    : {row['activation_rate']:>9.1f}%")
    logger.info(f"  D7 Retention Rate  : {row['d7_retention_rate']:>9.1f}%")

    r = revenue.iloc[0]
    logger.info(f"  Total Revenue      : ${float(r['total_revenue'] or 0):>10,.2f}")
    logger.info(f"  ARPU               : ${float(r['arpu'] or 0):>10,.2f}")
    logger.info(f"  ARPPU              : ${float(r['arppu'] or 0):>10,.2f}")
    logger.info(f"  Avg Fee / Trade    : ${float(r['avg_fee_per_trade'] or 0):>10,.2f}")

    logger.info("")
    logger.info("  Channel Economics:")
    logger.info(f"  {'Channel':<20} {'Regs':>8} {'Spend':>10} {'CAC':>8} {'CPFT':>8} {'ROAS':>8}")
    logger.info(f"  {'─'*20} {'─'*8} {'─'*10} {'─'*8} {'─'*8} {'─'*8}")
    for _, r in economics.iterrows():
        spend = float(r['total_spend'] or 0)
        cac   = float(r['blended_cac'] or 0)
        cpft  = float(r['blended_cpft'] or 0)
        roas  = float(r['roas'] or 0)
        logger.info(
            f"  {str(r['channel']):<20} {int(r['registrations']):>8,} "
            f"${spend:>9,.0f} ${cac:>7,.2f} ${cpft:>7,.2f} {roas:>8.4f}"
        )
    logger.info("")


# =============================================================================
# MAIN PIPELINE ORCHESTRATOR
# =============================================================================

def run_pipeline() -> None:
    """
    Main entry point. Runs all pipeline steps in sequence.
    Any failure raises an exception and logs a full traceback.
    """
    logger = setup_logging()
    start  = time.time()

    logger.info("=" * 60)
    logger.info("  RETAIL TRADING PLATFORM — GROWTH ANALYTICS PIPELINE")
    logger.info(f"  Run started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("=" * 60)

    con = None
    try:
        # Step 1: Folders
        initialise_folders(logger)

        # Step 2: Raw file validation
        validate_raw_files(logger)

        # Step 3: DuckDB init
        con = initialise_duckdb(logger)

        # Step 4: Execute SQL warehouse build
        execute_sql_pipeline(con, logger)

        # Step 5: Post-build validation
        stats = validate_outputs(con, logger)

        # Step 6: KPI summary
        print_kpi_summary(con, logger)

        elapsed = time.time() - start
        logger.info("=" * 60)
        logger.info(f"  PIPELINE COMPLETE ✓  |  Total time: {elapsed:.1f}s")
        logger.info("=" * 60)
        logger.info("")
        logger.info("  Gold outputs written to:")
        for name, path in EXPECTED_GOLD_FILES.items():
            logger.info(f"    {path}")

    except FileNotFoundError as e:
        logger.error(f"FILE ERROR: {e}")
        logger.debug(traceback.format_exc())
        sys.exit(1)

    except ValueError as e:
        logger.error(f"VALIDATION ERROR: {e}")
        logger.debug(traceback.format_exc())
        sys.exit(2)

    except duckdb.Error as e:
        logger.error(f"DUCKDB ERROR: {e}")
        logger.debug(traceback.format_exc())
        sys.exit(3)

    except Exception as e:
        logger.error(f"UNEXPECTED ERROR: {e}")
        logger.debug(traceback.format_exc())
        sys.exit(99)

    finally:
        if con is not None:
            con.close()
            logger.debug("DuckDB connection closed.")


# =============================================================================
# ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    run_pipeline()