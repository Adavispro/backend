"""
Standalone Run & Sync Script for FBP-02 SQL Ingestion.
Extracts batches, alarms, audit trails, and recipes from Megaview SQL Server into ADAVIS MongoDB.
Supports incremental watermark checkpointing, dry-runs, full syncs, and comprehensive bulk ingestion.
"""

from __future__ import annotations

import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

# Ensure local directories are in python path
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

# Load .env if present
env_file = BASE_DIR / ".env"
if env_file.exists():
    from dotenv import load_dotenv

    load_dotenv(env_file)

from core.db_reader import MegaviewDbReader
from core.mongo_loader import MongoSqlLoader, _to_utc, parse_recipe_header_metadata, parse_recipe_operations

# Configure logging
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        RotatingFileHandler(
            LOG_DIR / "sql_ingestion_run.log",
            maxBytes=10 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        ),
    ],
)
logger = logging.getLogger("fbp.sync_run")


def load_config() -> Dict[str, Any]:
    """Load configuration JSON with environment overrides."""
    config_file = BASE_DIR / "config" / "sql_ingestion_config.json"
    if config_file.exists():
        with open(config_file, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    else:
        cfg = {}

    # Env overrides
    cfg.setdefault("database", {})
    cfg.setdefault("sql_source", {})
    cfg.setdefault("equipment", {})
    cfg.setdefault("ingestion", {})

    cfg["database"]["mongo_uri"] = os.getenv(
        "MONGO_URI", cfg["database"].get("mongo_uri", "mongodb://localhost:27017/adavis_platform")
    )
    cfg["database"]["db_name"] = os.getenv(
        "MONGO_DB_NAME", cfg["database"].get("db_name", "adavis_platform")
    )

    cfg["sql_source"]["host"] = os.getenv("MSSQL_HOST", cfg["sql_source"].get("host", "localhost"))
    cfg["sql_source"]["port"] = int(
        os.getenv("MSSQL_PORT", str(cfg["sql_source"].get("port", 1433)))
    )
    cfg["sql_source"]["user"] = os.getenv("MSSQL_USER", cfg["sql_source"].get("user", "sa"))
    cfg["sql_source"]["password"] = os.getenv(
        "MSSQL_PASSWORD", cfg["sql_source"].get("password", "")
    )
    cfg["sql_source"]["prod_db"] = os.getenv(
        "MSSQL_PROD_DB", cfg["sql_source"].get("prod_db", "MegaviewProduction")
    )
    cfg["sql_source"]["audit_db"] = os.getenv(
        "MSSQL_AUDIT_DB", cfg["sql_source"].get("audit_db", "MegaviewAudit")
    )
    cfg["sql_source"]["work_db"] = os.getenv(
        "MSSQL_WORK_DB", cfg["sql_source"].get("work_db", "MegaviewWork")
    )

    return cfg


def run_sync(
    full_sync: bool = False,
    sync_all: bool = False,
    limit: int = 500,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Execute synchronization cycle."""
    config = load_config()

    logger.info("=" * 70)
    logger.info("Starting ADAVIS SQL Ingestion Run for FBP-02 (Megaview)")
    logger.info(f"Target SQL Server : {config['sql_source']['host']}:{config['sql_source']['port']}")
    logger.info(f"Target MongoDB    : {config['database']['db_name']}")
    logger.info(f"Sync Mode         : {'BULK ALL' if sync_all else ('FULL_SYNC' if full_sync else 'INCREMENTAL')}")
    logger.info(f"Dry Run           : {dry_run}")
    logger.info("=" * 70)

    # Initialize Reader
    reader = MegaviewDbReader(
        host=config["sql_source"]["host"],
        port=config["sql_source"]["port"],
        user=config["sql_source"]["user"],
        password=config["sql_source"]["password"],
        prod_db=config["sql_source"]["prod_db"],
        audit_db=config["sql_source"]["audit_db"],
        work_db=config["sql_source"]["work_db"],
    )

    # Test DB Connection
    db_status = reader.test_connection()
    logger.info(f"SQL Connection Test: {db_status}")
    if not any(db_status.values()):
        logger.error("Could not connect to any Megaview database. Is SQL Server running?")
        return {"status": "FAILED", "error": "Database unreachable"}

    # Initialize Loader
    loader = None
    if not dry_run:
        try:
            loader = MongoSqlLoader(
                mongo_uri=config["database"]["mongo_uri"],
                db_name=config["database"]["db_name"],
                equipment_code=config["equipment"]["code"],
                equipment_name=config["equipment"]["name"],
                stage_order=config["equipment"]["stage_order"],
                stage_name=config["equipment"]["stage_name"],
                stage_id=config["equipment"]["stage_id"],
            )
            state = loader.load_state()
        except Exception as e:
            logger.warning(
                f"MongoDB connection failed: {e}. (Running in preview mode)"
            )
            loader = None
            state = {
                "last_batch_history_id": 0,
                "last_audit_scada_id": 0,
                "total_batches_synced": 0,
            }
    else:
        state = {
            "last_batch_history_id": 0,
            "last_audit_scada_id": 0,
            "total_batches_synced": 0,
        }

    if full_sync or sync_all:
        state["last_batch_history_id"] = 0
        state["open_batch_history_ids"] = []
        state["last_audit_scada_id"] = 0
        state["last_alarm_time"] = None
        state["last_recipe_id"] = 0

    batch_limit = 10000 if sync_all else limit
    recipe_limit = 5000 if sync_all else 100
    alarm_limit = 2000 if sync_all else config["ingestion"].get("alarm_chunk_size", 500)

    # 1. Fetch & Sync Recipes first so recipeOperations can be attached to batches
    recipe_watermark = 0 if (full_sync or sync_all) else state.get("last_recipe_id", 0)
    logger.info(f"--> Extracting XML recipes (after XmlRecipeId: {recipe_watermark}, limit: {recipe_limit})...")
    recipes = reader.fetch_recipes(watermark_id=recipe_watermark, limit=recipe_limit)
    logger.info(f"    Extracted {len(recipes)} recipes from SQL Server.")
    if loader and not dry_run and recipes:
        synced_recipes = loader.sync_recipes(recipes)
        state["last_recipe_id"] = max(r["XmlRecipeId"] for r in recipes)
        logger.info(f"    Successfully synced {synced_recipes} recipes to MongoDB.")

    # Build recipeOperations & recipe metadata lookup from all recipes in SQL Server
    all_recipes = recipes if (full_sync or sync_all) else reader.fetch_recipes(watermark_id=0, limit=5000)
    recipe_ops_map: Dict[Any, Any] = {}
    recipe_meta_map: Dict[Any, Dict[str, str]] = {}
    for r in all_recipes:
        r_name = str(r.get("RecipeName") or "").strip()
        r_ver = str(r.get("RecipeVersion") or "").strip()
        ops = parse_recipe_operations(r.get("RecipeSteps"))
        if r_name and ops:
            recipe_ops_map[(r_name, r_ver)] = ops
            recipe_ops_map.setdefault((r_name, ""), ops)
        meta = parse_recipe_header_metadata(r.get("RecipeHeader"))
        if r_name and meta:
            recipe_meta_map[(r_name, r_ver)] = meta
            recipe_meta_map.setdefault((r_name, ""), meta)

    # 2. Fetch & Sync Batches (new batches + previously open/in-progress batches)
    batch_watermark = 0 if (full_sync or sync_all) else state.get("last_batch_history_id", 0)
    open_ids = [] if (full_sync or sync_all) else list(state.get("open_batch_history_ids") or [])

    logger.info(f"--> Extracting batches (after BatchHistoryId: {batch_watermark}, limit: {batch_limit})...")
    new_batches = reader.fetch_batches(watermark_history_id=batch_watermark, limit=batch_limit)
    recheck_batches = reader.fetch_batches_by_ids(open_ids) if open_ids else []

    # Merge without duplicates, preserving order
    batches_by_id = {b["BatchHistoryId"]: b for b in recheck_batches}
    for b in new_batches:
        batches_by_id[b["BatchHistoryId"]] = b
    batches = [batches_by_id[k] for k in sorted(batches_by_id.keys())]

    logger.info(
        f"    Extracted {len(new_batches)} new batches and {len(recheck_batches)} open batches from SQL Server."
    )

    synced_batches = 0
    if batches:
        max_batch_id = max(
            state.get("last_batch_history_id", 0),
            max((b["BatchHistoryId"] for b in new_batches), default=0),
        )
        still_open_ids = [b["BatchHistoryId"] for b in batches if not b.get("DatasetClosed")]
        if loader and not dry_run:
            synced_batches = loader.sync_batches(batches, recipe_ops_map=recipe_ops_map, recipe_meta_map=recipe_meta_map)
            state["last_batch_history_id"] = max_batch_id
            state["open_batch_history_ids"] = still_open_ids
            state["total_batches_synced"] = state.get("total_batches_synced", 0) + synced_batches
            logger.info(
                f"    Successfully synced {synced_batches} batches to MongoDB (open batches tracked: {len(still_open_ids)})."
            )
        else:
            logger.info(f"    [Dry-run] Sample batch: {batches[-1]['BatchNumber']} ({batches[-1]['RecipeName']})")

    # Build batch time windows & metadata map for telemetry/alarm/audit correlation
    window_batches = batches if (full_sync or sync_all) else reader.fetch_batches(watermark_history_id=0, limit=10000)
    batch_windows = []
    batch_meta_map: Dict[int, Dict[str, Any]] = {}
    for b in window_batches:
        uc_s = _to_utc(b.get("UcStartTime")) or _to_utc(b.get("StartTime"))
        uc_e = _to_utc(b.get("UcEndTime")) or _to_utc(b.get("EndTime"))
        bno = str(b["BatchNumber"]).strip()
        if uc_s:
            batch_windows.append((uc_s, uc_e, bno))
        batch_meta_map[int(b["BatchHistoryId"])] = {
            "batchNo": bno,
            "lotNo": str(b.get("SubBatchNumber") or "NA").strip(),
            "status": "COMPLETED" if b.get("DatasetClosed") else "IN_PROGRESS",
            "ucStart": uc_s,
        }

    # 3. Fetch & Sync Process Telemetry from Monthly Partition DBs
    synced_telemetry = 0
    if batches and loader and not dry_run:
        partition_dbs = reader.list_partition_dbs()
        tag_map = reader.fetch_historical_tags()
        for pdb in partition_dbs:
            ym = pdb.replace("MegaviewProduction", "")
            pdb_batch_ids = [
                int(b["BatchHistoryId"])
                for b in batches
                if (batch_meta_map[int(b["BatchHistoryId"])]["ucStart"] or datetime.min.replace(tzinfo=timezone.utc)).strftime("%Y%m") == ym
            ]
            if not pdb_batch_ids:
                continue
            logger.info(f"--> Extracting telemetry from {pdb} for {len(pdb_batch_ids)} batches...")
            for i in range(0, len(pdb_batch_ids), 50):
                chunk_ids = pdb_batch_ids[i:i + 50]
                sample_rows = reader.fetch_batch_telemetry(pdb, chunk_ids)
                synced_telemetry += loader.sync_telemetry(batch_meta_map, sample_rows, tag_map)
        logger.info(f"    Successfully synced {synced_telemetry} telemetry samples to MongoDB.")

    # 4. Fetch & Sync Alarms (watermarked by ActLoTimeShow)
    alarm_watermark = None
    if not (full_sync or sync_all) and state.get("last_alarm_time"):
        try:
            alarm_watermark = datetime.fromisoformat(str(state["last_alarm_time"]))
        except ValueError:
            alarm_watermark = None

    logger.info(f"--> Extracting alarms (since: {alarm_watermark or 'beginning'}, limit: {alarm_limit})...")
    alarms = reader.fetch_alarms(watermark_time=alarm_watermark, limit=alarm_limit)
    logger.info(f"    Extracted {len(alarms)} alarms from SQL Server.")
    if loader and not dry_run and alarms:
        synced_alarms = loader.sync_alarms(alarms, batch_windows=batch_windows)
        alarm_times = [a["AlarmTime"] for a in alarms if a.get("AlarmTime") is not None]
        if alarm_times:
            state["last_alarm_time"] = max(alarm_times).isoformat()
        state["total_alarms_synced"] = state.get("total_alarms_synced", 0) + synced_alarms
        logger.info(f"    Successfully synced {synced_alarms} alarms to MongoDB.")

    # 5. Fetch & Sync Audit Trail
    # If sync_all, dynamically extract the most recent 25,000 audit events
    if sync_all:
        max_audit = reader.fetch_max_audit_id()
        audit_watermark = max(0, max_audit - 25000)
        audit_chunk = 25000
    else:
        audit_watermark = 0 if full_sync else state.get("last_audit_scada_id", 0)
        audit_chunk = config["ingestion"].get("audit_chunk_size", 2000)

    logger.info(f"--> Extracting SCADA audit trail (after Id: {audit_watermark}, limit: {audit_chunk})...")
    audits = reader.fetch_audit_system(watermark_id=audit_watermark, limit=audit_chunk)
    logger.info(f"    Extracted {len(audits)} audit events from SQL Server.")
    if audits:
        max_audit_id = max(a["Id"] for a in audits)
        if loader and not dry_run:
            synced_audits = loader.sync_audit_events(audits, batch_windows=batch_windows)
            state["last_audit_scada_id"] = max_audit_id
            state["total_audits_synced"] = state.get("total_audits_synced", 0) + synced_audits
            logger.info(f"    Successfully synced {synced_audits} audit records to MongoDB.")

    # 5. Update Live Status
    latest_batch = batches[-1] if batches else None
    if loader and not dry_run:
        loader.update_live_status(latest_batch=latest_batch, is_online=True)
        state["last_sync_at"] = datetime.now(timezone.utc).isoformat()
        loader.save_state(state)

    reader.close()

    summary = {
        "status": "COMPLETED",
        "batches_extracted": len(batches),
        "telemetry_samples_synced": synced_telemetry,
        "alarms_extracted": len(alarms),
        "audits_extracted": len(audits),
        "recipes_extracted": len(recipes),
        "watermark_batch_id": state.get("last_batch_history_id"),
        "watermark_audit_id": state.get("last_audit_scada_id"),
    }
    logger.info(f"Run completed successfully: {json.dumps(summary)}")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ADAVIS SQL Ingestion Tool (FBP-02)")
    parser.add_argument("--all", action="store_true", help="Sync all batches, recipes, alarms, and recent audits")
    parser.add_argument("--full-sync", action="store_true", help="Reset watermarks and run full sync")
    parser.add_argument("--limit", type=int, default=500, help="Maximum batches per cycle")
    parser.add_argument("--dry-run", action="store_true", help="Extract without writing to MongoDB")
    args = parser.parse_args()

    run_sync(full_sync=args.full_sync, sync_all=args.all, limit=args.limit, dry_run=args.dry_run)
