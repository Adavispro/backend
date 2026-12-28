"""
Database Reader for ACG Megaview SQL Server (FBP-02).
Extracts batches, recipes, alarms, and 21 CFR Part 11 audit trails incrementally.
Uses NOLOCK to guarantee zero locking or interference with the SCADA runtime engine.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional
import pymssql

logger = logging.getLogger("fbp.db_reader")


class MegaviewDbReader:
    """Reader for Megaview SQL Server databases (MegaviewProduction, MegaviewAudit, MegaviewWork)."""

    def __init__(
        self,
        host: str = "localhost",
        port: int = 1433,
        user: str = "sa",
        password: str = "Adavis@Sql2026!",
        prod_db: str = "MegaviewProduction",
        audit_db: str = "MegaviewAudit",
        work_db: str = "MegaviewWork",
        timeout: int = 60,
    ):
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.prod_db = prod_db
        self.audit_db = audit_db
        self.work_db = work_db
        self.timeout = timeout
        self._prod_conn: Optional[pymssql.Connection] = None
        self._audit_conn: Optional[pymssql.Connection] = None
        self._work_conn: Optional[pymssql.Connection] = None

    def _get_connection(self, database: str) -> pymssql.Connection:
        """Create or return a connection to the requested database."""
        return pymssql.connect(
            server=self.host,
            port=self.port,
            user=self.user,
            password=self.password,
            database=database,
            timeout=self.timeout,
            login_timeout=15,
            as_dict=True,
        )

    @property
    def prod_conn(self) -> pymssql.Connection:
        if self._prod_conn is None:
            self._prod_conn = self._get_connection(self.prod_db)
        return self._prod_conn

    @property
    def audit_conn(self) -> pymssql.Connection:
        if self._audit_conn is None:
            self._audit_conn = self._get_connection(self.audit_db)
        return self._audit_conn

    @property
    def work_conn(self) -> pymssql.Connection:
        if self._work_conn is None:
            self._work_conn = self._get_connection(self.work_db)
        return self._work_conn

    def test_connection(self) -> Dict[str, bool]:
        """Test connectivity to all configured databases."""
        results = {}
        for db_name in [self.prod_db, self.audit_db, self.work_db]:
            try:
                conn = self._get_connection(db_name)
                with conn.cursor() as cur:
                    cur.execute("SELECT 1 AS ok")
                    row = cur.fetchone()
                    results[db_name] = bool(row and row["ok"] == 1)
                conn.close()
            except Exception as e:
                logger.error(f"Connection test failed for database '{db_name}': {e}")
                results[db_name] = False
        return results

    def fetch_batches(
        self,
        watermark_history_id: int = 0,
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        """
        Fetch batches incrementally by BatchHistoryId.
        Includes batch number, recipe, start/end times, and completion state.
        """
        query = f"""
            SELECT TOP ({limit})
                h.BatchHistoryId,
                b.BatchId,
                b.BatchNumber,
                h.SubBatchNumber,
                h.ExtRecipeKeyName AS RecipeName,
                h.ExtRecipeVersion AS RecipeVersion,
                h.LoTimeOpen AS StartTime,
                h.LoTimeClose AS EndTime,
                h.UcTimeOpen AS UcStartTime,
                h.UcTimeClose AS UcEndTime,
                h.DatasetClosed
            FROM prBatchHistory h WITH (NOLOCK)
            JOIN prBatches b WITH (NOLOCK) ON h.BatchId = b.BatchId
            WHERE h.BatchHistoryId > %s
            ORDER BY h.BatchHistoryId ASC
        """
        with self.prod_conn.cursor() as cur:
            cur.execute(query, (watermark_history_id,))
            return cur.fetchall()

    def fetch_batches_by_ids(self, batch_history_ids: List[int]) -> List[Dict[str, Any]]:
        """
        Re-fetch specific BatchHistoryId rows (used to detect when in-progress batches close).
        """
        if not batch_history_ids:
            return []
        placeholders = ", ".join(["%s"] * len(batch_history_ids))
        query = f"""
            SELECT
                h.BatchHistoryId,
                b.BatchId,
                b.BatchNumber,
                h.SubBatchNumber,
                h.ExtRecipeKeyName AS RecipeName,
                h.ExtRecipeVersion AS RecipeVersion,
                h.LoTimeOpen AS StartTime,
                h.LoTimeClose AS EndTime,
                h.UcTimeOpen AS UcStartTime,
                h.UcTimeClose AS UcEndTime,
                h.DatasetClosed
            FROM prBatchHistory h WITH (NOLOCK)
            JOIN prBatches b WITH (NOLOCK) ON h.BatchId = b.BatchId
            WHERE h.BatchHistoryId IN ({placeholders})
            ORDER BY h.BatchHistoryId ASC
        """
        with self.prod_conn.cursor() as cur:
            cur.execute(query, tuple(batch_history_ids))
            return cur.fetchall()

    def fetch_alarms(
        self,
        watermark_time: Optional[datetime] = None,
        limit: int = 500,
    ) -> List[Dict[str, Any]]:
        """
        Fetch machine alarms and faults.
        """
        if watermark_time:
            query = f"""
                SELECT TOP ({limit})
                    a.AlarmId,
                    a.AlarmNo,
                    a.AlarmSubNo,
                    a.Description,
                    a.UserLanguageAlarmText AS AlarmText,
                    a.AlarmStatusId,
                    a.ActLoTimeShow AS AlarmTime,
                    a.ActUcTimeShow AS UcAlarmTime
                FROM prAlarms a WITH (NOLOCK)
                WHERE a.ActLoTimeShow >= %s
                ORDER BY a.ActLoTimeShow ASC
            """
            with self.prod_conn.cursor() as cur:
                cur.execute(query, (watermark_time,))
                return cur.fetchall()
        else:
            query = f"""
                SELECT TOP ({limit})
                    a.AlarmId,
                    a.AlarmNo,
                    a.AlarmSubNo,
                    a.Description,
                    a.UserLanguageAlarmText AS AlarmText,
                    a.AlarmStatusId,
                    a.ActLoTimeShow AS AlarmTime,
                    a.ActUcTimeShow AS UcAlarmTime
                FROM prAlarms a WITH (NOLOCK)
                ORDER BY a.ActLoTimeShow ASC
            """
            with self.prod_conn.cursor() as cur:
                cur.execute(query)
                return cur.fetchall()

    def fetch_audit_system(
        self,
        watermark_id: int = 0,
        limit: int = 2000,
    ) -> List[Dict[str, Any]]:
        """
        Fetch 21 CFR Part 11 SCADA audit trail events incrementally.
        Tracks parameter setpoints, manual overrides, and operations.
        """
        query = f"""
            SELECT TOP ({limit})
                s.Id,
                s.AuditCode,
                s.LoTimeStamp AS Timestamp,
                s.UcTimeStamp AS UcTimestamp,
                s.ComputerNode,
                s.Operator_LoginName AS OperatorLogin,
                s.Operator_FullName AS OperatorName,
                s.Description,
                s.OldText,
                s.NewText,
                s.Reason,
                s.Comment
            FROM Audit_ScadaSystem s WITH (NOLOCK)
            WHERE s.Id > %s
            ORDER BY s.Id ASC
        """
        with self.audit_conn.cursor() as cur:
            cur.execute(query, (watermark_id,))
            return cur.fetchall()

    def fetch_max_audit_id(self) -> int:
        """Return the highest Id in Audit_ScadaSystem (0 if empty)."""
        with self.audit_conn.cursor() as cur:
            cur.execute("SELECT ISNULL(MAX(Id), 0) AS max_id FROM Audit_ScadaSystem WITH (NOLOCK)")
            row = cur.fetchone()
            return int(row["max_id"]) if row and row.get("max_id") is not None else 0

    def fetch_audit_security(
        self,
        watermark_id: int = 0,
        limit: int = 1000,
    ) -> List[Dict[str, Any]]:
        """
        Fetch user management and security audit events (logins, logouts, access control).
        """
        query = f"""
            SELECT TOP ({limit})
                m.AuditId,
                m.AuditCode,
                m.LoTimeStamp AS Timestamp,
                m.ComputerName,
                m.ExeLoginName AS OperatorLogin,
                m.ExeFullName AS OperatorName,
                m.AffObject AS TargetObject,
                m.AddInfo AS AdditionalInfo,
                m.OldValue,
                m.NewValue,
                m.Comment
            FROM Audit_MvSecurity m WITH (NOLOCK)
            WHERE m.AuditId > %s
            ORDER BY m.AuditId ASC
        """
        with self.audit_conn.cursor() as cur:
            cur.execute(query, (watermark_id,))
            return cur.fetchall()

    def fetch_max_audit_id(self) -> int:
        """Return the highest Id in Audit_ScadaSystem (0 if empty)."""
        with self.audit_conn.cursor() as cur:
            cur.execute("SELECT ISNULL(MAX(Id), 0) AS max_id FROM Audit_ScadaSystem WITH (NOLOCK)")
            row = cur.fetchone()
            return int(row["max_id"]) if row and row.get("max_id") is not None else 0

    def fetch_recipes(
        self,
        watermark_id: int = 0,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """
        Fetch XML recipes and parameter profiles.
        """
        query = f"""
            SELECT TOP ({limit})
                r.XmlRecipeId,
                r.RecipeGroup,
                r.RecipeType,
                r.ProcessType,
                r.RecipeName,
                r.RecipeVersion,
                r.RecipeHeader,
                r.RecipeSteps,
                r.RecipeSchema
            FROM prXmlRecipes r WITH (NOLOCK)
            WHERE r.XmlRecipeId > %s
            ORDER BY r.XmlRecipeId ASC
        """
        with self.prod_conn.cursor() as cur:
            cur.execute(query, (watermark_id,))
            return cur.fetchall()

    def fetch_work_status(self) -> Dict[str, Any]:
        """Fetch active machine work status and latest alarm."""
        try:
            with self.work_conn.cursor() as cur:
                cur.execute("SELECT TOP 1 * FROM wkStatus WITH (NOLOCK)")
                status = cur.fetchone() or {}
                return status
        except Exception as e:
            logger.warning(f"Could not read wkStatus: {e}")
            return {}

    def list_partition_dbs(self) -> List[str]:
        """List online monthly MegaviewProductionYYYYMM partition databases."""
        query = """
            SELECT name
            FROM sys.databases WITH (NOLOCK)
            WHERE name LIKE 'MegaviewProduction20%' AND state_desc = 'ONLINE'
            ORDER BY name ASC
        """
        with self.prod_conn.cursor() as cur:
            cur.execute(query)
            return [row["name"] for row in cur.fetchall()]

    def fetch_historical_tags(self) -> Dict[int, str]:
        """Fetch HistoricalDataId -> tag name mapping from prHistoricalDatas."""
        query = """
            SELECT HistoricalDataId, UserLanguageElement, Element
            FROM prHistoricalDatas WITH (NOLOCK)
        """
        with self.prod_conn.cursor() as cur:
            cur.execute(query)
            tags: Dict[int, str] = {}
            for row in cur.fetchall():
                name = str(row.get("UserLanguageElement") or row.get("Element") or "").strip()
                if name:
                    tags[int(row["HistoricalDataId"])] = name
            return tags

    def fetch_batch_telemetry(
        self,
        partition_db: str,
        batch_history_ids: List[int],
    ) -> List[Dict[str, Any]]:
        """
        Fetch process telemetry samples and values for the given BatchHistoryIds
        from a monthly partition database (e.g. MegaviewProduction202612).
        """
        if not batch_history_ids:
            return []
        placeholders = ", ".join(["%s"] * len(batch_history_ids))
        query = f"""
            SELECT
                x.BatchHistoryId,
                s.HistoricalDataSampleId,
                s.UcTimeStamp,
                s.LoTimeStamp,
                si.StepName,
                si.StepNumber,
                si.StepCounter,
                v.HistoricalDataId,
                v.DataValue
            FROM [{partition_db}].dbo.prBatchHistory_x_HistoricalDataSamples x WITH (NOLOCK)
            JOIN [{partition_db}].dbo.prHistoricalDataSamples s WITH (NOLOCK)
              ON x.HistoricalDataSampleId = s.HistoricalDataSampleId
            LEFT JOIN [{partition_db}].dbo.prStepInfo si WITH (NOLOCK)
              ON x.StepInfoId = si.StepInfoId
            JOIN [{partition_db}].dbo.prHistoricalDataValues v WITH (NOLOCK)
              ON s.HistoricalDataSampleId = v.HistoricalDataSampleId
            WHERE x.BatchHistoryId IN ({placeholders})
            ORDER BY s.UcTimeStamp ASC, s.HistoricalDataSampleId ASC
        """
        with self.prod_conn.cursor() as cur:
            cur.execute(query, tuple(batch_history_ids))
            return cur.fetchall()

    def close(self):
        """Close all open database connections."""
        for conn in [self._prod_conn, self._audit_conn, self._work_conn]:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
        self._prod_conn = None
        self._audit_conn = None
        self._work_conn = None
