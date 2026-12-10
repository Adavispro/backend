# ADAVIS SQL Ingestion Service (FBP-02)

Production-grade SQL Ingestion and Data Synchronization Service for **Fluid Bed Processor 2 (`FBP-02`) / ACG Megaview SCADA** into the **ADAVIS IIoT Platform**.

---

## 1. Overview & Capabilities

- **Zero SCADA Disruption**: Uses `WITH (NOLOCK)` on all SQL Server table queries to eliminate concurrency locks on the machine IPC runtime.
- **Incremental CDC / Watermarking**: Statefully records the highest processed `BatchHistoryId` and `AuditId` in `.state.json`, guaranteeing that every scheduled run only extracts fresh deltas.
- **FDA 21 CFR Part 11 Audit Trail Sync**: Ingests detailed operator setpoint adjustments, equipment alarms, and operational parameters into MongoDB (`iiot_ts_audit_FBP02`).
- **Unified Batch Summary**: Merges Stage 2 (Drying/Fluid Bed) batch runs into `iiot_batch_summary` alongside RMG (Stage 1), Blender (Stage 3), and Compression (Stage 4).
- **Idempotency**: All MongoDB writes use compound unique indexes and `bulk_write` upserts, preventing duplicate records if a cycle is retried.

---

## 2. Directory Structure

```
backend/sql_ingestion_service/
├── config/
│   └── sql_ingestion_config.json    # Machine SQL Server & MongoDB connection definitions
├── core/
│   ├── __init__.py
│   ├── db_reader.py                 # PyMSSQL reader for MegaviewProduction & MegaviewAudit
│   └── mongo_loader.py              # MongoDB upsert and watermark persistence engine
├── logs/                            # Execution and scheduler logs
├── staging/                         # Optional local extracted cache
├── .env                             # Environment configuration
├── .env.example                     # Environment template
├── .state.json                      # Persistent watermark checkpoint store
├── ingest_sql_run.py                # Standalone on-demand execution script
├── ingest_sql_scheduler.py          # Continuous background polling daemon
├── requirements.txt                 # Python dependencies (pymssql, pymongo, python-dotenv)
└── README.md                        # Documentation
```

---

## 3. Data Source Mapping

| Megaview SQL Server (Source) | ADAVIS MongoDB Collection (Target) | Mapping Logic |
| :--- | :--- | :--- |
| **`prBatches`** + **`prBatchHistory`** | **`iiot_batch_summary`** | Unified batch card (`batch_number`, `stage_id: "STAGE-2"`, `status`, `start_time`, `end_time`) |
| **`prBatchHistory`** | **`iiot_ts_batch_FBP02`** | Detailed batch run history (`batch_history_id`, `sub_batch_number`, `is_closed`) |
| **`prAlarms`** | **`iiot_ts_alarm_FBP02`** | Machine alarms and fault events (`alarm_no`, `alarm_text`, `timestamp`) |
| **`Audit_ScadaSystem`** | **`iiot_ts_audit_FBP02`** | 21 CFR Part 11 audit trails (`operator_login`, `old_text`, `new_text`, `timestamp`) |
| **`prXmlRecipes`** | **`iiot_batch_recipes`** | Machine recipe definitions and parameter profiles |
| **`wkStatus`** | **`iiot_equipment_live_status`** | Real-time machine heartbeat and active batch card |

---

## 4. Setup & Running

### A. Environment Configuration
Verify your connection parameters in `.env`:
```env
MSSQL_HOST=localhost
MSSQL_PORT=1433
MSSQL_USER=sa
MSSQL_PASSWORD=Adavis@Sql2026!
MSSQL_PROD_DB=MegaviewProduction
MSSQL_AUDIT_DB=MegaviewAudit

MONGO_URI=mongodb://admin:Admin123!@localhost:37017/adavis_platform?authSource=admin
MONGO_DB_NAME=adavis_platform
```

### B. Run a Single Sync Cycle (Dry Run / Test)
To verify database connectivity and inspect extracted records without modifying MongoDB:
```bash
python3 ingest_sql_run.py --dry-run
```

### C. Run Ingestion (Sync to MongoDB)
```bash
# Incremental sync (only new records since last watermark)
python3 ingest_sql_run.py

# Force a full synchronization from the beginning
python3 ingest_sql_run.py --full-sync
```

### D. Run as Continuous Daemon (Scheduler)
Polls the SQL database every 15 minutes (or custom interval):
```bash
# Run daemon polling every 60 seconds
python3 ingest_sql_scheduler.py --interval 60
```

---

## 5. Integrating with `start-dev.sh`

When starting the platform with `./start-dev.sh --with-ingestion`, the SQL Ingestion Service starts alongside the API and File ingestion services. Logs are written to `.logs/sql_ingestion.log`.
