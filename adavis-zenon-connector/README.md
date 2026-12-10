# ADAVIS Zenon SCADA Direct MongoDB Connector

Enterprise IIoT Edge Connector for **COPA-DATA Zenon SCADA** systems running on pharmaceutical production equipment (e.g., **Capsule Fillers (CF)**, **Blister Packaging Machines (BP)**, **Tablet Presses (TP)**).

Complies with **US FDA 21 CFR Part 11**, **EU Annex 11**, and **cGMP (21 CFR 210/211)**. Writes directly to the ADAVIS MongoDB platform (`adavis_platform`), matching the architecture of `file_ingestion_service` and `sql_ingestion_service`.

---

## 🌟 Key Features

1. **Direct High-Speed MongoDB Ingestion:**
   - Populates standard ADAVIS platform collections:
     - `iiot_batch_summary`
     - `iiot_ts_batch_<equipmentCode>`
     - `iiot_ts_audit_<equipmentCode>`
     - `iiot_ts_alarm_<equipmentCode>`
   - Native bulk operations (`insert_many`) with zero HTTP overhead.
2. **Zero Hardcoding & Dynamic Auto-Discovery:**
   - Auto-detects equipment code (`CF-02`, `CF-01`, `BP-01`) from system hostname or parent directories.
   - Auto-locates Zenon SCADA runtime archives (`.ARX`, `.ARS`, `.CEL`, `.AML`).
   - Dynamically decodes sensor variable channels without assuming fixed sizes.
3. **21 CFR Part 11 Compliant Audit Trail Extraction:**
   - Decodes Zenon **Chronological Event List (`.CEL`)** 627-byte records (logins, recipe executions, parameter modifications).
   - Generates immutable SHA-256 integrity checksums for each archive.
4. **Continuous Production Time-Series Decoding:**
   - Decodes 24-byte IEEE 754 double precision periodic measurements from `PM*.ARX` files.
5. **Alarm & Downtime Parsing:**
   - Extracts 409-byte alarm records from `A*.AML` files mapped to exact batch timeframes.
6. **Fault-Tolerant Offline Buffer:**
   - Embedded local SQLite queue caches unsent payloads if MongoDB is temporarily unreachable and automatically flushes on reconnection.

---

## 📁 Repository Structure

```
adavis-zenon-connector/
│
├── config/
│   ├── settings.py              # Environment settings & dynamic fallbacks
│   └── logging_config.py        # Rotating file loggers for plant floor auditing
│
├── core/                        # Zenon SCADA Binary Parsers (Zero Hardcoding)
│   ├── ars_parser.py            # Parses .ARS files (Batch ID, recipe, operator, timestamps)
│   ├── arx_parser.py            # Dynamically parses .ARX files (Process time-series & summary values)
│   ├── cel_parser.py            # Decodes .CEL files (627-byte 21 CFR Part 11 audit records)
│   └── aml_parser.py            # Decodes .AML files (409-byte alarm records)
│
├── models/                      # Data Contracts (Dataclasses)
│   ├── batch.py                 # Batch metadata schema
│   ├── measurement.py           # Time-series process measurement schema
│   ├── audit_event.py           # Audit trail event schema
│   └── alarm.py                 # Alarm event schema
│
├── pipeline/                    # Orchestration & State Tracking
│   ├── discovery.py             # Dynamic equipment and Zenon directory auto-detection
│   ├── state_tracker.py         # Watermark management (tracks processed files & checksums)
│   └── orchestrator.py          # Coordinates: Discovery -> Parse -> Batch -> Mongo Ingestion
│
├── transport/                   # Direct MongoDB Storage & Resiliency
│   ├── mongo_loader.py          # Direct MongoDB writer for ADAVIS collections
│   └── offline_buffer.py        # Local SQLite queue for automatic caching during outages
│
├── deploy/                      # Production Deployment & Installation
│   ├── Dockerfile               # Container deployment for edge gateways
│   ├── install_windows_service.bat # One-click Windows Service setup (via NSSM)
│   └── adavis-agent.service     # Linux systemd daemon definition
│
├── tests/                       # Unit & Integration Tests
│   ├── test_parsers.py          # Parser tests using actual Zenon files
│   └── test_client.py           # Offline buffer & state tracker tests
│
├── main.py                      # Application entrypoint (CLI & Service Runner)
├── requirements.txt             # Python dependencies
├── .env                         # Local environment configuration
├── .env.example                 # Environment template
└── README.md                    # Setup and architecture documentation
```

---

## 🚀 Quick Start

### 1. Installation
```bash
cd /home/shan/Development/ADAVIS/backend/adavis-zenon-connector
pip install -r requirements.txt
```

### 2. Run Tests
Verify all binary parsers, offline queues, and MongoDB fallback logic:
```bash
python3 -m unittest discover -s tests -v
```

### 3. Run a Single Test Ingestion Cycle (Dry Run)
Simulates extraction without writing to MongoDB:
```bash
python3 main.py --run-once --dry-run
```

### 4. Run Live Ingestion
Directly writes all batches to MongoDB (`adavis_platform`):
```bash
python3 main.py --run-once
```

### 5. Run Continuous Production Monitoring
Monitors Zenon SCADA continuously every 60 seconds:
```bash
python3 main.py --interval 60
```
