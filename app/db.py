# app/db.py
from __future__ import annotations

import os
import shutil
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, Optional, Sequence, List, Tuple

from app.branding import user_data_dir
from app.logger import get_logger, log_exception

# Tolérance monétaire globale (arrondi flottant / cents)
# Utilisée pour éviter des rejets sur des écarts infimes (ex: 0.005 de différence).
# Si l'excédent est dans cette tolérance, le montant est plafonné au reste dû.
EPS_PAYMENT = 0.01

# Liquidation logic defaults (validated from user workflow / real documents)
LIQUIDATION_COMMERCIAL_DISCOUNT_RATE = 10.0
LIQUIDATION_PARTNER_COMMISSION_RATE = 3.0

# -------------------------
# Helpers (required by ui.py)
# -------------------------
def today_ymd() -> str:
    return date.today().strftime("%Y-%m-%d")

def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def normalize_trailer_no(value: Any) -> str:
    """Normalize trailer/remorque identifiers for cross-document matching.

    Example: ``R 8006 BCN`` and ``R8006BCN`` become the same key.
    """
    raw = "" if value is None else str(value)
    return "".join(ch for ch in raw.upper() if ch.isalnum())


class DB:
    """
    SQLite wrapper expected by ui.py.

    Goals:
    - Keep ui.py running even when upgrading an existing .db (add missing tables/columns).
    - Provide compatibility aliases for methods used by different UI revisions.
    """

    # Present in every Oudex database whatever its age: used to refuse other
    # SQLite files before an import.
    _CORE_TABLES = ("companies", "clients", "shipments")

    # Copies of the database kept in the backup folder before each import.
    _SAFETY_COPY_PREFIX = "avant_import_"
    _SAFETY_COPIES_KEPT = 10

    def __init__(self, path: Optional[str] = None):
        self.log = get_logger()
        # Depth of the currently open managed transaction (0 = none).
        # Used so exec() does not auto-commit in the middle of a multi-statement
        # write, and so nested transaction() blocks use SAVEPOINTs. Must be set
        # before any exec() call (schema/seed run during __init__).
        self._tx_depth = 0
        # --- Single Source of Truth (fixed DB location across app copies) ---
        # Problem solved: deleting a company "comes back" after restart when the app opens a different DB file
        # (e.g., running another copy from another folder). To prevent this, we store the working DB in a
        # stable user data directory (AppData on Windows).

        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # project root (portable copy)
        self.base_dir = base_dir  # used by to_rel_path()/to_abs_path()

        # Stable location. New installs use Oudex; upgraded installs keep the
        # existing legacy data folder when it already contains the active DB.
        resolved_user_data_dir = str(user_data_dir())
        os.makedirs(resolved_user_data_dir, exist_ok=True)
        self.user_data_dir = resolved_user_data_dir

        stable_db = os.path.join(resolved_user_data_dir, "trade_manager.db")

        # Legacy/portable DB inside the app folder (used by old versions)
        portable_storage_dir = os.path.join(base_dir, "storage")
        portable_db = os.path.join(portable_storage_dir, "trade_manager.db")

        # ------------------------------------------------------------
        # One-time hard reset (requested): create a totally fresh DB.
        # We use a marker file shipped with the app copy to avoid
        # resetting on every launch.
        # ------------------------------------------------------------
        marker = os.path.join(base_dir, "RESET_DB_ON_FIRST_RUN")
        if not path and os.path.exists(marker):
            try:
                # First of all: in Program Files the marker cannot be removed, and the
                # database would be reset again at every start.
                os.remove(marker)
            except OSError as e:
                log_exception("RESET_DB_ON_FIRST_RUN ignored: the marker cannot be removed", e)
            else:
                # Kept under another name, never deleted.
                suffix = datetime.now().strftime('.before_reset_%Y%m%d_%H%M%S')
                for p in (stable_db, portable_db):
                    for old in (p, p + "-wal", p + "-shm"):
                        try:
                            if os.path.exists(old):
                                os.replace(old, p + suffix + old[len(p):])
                        except OSError as e:
                            log_exception(f"Failed setting aside {old} during reset", e)

        if not path:
            # Prefer stable DB if it already exists.
            if os.path.exists(stable_db):
                path = stable_db
            else:
                # First run after update: migrate the portable DB (if any) to the stable location.
                if os.path.exists(portable_db):
                    try:
                        shutil.copy2(portable_db, stable_db)
                    except Exception as e:
                        log_exception("Failed migrating portable DB to stable location", e)
                path = stable_db

        self.path = os.path.abspath(path)

        # If legacy WAL/SHM exist next to the target DB, checkpoint then remove them.
        # (Users often copy only .db and lose last edits stored in WAL.)
        wal = self.path + "-wal"
        shm = self.path + "-shm"

        # Defensive recovery: a previous updater bug could copy a DataPack ZIP
        # over trade_manager.db when the downloaded pack had no extension. If
        # that happens, extract the real SQLite member before opening sqlite3.
        try:
            if os.path.exists(self.path):
                with open(self.path, 'rb') as f:
                    head = f.read(4)
                if head.startswith(b'PK'):
                    import zipfile

                    with zipfile.ZipFile(self.path, 'r') as z:
                        db_candidates = [
                            info for info in z.infolist()
                            if not info.is_dir() and str(info.filename or '').lower().endswith('.db')
                        ]
                        if not db_candidates:
                            raise RuntimeError('DataPack ZIP found at database path, but no .db member exists.')
                        wanted = os.path.basename(self.path).lower()
                        db_candidates.sort(
                            key=lambda info: (
                                os.path.basename(str(info.filename or '')).lower() == wanted,
                                int(getattr(info, 'file_size', 0) or 0),
                            ),
                            reverse=True,
                        )
                        db_info = db_candidates[0]
                        with z.open(db_info.filename, 'r') as src:
                            db_head = src.read(16)
                        if not db_head.startswith(b"SQLite format 3"):
                            raise RuntimeError('DataPack ZIP found at database path, but inner .db is not SQLite.')
                        tmp_db = self.path + '.recovered'
                        with z.open(db_info.filename, 'r') as src, open(tmp_db, 'wb') as dst:
                            shutil.copyfileobj(src, dst, 1024 * 1024)

                    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                    bad_backup = f'{self.path}.was_tmpack_{stamp}.tmpack'
                    os.replace(self.path, bad_backup)
                    os.replace(tmp_db, self.path)
        except Exception as e:
            log_exception('Failed recovering SQLite DB from DataPack at database path', e)
            raise

        self._open_connection()

        # Best effort: if there was a WAL from a previous run, merge it.
        try:
            self.cur.execute("PRAGMA wal_checkpoint(FULL);")
            self.conn.commit()
        except Exception as e:
            # harmless if not in WAL
            log_exception("wal_checkpoint during init failed (non-fatal)", e)

        # Remove stale WAL/SHM if any remain.
        for p in (wal, shm):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except Exception as e:
                log_exception(f"Failed removing stale sidecar file: {p}", e)

        # Integrity check (best effort). If corrupted, we stop early to avoid silent data loss.
        try:
            r = self.one("PRAGMA integrity_check")
            if r and str(r[0]).lower() != "ok":
                raise RuntimeError(f"SQLite integrity_check failed: {r[0]}")
        except Exception as e:
            log_exception("Database integrity check failed", e)
            raise

        self._ensure_schema()
        self._migrate_schema()
        self._ensure_seed()
        self.ensure_storage_settings()
        self.materialize_attachment_storage(copy_missing=False)

    def _open_connection(self) -> None:
        """Open self.path with the settings shared by every code path."""
        # timeout avoids 'database is locked' bursts on slow disks / antivirus scans.
        self.conn = sqlite3.connect(self.path, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.cur = self.conn.cursor()
        self._tx_depth = 0

        # Safer behavior
        self.cur.execute("PRAGMA foreign_keys = ON;")
        self.cur.execute("PRAGMA busy_timeout = 30000;")
        # Reliability defaults. We keep DELETE journal_mode for maximum portability in copied DBs.
        # (WAL is faster, but users often copy only the .db file and lose recent edits.)
        self.cur.execute("PRAGMA journal_mode = DELETE;")
        self.cur.execute("PRAGMA synchronous = FULL;")

    # -------------------------
    # Core query helpers
    # -------------------------
    def q(self, sql: str, params: Sequence[Any] = ()) -> List[sqlite3.Row]:
        return list(self.cur.execute(sql, params).fetchall())

    def one(self, sql: str, params: Sequence[Any] = ()) -> Optional[sqlite3.Row]:
        return self.cur.execute(sql, params).fetchone()

    def val(self, sql: str, params: Sequence[Any] = ()) -> Any:
        """Return the first column of the first row, else None.

        UI code uses this helper frequently (e.g. last_insert_rowid()).
        """
        r = self.one(sql, params)
        if not r:
            return None
        try:
            return r[0]
        except Exception:
            return None

    def exec(self, sql: str, params: Sequence[Any] = ()) -> int:
        """
        Execute a statement. Auto-commit happens ONLY when not inside a managed
        transaction.

        Previously this wrapper committed after every statement, which silently
        ended any transaction started with `exec("BEGIN")` right after the first
        inner statement. The intended `COMMIT`/`ROLLBACK` then had no real
        transaction to act on, so multi-statement write paths were never atomic
        and a mid-way failure left partial data behind.

        Now `BEGIN`/`COMMIT`/`ROLLBACK` are routed through a depth-aware
        mechanism (see `transaction()`); nested blocks use SAVEPOINTs. A plain
        statement commits immediately only at depth 0.
        Returns lastrowid (0 for statements where it's not applicable).
        """
        s = (sql or "").strip().upper()

        # Transaction control statements (depth-aware).
        if s.startswith("BEGIN"):
            self._tx_begin()
            return 0
        if s == "COMMIT":
            self._tx_commit()
            return 0
        if s == "ROLLBACK":
            self._tx_rollback()
            return 0

        cur = self.cur.execute(sql, params)
        if self._tx_depth == 0:
            self.conn.commit()
        return int(cur.lastrowid or 0)

    # -------------------------
    # Transaction management (atomic, re-entrant via SAVEPOINTs)
    # -------------------------
    def _tx_begin(self) -> None:
        if self._tx_depth == 0:
            # Open a real transaction only if sqlite isn't already inside one
            # (a prior DML may have implicitly started one under the default
            # isolation level).
            if not self.conn.in_transaction:
                self.cur.execute("BEGIN")
        else:
            self.cur.execute(f"SAVEPOINT oudex_sp_{self._tx_depth}")
        self._tx_depth += 1

    def _tx_commit(self) -> None:
        if self._tx_depth <= 0:
            # Defensive: a stray COMMIT outside any managed transaction.
            if self.conn.in_transaction:
                self.conn.commit()
            return
        self._tx_depth -= 1
        if self._tx_depth == 0:
            self.conn.commit()
        else:
            self.cur.execute(f"RELEASE oudex_sp_{self._tx_depth}")

    def _tx_rollback(self) -> None:
        if self._tx_depth <= 0:
            # Defensive: a stray ROLLBACK outside any managed transaction.
            if self.conn.in_transaction:
                self.conn.rollback()
            return
        self._tx_depth -= 1
        if self._tx_depth == 0:
            self.conn.rollback()
        else:
            self.cur.execute(f"ROLLBACK TO oudex_sp_{self._tx_depth}")
            self.cur.execute(f"RELEASE oudex_sp_{self._tx_depth}")

    @contextmanager
    def transaction(self):
        """Run a block of writes atomically.

        Re-entrant: a nested `with db.transaction()` uses a SAVEPOINT, so an
        inner failure rolls back only the inner work while the outer block can
        still commit. On any exception the (sub)transaction is rolled back and
        the exception re-raised.
        """
        self._tx_begin()
        try:
            yield
        except BaseException:
            self._tx_rollback()
            raise
        else:
            self._tx_commit()


    def reset_autoincrement(self, table_name: str) -> None:
        """Reset AUTOINCREMENT counter for a table (SQLite).
        Only meaningful if the table uses `INTEGER PRIMARY KEY AUTOINCREMENT`.
        """
        try:
            self.exec("DELETE FROM sqlite_sequence WHERE name=?", (table_name,))
        except Exception:
            # sqlite_sequence may not exist if no AUTOINCREMENT table has been created yet
            pass

    def is_table_empty(self, table_name: str) -> bool:
        try:
            r = self.one(f"SELECT COUNT(1) AS c FROM {table_name}")
            return (r and int(r["c"]) == 0)
        except Exception:
            return False

    def executescript(self, script: str) -> None:
        self.conn.executescript(script)
        self.conn.commit()

    def executescript_file(self, rel_path: str) -> None:
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        fp = rel_path
        if not os.path.isabs(fp):
            fp = os.path.join(base_dir, rel_path)
        with open(fp, "r", encoding="utf-8") as f:
            self.executescript(f.read())

    def close(self) -> None:
        try:
            try:
                # Ensure all changes are flushed into the main DB file.
                self.cur.execute("PRAGMA wal_checkpoint(FULL);")
                self.conn.commit()
            except Exception as e:
                log_exception("wal_checkpoint during close failed (non-fatal)", e)
            try:
                # Python 3.14 on Windows can keep the SQLite file locked while
                # a live cursor still references the connection.
                self.cur.close()
            except Exception as e:
                log_exception("DB cursor close failed (non-fatal)", e)
            self.conn.close()
        except Exception as e:
            log_exception("DB close failed", e)

    # -------------------------
    # Commit/Flush helpers (used by UI)
    # -------------------------
    def checkpoint(self) -> None:
        """Force a checkpoint / flush to disk (best effort)."""
        try:
            try:
                self.cur.execute("PRAGMA wal_checkpoint(FULL);")
            except Exception as e:
                log_exception("wal_checkpoint failed (non-fatal)", e)
            try:
                self.conn.commit()
            except Exception as e:
                log_exception("DB commit failed (non-fatal)", e)
            # Best-effort fsync
            try:
                if os.path.exists(self.path):
                    with open(self.path, "rb") as f:
                        try:
                            os.fsync(f.fileno())
                        except Exception:
                            pass
            except Exception:
                pass
        except Exception:
            pass

    def export_to_portable_storage(self) -> str:
        """Copy the database to the program's ``storage`` folder, or to the exports folder
        when the program is installed where the user cannot write. Returns the path of the copy."""
        reason: Exception | None = None
        for folder in (os.path.join(self.base_dir, "storage"), self.storage_root("export_root")):
            target = os.path.join(folder, "trade_manager.db")
            staged = target + ".tmp"
            try:
                os.makedirs(folder, exist_ok=True)
                with open(staged, "wb"):   # refused here, with its reason, when the folder is read-only
                    pass
                self._copy_database_to(staged)
                self._replace_file(staged, target)
            except (OSError, sqlite3.Error) as exc:
                reason = exc
                if os.path.exists(staged):
                    os.remove(staged)
            else:
                return target
        raise reason or OSError("Aucun dossier de destination.")

    # -------------------------
    # Introspection
    # -------------------------
    def table_columns(self, table: str) -> List[str]:
        try:
            rows = self.q(f"PRAGMA table_info({table})")
            return [r["name"] for r in rows]
        except Exception:
            return []

    def _has_table(self, table: str) -> bool:
        r = self.one("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
        return bool(r)

    def _ensure_column(self, table: str, col: str, ddl: str) -> None:
        if not self._has_table(table):
            return
        cols = set(self.table_columns(table))
        if col in cols:
            return
        self.exec(f"ALTER TABLE {table} ADD COLUMN {ddl}")

    def _backfill_liquidation_links_by_shipment(self, table: str) -> None:
        """Backfill liquidation_id only when a shipment has exactly one active liquidation.

        Trailer/remorque is intentionally never used here as a relational key.
        shipment_id is only a secondary locator, and we avoid blind assignment on
        multi-liquidation shipments.
        """
        if not self._has_table(table):
            return
        cols = set(self.table_columns(table))
        if 'shipment_id' not in cols or 'liquidation_id' not in cols:
            return
        self.exec(
            f"""
            UPDATE {table}
               SET liquidation_id = (
                   SELECT MIN(pl.id)
                     FROM partner_liquidations pl
                    WHERE pl.shipment_id = {table}.shipment_id
                      AND IFNULL(pl.active,1)=1
               )
             WHERE IFNULL(active,1)=1
               AND liquidation_id IS NULL
               AND shipment_id IS NOT NULL
               AND (
                   SELECT COUNT(1)
                     FROM partner_liquidations pl
                    WHERE pl.shipment_id = {table}.shipment_id
                      AND IFNULL(pl.active,1)=1
               ) = 1
            """
        )

    def _refresh_liquidation_coverage_views(self) -> None:
        """Rebuild liquidation-level coverage views.

        The reporting grain is partner_liquidations.id. trailer_no/remorque is a
        display field only and must not be used as the primary relational key.
        """
        self.executescript(
            """
            DROP VIEW IF EXISTS v_liquidation_invoice_coverage;
            CREATE VIEW v_liquidation_invoice_coverage AS
            WITH active_liquidations AS (
                SELECT pl.id AS liquidation_id,
                       pl.shipment_id,
                       pl.invoice_id AS direct_invoice_id
                  FROM partner_liquidations pl
                 WHERE IFNULL(pl.active,1)=1
            ),
            shipment_liquidation_counts AS (
                SELECT shipment_id,
                       COUNT(1) AS liquidation_count,
                       MIN(liquidation_id) AS single_liquidation_id
                  FROM active_liquidations
                 WHERE shipment_id IS NOT NULL
                 GROUP BY shipment_id
            ),
            unique_shipment_liquidations AS (
                SELECT shipment_id, single_liquidation_id AS liquidation_id
                  FROM shipment_liquidation_counts
                 WHERE liquidation_count = 1
            ),
            advance_like_invoices AS (
                SELECT DISTINCT advance_invoice_id AS invoice_id
                  FROM invoice_advance_allocations
                 WHERE IFNULL(active,1)=1
                   AND advance_invoice_id IS NOT NULL
                UNION
                SELECT DISTINCT p.invoice_id AS invoice_id
                  FROM payments p
                  JOIN client_payment_allocations a ON a.payment_id = p.id
                 WHERE IFNULL(p.active,1)=1
                   AND IFNULL(a.active,1)=1
                   AND p.invoice_id IS NOT NULL
                   AND a.invoice_id IS NULL
                   AND (a.shipment_id IS NOT NULL OR a.liquidation_id IS NOT NULL)
                UNION
                SELECT id AS invoice_id
                  FROM invoices
                 WHERE IFNULL(active,1)=1
                   AND (
                       LOWER(IFNULL(notes,'')) LIKE '%avance%'
                       OR LOWER(IFNULL(notes,'')) LIKE '%acompte%'
                   )
            ),
            raw_candidates AS (
                SELECT al.liquidation_id,
                       al.shipment_id,
                       al.direct_invoice_id AS invoice_id,
                       1 AS source_priority,
                       'partner_liquidations.invoice_id' AS source_type,
                       0 AS advance_only
                  FROM active_liquidations al
                  JOIN invoices di ON di.id = al.direct_invoice_id AND IFNULL(di.active,1)=1
                UNION ALL
                SELECT usl.liquidation_id,
                       usl.shipment_id,
                       i.id AS invoice_id,
                       2 AS source_priority,
                       'invoices.shipment_id' AS source_type,
                       0 AS advance_only
                  FROM unique_shipment_liquidations usl
                  JOIN invoices i ON i.shipment_id = usl.shipment_id
                 WHERE IFNULL(i.active,1)=1
                   AND NOT EXISTS (
                       SELECT 1 FROM advance_like_invoices ali WHERE ali.invoice_id = i.id
                   )
                UNION ALL
                SELECT COALESCE(isl.liquidation_id, usl.liquidation_id) AS liquidation_id,
                       isl.shipment_id,
                       isl.invoice_id,
                       3 AS source_priority,
                       CASE
                           WHEN isl.liquidation_id IS NOT NULL THEN 'invoice_shipment_links.liquidation_id'
                           ELSE 'invoice_shipment_links.shipment_id'
                       END AS source_type,
                       0 AS advance_only
                  FROM invoice_shipment_links isl
                  JOIN invoices li ON li.id = isl.invoice_id AND IFNULL(li.active,1)=1
                  LEFT JOIN unique_shipment_liquidations usl ON usl.shipment_id = isl.shipment_id
                 WHERE IFNULL(isl.active,1)=1
                   AND COALESCE(isl.liquidation_id, usl.liquidation_id) IS NOT NULL
                   AND NOT EXISTS (
                       SELECT 1 FROM advance_like_invoices ali WHERE ali.invoice_id = isl.invoice_id
                   )
                UNION ALL
                SELECT COALESCE(ia.liquidation_id, usl.liquidation_id) AS liquidation_id,
                       COALESCE(ia.shipment_id, al.shipment_id) AS shipment_id,
                       COALESCE(ti.id, ai.id) AS invoice_id,
                       4 AS source_priority,
                       CASE
                           WHEN ti.id IS NOT NULL THEN 'invoice_advance_allocations.target_invoice_id'
                           ELSE 'invoice_advance_allocations.advance_invoice_id'
                       END AS source_type,
                       CASE
                           WHEN ti.id IS NULL THEN 1
                           ELSE 0
                       END AS advance_only
                  FROM invoice_advance_allocations ia
                  LEFT JOIN invoices ti ON ti.id = ia.target_invoice_id AND IFNULL(ti.active,1)=1
                  LEFT JOIN invoices ai ON ai.id = ia.advance_invoice_id AND IFNULL(ai.active,1)=1
                  LEFT JOIN unique_shipment_liquidations usl ON usl.shipment_id = ia.shipment_id
                  LEFT JOIN active_liquidations al ON al.liquidation_id = ia.liquidation_id
                 WHERE IFNULL(ia.active,1)=1
                   AND COALESCE(ia.liquidation_id, usl.liquidation_id) IS NOT NULL
                   AND COALESCE(ti.id, ai.id) IS NOT NULL
            ),
            ranked AS (
                SELECT rc.*,
                       ROW_NUMBER() OVER (
                           PARTITION BY rc.liquidation_id, rc.invoice_id
                           ORDER BY rc.source_priority ASC, rc.source_type ASC, rc.invoice_id ASC
                       ) AS rn
                  FROM raw_candidates rc
            )
            SELECT liquidation_id,
                   shipment_id,
                   invoice_id,
                   source_priority,
                   source_type,
                   advance_only
              FROM ranked
             WHERE rn = 1;

            DROP VIEW IF EXISTS v_liquidation_advance_coverage;
            CREATE VIEW v_liquidation_advance_coverage AS
            WITH active_liquidations AS (
                SELECT pl.id AS liquidation_id,
                       pl.shipment_id
                  FROM partner_liquidations pl
                 WHERE IFNULL(pl.active,1)=1
            ),
            shipment_liquidation_counts AS (
                SELECT shipment_id,
                       COUNT(1) AS liquidation_count,
                       MIN(liquidation_id) AS single_liquidation_id
                  FROM active_liquidations
                 WHERE shipment_id IS NOT NULL
                 GROUP BY shipment_id
            ),
            unique_shipment_liquidations AS (
                SELECT shipment_id, single_liquidation_id AS liquidation_id
                  FROM shipment_liquidation_counts
                 WHERE liquidation_count = 1
            )
            SELECT COALESCE(ia.liquidation_id, usl.liquidation_id) AS liquidation_id,
                   COALESCE(ia.shipment_id, al.shipment_id) AS shipment_id,
                   ia.advance_invoice_id,
                   ia.target_invoice_id,
                   ROUND(IFNULL(ia.allocated_amount,0),2) AS allocated_amount,
                   CASE
                       WHEN ia.liquidation_id IS NOT NULL THEN 'invoice_advance_allocations.liquidation_id'
                       ELSE 'invoice_advance_allocations.shipment_id'
                   END AS source_type
              FROM invoice_advance_allocations ia
              JOIN invoices ai ON ai.id = ia.advance_invoice_id AND IFNULL(ai.active,1)=1
              LEFT JOIN unique_shipment_liquidations usl ON usl.shipment_id = ia.shipment_id
              LEFT JOIN active_liquidations al ON al.liquidation_id = ia.liquidation_id
             WHERE IFNULL(ia.active,1)=1
               AND COALESCE(ia.liquidation_id, usl.liquidation_id) IS NOT NULL;

            DROP VIEW IF EXISTS v_liquidation_payment_coverage;
            CREATE VIEW v_liquidation_payment_coverage AS
            WITH active_liquidations AS (
                SELECT pl.id AS liquidation_id,
                       pl.shipment_id,
                       ROUND(IFNULL(pl.net_amount,0),2) AS net_amount
                  FROM partner_liquidations pl
                 WHERE IFNULL(pl.active,1)=1
            ),
            shipment_liquidation_counts AS (
                SELECT shipment_id,
                       COUNT(1) AS liquidation_count,
                       MIN(liquidation_id) AS single_liquidation_id
                  FROM active_liquidations
                 WHERE shipment_id IS NOT NULL
                 GROUP BY shipment_id
            ),
            unique_shipment_liquidations AS (
                SELECT shipment_id, single_liquidation_id AS liquidation_id
                  FROM shipment_liquidation_counts
                 WHERE liquidation_count = 1
            ),
            invoice_basis AS (
                SELECT vic.invoice_id,
                       vic.liquidation_id,
                       vic.shipment_id,
                       ROUND(IFNULL(al.net_amount,0),2) AS basis,
                       SUM(ROUND(IFNULL(al.net_amount,0),2)) OVER (PARTITION BY vic.invoice_id) AS basis_total,
                       COUNT(*) OVER (PARTITION BY vic.invoice_id) AS liquidation_count
                  FROM v_liquidation_invoice_coverage vic
                  JOIN active_liquidations al ON al.liquidation_id = vic.liquidation_id
                 WHERE IFNULL(vic.advance_only,0)=0
            ),
            allocation_base AS (
                SELECT a.id AS allocation_id,
                       a.payment_id,
                       a.invoice_id,
                       a.shipment_id,
                       a.liquidation_id,
                       ROUND(IFNULL(a.amount,0),2) AS amount
                  FROM client_payment_allocations a
                  JOIN payments p ON p.id = a.payment_id
                 WHERE IFNULL(a.active,1)=1
                   AND IFNULL(p.active,1)=1
            ),
            direct_allocations AS (
                SELECT COALESCE(a.liquidation_id, usl.liquidation_id) AS liquidation_id,
                       COALESCE(a.shipment_id, al.shipment_id) AS shipment_id,
                       a.payment_id,
                       a.invoice_id,
                       ROUND(IFNULL(a.amount,0),2) AS covered_amount,
                       1 AS source_priority,
                       CASE
                           WHEN a.liquidation_id IS NOT NULL THEN 'client_payment_allocations.liquidation_id'
                           ELSE 'client_payment_allocations.shipment_id'
                       END AS source_type
                  FROM allocation_base a
                  LEFT JOIN unique_shipment_liquidations usl ON usl.shipment_id = a.shipment_id
                  LEFT JOIN active_liquidations al ON al.liquidation_id = a.liquidation_id
                 WHERE a.liquidation_id IS NOT NULL
                    OR (a.shipment_id IS NOT NULL AND usl.liquidation_id IS NOT NULL)
            ),
            invoice_allocations AS (
                SELECT ib.liquidation_id,
                       ib.shipment_id,
                       a.payment_id,
                       a.invoice_id,
                       ROUND(
                           CASE
                               WHEN IFNULL(ib.basis_total,0) > 0 THEN IFNULL(a.amount,0) * IFNULL(ib.basis,0) / ib.basis_total
                               WHEN IFNULL(ib.liquidation_count,0) > 0 THEN IFNULL(a.amount,0) / ib.liquidation_count
                               ELSE IFNULL(a.amount,0)
                           END,
                           2
                       ) AS covered_amount,
                       1 AS source_priority,
                       'client_payment_allocations.invoice_id' AS source_type
                  FROM allocation_base a
                  JOIN invoice_basis ib ON ib.invoice_id = a.invoice_id
                 WHERE a.liquidation_id IS NULL
                   AND a.shipment_id IS NULL
                   AND a.invoice_id IS NOT NULL
            ),
            payments_without_allocations AS (
                SELECT p.id AS payment_id,
                       p.invoice_id,
                       ROUND(IFNULL(p.amount,0),2) AS amount
                  FROM payments p
                 WHERE IFNULL(p.active,1)=1
                   AND p.invoice_id IS NOT NULL
                   AND NOT EXISTS (
                       SELECT 1
                         FROM client_payment_allocations a
                        WHERE a.payment_id = p.id
                          AND IFNULL(a.active,1)=1
                   )
            ),
            fallback_payments AS (
                SELECT ib.liquidation_id,
                       ib.shipment_id,
                       p.payment_id,
                       p.invoice_id,
                       ROUND(
                           CASE
                               WHEN IFNULL(ib.basis_total,0) > 0 THEN IFNULL(p.amount,0) * IFNULL(ib.basis,0) / ib.basis_total
                               WHEN IFNULL(ib.liquidation_count,0) > 0 THEN IFNULL(p.amount,0) / ib.liquidation_count
                               ELSE IFNULL(p.amount,0)
                           END,
                           2
                       ) AS covered_amount,
                       3 AS source_priority,
                       'payments.invoice_id' AS source_type
                  FROM payments_without_allocations p
                  JOIN invoice_basis ib ON ib.invoice_id = p.invoice_id
            )
            SELECT liquidation_id,
                   shipment_id,
                   payment_id,
                   invoice_id,
                   covered_amount,
                   source_priority,
                   source_type
              FROM direct_allocations
             WHERE liquidation_id IS NOT NULL
               AND ABS(IFNULL(covered_amount,0)) > 0.000001
            UNION ALL
            SELECT liquidation_id,
                   shipment_id,
                   payment_id,
                   invoice_id,
                   covered_amount,
                   source_priority,
                   source_type
              FROM invoice_allocations
             WHERE liquidation_id IS NOT NULL
               AND ABS(IFNULL(covered_amount,0)) > 0.000001
            UNION ALL
            SELECT liquidation_id,
                   shipment_id,
                   payment_id,
                   invoice_id,
                   covered_amount,
                   source_priority,
                   source_type
              FROM fallback_payments
             WHERE liquidation_id IS NOT NULL
               AND ABS(IFNULL(covered_amount,0)) > 0.000001;

            DROP VIEW IF EXISTS v_liquidation_manual_review;
            CREATE VIEW v_liquidation_manual_review AS
            WITH active_liquidations AS (
                SELECT pl.id AS liquidation_id,
                       pl.shipment_id,
                       pl.invoice_id AS direct_invoice_id
                  FROM partner_liquidations pl
                 WHERE IFNULL(pl.active,1)=1
            ),
            multi_liquidation_shipments AS (
                SELECT shipment_id,
                       COUNT(1) AS liquidation_count
                  FROM active_liquidations
                 WHERE shipment_id IS NOT NULL
                 GROUP BY shipment_id
                HAVING COUNT(1) > 1
            )
            SELECT al.liquidation_id,
                   i.shipment_id,
                   'invoices' AS source_table,
                   i.id AS source_id,
                   'invoices.shipment_id is ambiguous because this shipment has multiple active liquidations' AS review_reason
              FROM invoices i
              JOIN multi_liquidation_shipments m ON m.shipment_id = i.shipment_id
              JOIN active_liquidations al ON al.shipment_id = i.shipment_id
             WHERE IFNULL(i.active,1)=1
               AND (al.direct_invoice_id IS NULL OR al.direct_invoice_id <> i.id)
               AND NOT EXISTS (
                   SELECT 1
                     FROM invoice_shipment_links isl
                    WHERE isl.invoice_id = i.id
                      AND isl.liquidation_id = al.liquidation_id
                      AND IFNULL(isl.active,1)=1
               )
            UNION ALL
            SELECT al.liquidation_id,
                   isl.shipment_id,
                   'invoice_shipment_links' AS source_table,
                   isl.id AS source_id,
                   'invoice_shipment_links.shipment_id requires explicit liquidation_id on multi-liquidation shipments' AS review_reason
              FROM invoice_shipment_links isl
              JOIN multi_liquidation_shipments m ON m.shipment_id = isl.shipment_id
              JOIN active_liquidations al ON al.shipment_id = isl.shipment_id
             WHERE IFNULL(isl.active,1)=1
               AND isl.liquidation_id IS NULL
               AND (al.direct_invoice_id IS NULL OR al.direct_invoice_id <> isl.invoice_id)
            UNION ALL
            SELECT al.liquidation_id,
                   a.shipment_id,
                   'client_payment_allocations' AS source_table,
                   a.id AS source_id,
                   'client_payment_allocations.shipment_id requires explicit liquidation_id on multi-liquidation shipments' AS review_reason
              FROM client_payment_allocations a
              JOIN multi_liquidation_shipments m ON m.shipment_id = a.shipment_id
              JOIN active_liquidations al ON al.shipment_id = a.shipment_id
             WHERE IFNULL(a.active,1)=1
               AND a.liquidation_id IS NULL
               AND a.shipment_id IS NOT NULL
            UNION ALL
            SELECT al.liquidation_id,
                   ia.shipment_id,
                   'invoice_advance_allocations' AS source_table,
                   ia.id AS source_id,
                   'invoice_advance_allocations.shipment_id requires explicit liquidation_id on multi-liquidation shipments' AS review_reason
              FROM invoice_advance_allocations ia
              JOIN multi_liquidation_shipments m ON m.shipment_id = ia.shipment_id
              JOIN active_liquidations al ON al.shipment_id = ia.shipment_id
             WHERE IFNULL(ia.active,1)=1
               AND ia.liquidation_id IS NULL
               AND ia.shipment_id IS NOT NULL;
            """
        )

    def _ensure_liquidation_coverage_schema(self) -> None:
        try:
            self.executescript(
                """
                CREATE TABLE IF NOT EXISTS invoice_advance_allocations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    advance_invoice_id INTEGER NOT NULL,
                    target_invoice_id INTEGER,
                    shipment_id INTEGER,
                    liquidation_id INTEGER,
                    advance_invoice_no TEXT,
                    target_invoice_no TEXT,
                    trailer_no TEXT,
                    client_final TEXT,
                    allocated_amount REAL DEFAULT 0,
                    target_initial_amount REAL DEFAULT 0,
                    target_remaining_amount REAL DEFAULT 0,
                    source_file TEXT,
                    created_at TEXT,
                    active INTEGER DEFAULT 1
                );
                CREATE INDEX IF NOT EXISTS idx_invoice_adv_alloc_adv ON invoice_advance_allocations(advance_invoice_id);
                CREATE INDEX IF NOT EXISTS idx_invoice_adv_alloc_target ON invoice_advance_allocations(target_invoice_id);
                CREATE INDEX IF NOT EXISTS idx_invoice_adv_alloc_ship ON invoice_advance_allocations(shipment_id);
                CREATE INDEX IF NOT EXISTS idx_invoice_adv_alloc_liq ON invoice_advance_allocations(liquidation_id);
                """
            )
        except Exception as e:
            log_exception('ensure invoice_advance_allocations schema', e)
        self._ensure_column("invoice_shipment_links", "liquidation_id", "liquidation_id INTEGER")
        self._ensure_column("client_payment_allocations", "liquidation_id", "liquidation_id INTEGER")
        self._ensure_column("invoice_advance_allocations", "liquidation_id", "liquidation_id INTEGER")
        for sql in (
            "CREATE INDEX IF NOT EXISTS idx_invoice_ship_link_liq ON invoice_shipment_links(liquidation_id)",
            "CREATE INDEX IF NOT EXISTS idx_client_pay_alloc_liq ON client_payment_allocations(liquidation_id)",
            "CREATE INDEX IF NOT EXISTS idx_invoice_adv_alloc_liq ON invoice_advance_allocations(liquidation_id)",
        ):
            try:
                self.exec(sql)
            except Exception as e:
                log_exception(sql, e)
        for table in ("invoice_shipment_links", "client_payment_allocations", "invoice_advance_allocations"):
            try:
                self._backfill_liquidation_links_by_shipment(table)
            except Exception as e:
                log_exception(f'backfill liquidation_id for {table}', e)
        try:
            self._refresh_liquidation_coverage_views()
        except Exception as e:
            log_exception('refresh liquidation coverage views', e)

    # -------------------------
    # Settings (required by ui.py)
    # -------------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        try:
            r = self.one("SELECT value FROM settings WHERE key=?", (key,))
            return r["value"] if r and r["value"] is not None else default
        except Exception:
            return default

    def set_setting(self, key: str, value: Any) -> None:
        v = "" if value is None else str(value)
        self.exec(
            "INSERT INTO settings(key,value,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, v, now_iso()),
        )

    def default_storage_paths(self) -> Dict[str, str]:
        base = os.path.join(self.user_data_dir, "storage")
        return {
            "archive_root": os.path.join(base, "Archives"),
            "export_root": os.path.join(base, "Exports"),
            "backup_root": os.path.join(base, "Backups"),
        }

    def ensure_storage_settings(self) -> Dict[str, str]:
        """Keep managed storage inside the current user's AppData only.

        Imported DBs can carry absolute paths from another machine/user profile
        (for example C:\\Users\\Name\\AppData\\...). Reusing those paths causes
        update/import failures on a fresh machine. We therefore always
        canonicalize storage roots to the local AppData-managed directories.
        """
        defaults = self.default_storage_paths()
        resolved: Dict[str, str] = {}
        legacy_aliases = {
            "archive_dir": "archive_root",
            "exports_dir": "export_root",
            "backup_dir": "backup_root",
        }
        storage_base = os.path.join(self.user_data_dir, "storage")
        os.makedirs(storage_base, exist_ok=True)

        for canonical, current in defaults.items():
            os.makedirs(current, exist_ok=True)
            resolved[canonical] = current
            if os.path.normcase(os.path.normpath(str(self.get_setting(canonical, "") or ""))) != os.path.normcase(os.path.normpath(current)):
                self.set_setting(canonical, current)

        for alias, canonical in legacy_aliases.items():
            current = resolved[canonical]
            if os.path.normcase(os.path.normpath(str(self.get_setting(alias, "") or ""))) != os.path.normcase(os.path.normpath(current)):
                self.set_setting(alias, current)

        if os.path.normcase(os.path.normpath(str(self.get_setting("storage_root", "") or ""))) != os.path.normcase(os.path.normpath(storage_base)):
            self.set_setting("storage_root", storage_base)

        return resolved

    def storage_root(self, key: str) -> str:
        return self.ensure_storage_settings()[key]

    def attachment_archive_path(self, entity_type: str, entity_id: int, filename: str) -> str:
        return os.path.join(self.storage_root("archive_root"), str(entity_type), str(int(entity_id)), filename)

    def materialize_attachment_storage(self, archive_dir: str | None = None, *, copy_missing: bool = True) -> Dict[str, int]:
        archive_dir = archive_dir or self.storage_root("archive_root")
        os.makedirs(archive_dir, exist_ok=True)

        copied = 0
        updated = 0
        rows = self.q(
            """SELECT id, entity_type, entity_id, filename, path
                   FROM attachments
                  WHERE IFNULL(active,1)=1 AND IFNULL(filename,'')<>''"""
        )
        for row in rows:
            target = os.path.join(archive_dir, str(row["entity_type"]), str(int(row["entity_id"])), str(row["filename"]))
            stored = str(row["path"] or "")
            source = self.to_abs_path(stored)
            target_exists = os.path.exists(target)

            if not target_exists and copy_missing and source and os.path.exists(source):
                os.makedirs(os.path.dirname(target), exist_ok=True)
                if os.path.abspath(source) != os.path.abspath(target):
                    shutil.copy2(source, target)
                target_exists = True
                copied += 1

            if not target_exists:
                continue

            if os.path.normcase(os.path.normpath(stored)) != os.path.normcase(os.path.normpath(target)):
                self.cur.execute("UPDATE attachments SET path=? WHERE id=?", (target, int(row["id"])))
                updated += 1

        if copied or updated:
            self.conn.commit()

        return {"copied": copied, "updated": updated}

    def archive_attachment_file(self, entity_type: str, entity_id: int, src_path: str, doc_type: str = "GENERIC") -> int:
        if not src_path or not os.path.exists(src_path):
            raise FileNotFoundError(f"Attachment file not found: {src_path}")

        entity_type = str(entity_type)
        entity_id = int(entity_id)
        doc_type = str(doc_type or "GENERIC")
        archive_root = self.storage_root("archive_root")
        dest_dir = os.path.join(archive_root, entity_type, str(entity_id))
        os.makedirs(dest_dir, exist_ok=True)

        filename = os.path.basename(src_path)
        dest = os.path.join(dest_dir, filename)
        base, ext = os.path.splitext(filename)
        one_per_type = entity_type == "shipment"

        # Write the new file completely under a temporary name first: the document
        # being replaced stays usable until the copy has succeeded.
        staged = os.path.join(dest_dir, f"~{os.getpid()}_{datetime.now().strftime('%H%M%S%f')}.part")
        try:
            shutil.copy2(src_path, staged)
            with self.transaction():
                if one_per_type:
                    for attach_id, _dtype, _fn, _path, _created in self.list_attachments(entity_type, entity_id, doc_type=doc_type):
                        self.delete_attachment(int(attach_id))
                # Scanners often give different documents the same name: never write
                # over a file that another active attachment still points to.
                in_use = {
                    os.path.normcase(str(row[2] or ""))
                    for row in self.list_attachments(entity_type, entity_id)
                }
                k = 1
                while os.path.normcase(os.path.basename(dest)) in in_use or (not one_per_type and os.path.exists(dest)):
                    dest = os.path.join(dest_dir, f"{base}_{k}{ext}")
                    k += 1
                attachment_id = self.add_attachment(entity_type, entity_id, os.path.basename(dest), dest, doc_type=doc_type)
                os.replace(staged, dest)
            return attachment_id
        finally:
            if os.path.exists(staged):
                try:
                    os.remove(staged)
                except OSError as e:
                    log_exception(f"Could not remove temporary attachment copy: {staged}", e)

    # -------------------------
    # Seed helpers (Référentiels CMR)
    # -------------------------
    def seed_cmr_refdata(self, sql_path: Optional[str] = None) -> None:
        """Importe des données de référence (villes/clients/fournisseurs/transporteurs)
        depuis un fichier SQL.

        - Par défaut, cherche `seed_cmr_refdata.sql` à la racine du projet.
        - Enregistre un flag dans `settings` (cmr_refdata_seeded=1).
        """
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # project root
        self.base_dir = base_dir
        if not sql_path:
            sql_path = os.path.join(base_dir, "seed_cmr_refdata.sql")

        if not os.path.exists(sql_path):
            raise FileNotFoundError(f"Fichier introuvable: {sql_path}")

        with open(sql_path, "r", encoding="utf-8") as f:
            script = f.read()
        self.executescript(script)
        self.set_setting("cmr_refdata_seeded", "1")

    
    def to_rel_path(self, path: str) -> str:
        """Store portable relative paths when the file is under the project folder."""
        if not path:
            return path
        try:
            ap = os.path.abspath(path)
            base = os.path.abspath(self.base_dir)
            if ap.startswith(base + os.sep) or ap == base:
                return os.path.relpath(ap, base)
        except Exception:
            pass
        return path

    def to_abs_path(self, path: str) -> str:
        """Return an absolute usable path.

        Older DB rows may contain absolute paths pointing to a previous storage root
        (e.g. P:\\storage\\Archives\\...). Newer versions store files under
        %APPDATA%\\Oudex\\storage\\... for new installs, or the legacy
        per-user folder for upgraded installs.

        Backward compatibility: if the stored absolute path doesn't exist, try to
        resolve it to the current configured roots WITHOUT modifying the DB.
        """

        if not path:
            return path

        try:
            # 1) Absolute path
            if os.path.isabs(path):
                if os.path.exists(path):
                    return path

                # 2) Legacy absolute path mapping -> current configured roots
                try:
                    defaults = self.default_storage_paths()
                    cur_archive = self.get_setting("archive_root", defaults["archive_root"])
                    cur_export = self.get_setting("export_root", defaults["export_root"])
                    cur_backup = self.get_setting("backup_root", defaults["backup_root"])
                except Exception:
                    cur_archive = cur_export = cur_backup = None

                p_norm = path.replace("/", "\\")
                p_low = p_norm.lower()

                def _map_after(marker: str, new_root: str | None) -> str | None:
                    if not new_root:
                        return None
                    idx = p_low.find(marker.lower())
                    if idx < 0:
                        return None
                    tail = p_norm[idx + len(marker):].lstrip("\\/")
                    candidate = os.path.join(new_root, tail)
                    return candidate if os.path.exists(candidate) else None

                for marker, new_root in (
                    ("\\storage\\Archives\\", cur_archive),
                    ("\\storage\\Exports\\", cur_export),
                    ("\\storage\\Backups\\", cur_backup),
                    ("\\archive\\", cur_archive),
                    ("\\exports\\", cur_export),
                    ("\\backups\\", cur_backup),
                ):
                    cand = _map_after(marker, new_root)
                    if cand:
                        return cand

                return path

            # 3) Relative path
            return os.path.abspath(os.path.join(self.base_dir, path))

        except Exception:
            return path

    # -------------------------
    # Generic reference data
    # -------------------------
    def ref_labels(self, category: str) -> List[str]:
        """Return active labels for a category."""
        return [r["label"] for r in self.q(
            "SELECT label FROM reference_data WHERE category=? AND active=1 ORDER BY label",
            (category,),
        )]

    def ref_add(self, category: str, label: str) -> int:
        label = (label or "").strip()
        if not label:
            return 0
        try:
            return self.exec(
                "INSERT OR IGNORE INTO reference_data(category,label,created_at,active) VALUES(?,?,?,1)",
                (category, label, now_iso()),
            )
        except Exception:
            # fallback: if UNIQUE conflict, ignore
            return 0

    def ref_delete(self, ref_id: int) -> None:
        self.exec("UPDATE reference_data SET active=0 WHERE id=?", (int(ref_id),))

    # -------------------------
    # Attachments (required by ui.py)
    # rows returned as tuples: (id, filename, path, created_at)
    # -------------------------
    def add_attachment(self, entity_type: str, entity_id: int, filename: str, path: str, doc_type: str = "GENERIC") -> int:
        return self.exec(
            """INSERT INTO attachments(entity_type, entity_id, doc_type, filename, path, created_at, active)
               VALUES(?,?,?,?,?,?,1)""",
            (entity_type, int(entity_id), str(doc_type or "GENERIC"), filename, self.to_rel_path(path), now_iso()),
        )

    # -------------------------
    # Company assets (logo)
    # -------------------------
    def set_company_logo(self, company_id: int, src_path: str) -> str:
        """Keep a PNG copy of a picture as the company's logo. Returns the path of the copy."""
        from PIL import Image, ImageOps

        company_id = int(company_id)
        dest_dir = os.path.join(self.storage_root("archive_root"), "company", str(company_id))
        os.makedirs(dest_dir, exist_ok=True)
        dest_abs = os.path.join(dest_dir, "logo.png")
        staged = dest_abs + ".tmp"
        try:
            with Image.open(src_path, formats=("PNG", "JPEG", "BMP", "GIF", "WEBP", "TIFF")) as source:
                picture = ImageOps.exif_transpose(source).convert("RGBA")
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise ValueError(f"Image illisible : {os.path.basename(src_path)}") from exc
        picture.thumbnail((1600, 1600))
        picture.save(staged, format="PNG")
        self._replace_file(staged, dest_abs)
        self.exec("UPDATE companies SET logo_path=?, updated_at=? WHERE id=?", (self.to_rel_path(dest_abs), now_iso(), company_id))
        return dest_abs

    def clear_company_logo(self, company_id: int) -> None:
        path = self.company_logo_abs(company_id)
        self.exec("UPDATE companies SET logo_path=NULL, updated_at=? WHERE id=?", (now_iso(), int(company_id)))
        if path and os.path.exists(path):
            os.remove(path)

    def company_logo_abs(self, company_id: int) -> str:
        row = self.one("SELECT logo_path FROM companies WHERE id=?", (int(company_id),))
        if not row:
            return ""
        logo = row["logo_path"]
        return self.to_abs_path(logo) if logo else ""

    def list_attachments(self, entity_type: str, entity_id: int, doc_type: str | None = None) -> List[Tuple[int, str, str, str, str]]:
        sql = """SELECT id, doc_type, filename, path, created_at
                 FROM attachments
                 WHERE entity_type=? AND entity_id=? AND IFNULL(active,1)=1"""
        params: list = [entity_type, int(entity_id)]
        if doc_type:
            sql += " AND doc_type=?"
            params.append(str(doc_type))
        sql += " ORDER BY id DESC"
        rows = self.q(sql, tuple(params))
        return [(int(r["id"]), r["doc_type"], r["filename"], self.to_abs_path(r["path"]), r["created_at"]) for r in rows]

    def delete_attachment(self, attach_id: int) -> None:
        self.exec("UPDATE attachments SET active=0 WHERE id=?", (int(attach_id),))

    # -------------------------
    # Business helpers used by ui.py
    # -------------------------
    def get_shipment_trailer_no(self, shipment_id: int | None) -> str:
        if not shipment_id:
            return ""
        row = self.one("SELECT IFNULL(trailer_no,'') AS trailer_no FROM shipments WHERE id=?", (int(shipment_id),))
        return str(row['trailer_no'] or "").strip() if row else ""

    def get_shipment_invoice_qty(self, shipment_id: int | None) -> float:
        """Invoice quantity source = shipment net weight (arrival_weight)."""
        if not shipment_id:
            return 0.0
        row = self.one("SELECT IFNULL(arrival_weight,0) AS qty FROM shipments WHERE id=?", (int(shipment_id),))
        if not row:
            return 0.0
        try:
            return float(row['qty'] or 0)
        except Exception:
            return 0.0

    def get_liquidation_manual_fee_total(self, liquidation_id: int | None) -> float:
        if not liquidation_id:
            return 0.0
        try:
            cols = self.table_columns('partner_liquidations')
        except Exception:
            cols = []
        if 'manual_fees' in cols:
            row = self.one("SELECT manual_fees FROM partner_liquidations WHERE id=?", (int(liquidation_id),))
            try:
                if row is not None:
                    return float((row['manual_fees'] if 'manual_fees' in row.keys() else 0) or 0)
            except Exception:
                pass
        row = self.one(
            "SELECT IFNULL(SUM(amount),0) AS total FROM partner_liquidation_fee_lines WHERE liquidation_id=? AND IFNULL(active,1)=1",
            (int(liquidation_id),),
        )
        try:
            return float((row['total'] if row else 0) or 0)
        except Exception:
            return 0.0

    def get_liquidation_other_manual_fee_total(self, liquidation_id: int | None) -> float:
        if not liquidation_id:
            return 0.0
        try:
            cols = self.table_columns('partner_liquidations')
        except Exception:
            cols = []
        if 'other_manual_fees' not in cols:
            return 0.0
        row = self.one("SELECT other_manual_fees FROM partner_liquidations WHERE id=?", (int(liquidation_id),))
        try:
            if row is not None:
                return float((row['other_manual_fees'] if 'other_manual_fees' in row.keys() else 0) or 0)
        except Exception:
            pass
        return 0.0

    def get_customs_total_for_trailer(self, trailer_no: str | None, company_id: int | None = None) -> float:
        norm = normalize_trailer_no(trailer_no)
        if not norm:
            return 0.0
        total = 0.0
        params: list[Any] = []
        company_filter = ""
        if company_id:
            company_filter = " AND company_id=?"
            params.append(int(company_id))
        for row in self.q(
            "SELECT IFNULL(trailer_no,'') AS trailer_no, IFNULL(amount,0) AS amount "
            "FROM customs_clearances WHERE IFNULL(active,1)=1" + company_filter,
            tuple(params),
        ):
            if normalize_trailer_no(row['trailer_no']) == norm:
                try:
                    total += float(row['amount'] or 0)
                except Exception:
                    pass
        return float(total)

    @staticmethod
    def _parse_ymd(value: Any) -> date | None:
        text = "" if value is None else str(value).strip()
        if not text:
            return None
        try:
            return date.fromisoformat(text[:10])
        except Exception:
            return None

    def resolve_customs_shipment_id(
        self,
        company_id: int | None,
        trailer_no: str | None,
        customs_date: str | None = None,
        client_id: int | None = None,
    ) -> int | None:
        """Resolve a customs row to the most plausible shipment.

        Trailer/remorque alone is not unique.  The stable match is the shipment
        row; for legacy customs rows that do not yet carry shipment_id, use the
        same company + normalized trailer and pick the shipment closest before
        the customs invoice date.  Client is only a tie-breaker because customs
        rows can be entered with a transit/client label that is not the final
        client used by the liquidation.
        """
        norm = normalize_trailer_no(trailer_no)
        if not company_id or not norm:
            return None
        ref_date = self._parse_ymd(customs_date)
        candidates = []
        for row in self.q(
            """
            SELECT id, company_id, client_id, partner_id, trailer_no, date, received_at
              FROM shipments
             WHERE IFNULL(active,1)=1
               AND company_id=?
            """,
            (int(company_id),),
        ):
            if normalize_trailer_no(row['trailer_no']) != norm:
                continue
            shipment_date = self._parse_ymd(row['date']) or self._parse_ymd(row['received_at'])
            if ref_date and shipment_date:
                delta = (ref_date - shipment_date).days
                date_score = delta if delta >= 0 else 10000 + abs(delta)
            else:
                date_score = 5000
            client_score = 1
            try:
                wanted_client = int(client_id or 0)
                if wanted_client and wanted_client in (int(row['client_id'] or 0), int(row['partner_id'] or 0)):
                    client_score = 0
            except Exception:
                pass
            candidates.append((date_score, client_score, int(row['id'])))
        if not candidates:
            return None
        candidates.sort()
        return int(candidates[0][2])

    def _customs_clearances_has_shipment_id(self) -> bool:
        try:
            return any(str(r['name']) == 'shipment_id' for r in self.q("PRAGMA table_info(customs_clearances)"))
        except Exception:
            return False

    def get_customs_total_for_shipment(self, shipment_id: int | None) -> float:
        """Return customs total for one shipment, never for trailer_no alone."""
        if not shipment_id:
            return 0.0
        sid = int(shipment_id)
        if self._customs_clearances_has_shipment_id():
            linked = self.q(
                """
                SELECT ROUND(IFNULL(SUM(amount),0),2) AS total
                  FROM customs_clearances
                 WHERE IFNULL(active,1)=1
                   AND shipment_id=?
                """,
                (sid,),
            )
            total = float((linked[0]['total'] if linked else 0) or 0)
            if total > 0:
                return total
        shipment = self.one(
            "SELECT company_id, client_id, trailer_no, date FROM shipments WHERE id=?",
            (sid,),
        )
        if not shipment:
            return 0.0
        total = 0.0
        for row in self.q(
            """
            SELECT id, company_id, client_id, trailer_no, invoice_date, date, amount
              FROM customs_clearances
             WHERE IFNULL(active,1)=1
               AND company_id=?
            """,
            (int(shipment['company_id'] or 0),),
        ):
            if normalize_trailer_no(row['trailer_no']) != normalize_trailer_no(shipment['trailer_no']):
                continue
            resolved = self.resolve_customs_shipment_id(
                row['company_id'],
                row['trailer_no'],
                row['invoice_date'] or row['date'],
                row['client_id'],
            )
            if resolved == sid:
                total += float(row['amount'] or 0)
        return round(total, 2)

    def get_customs_total_for_liquidation(self, liquidation_id: int | None) -> float:
        """Return the full customs amount linked to this liquidation's shipment.

        Business rule: dedouanement is never split between liquidations.  The
        customs invoice belongs to the shipment as a whole, so every
        liquidation that needs the imported customs amount sees the full linked
        customs total.  Trailer/remorque text remains display-only.
        """
        if not liquidation_id:
            return 0.0
        lid = int(liquidation_id)
        row = self.one("SELECT shipment_id FROM partner_liquidations WHERE id=?", (lid,))
        if not row or not row['shipment_id']:
            return 0.0
        return round(self.get_customs_total_for_shipment(int(row['shipment_id'])), 2)

    def backfill_customs_shipment_ids(self) -> None:
        if not self._customs_clearances_has_shipment_id():
            return
        rows = self.q(
            """
            SELECT id, company_id, client_id, trailer_no, invoice_date, date
              FROM customs_clearances
             WHERE IFNULL(active,1)=1
               AND shipment_id IS NULL
            """
        )
        for row in rows:
            sid = self.resolve_customs_shipment_id(
                row['company_id'],
                row['trailer_no'],
                row['invoice_date'] or row['date'],
                row['client_id'],
            )
            if sid:
                self.exec(
                    "UPDATE customs_clearances SET shipment_id=?, updated_at=? WHERE id=?",
                    (int(sid), now_iso(), int(row['id'])),
                )

    def compute_liquidation_amounts(
        self,
        gross_sales: float | int | None,
        commission_rate: float | int | None = None,
        manual_fees: float | int | None = None,
        customs_amount: float | int | None = None,
        tva_amount: float | int | None = None,
        commercial_discount_rate: float | int | None = None,
        tva_add_amount: float | int | None = None,
        other_manual_fees: float | int | None = None,
    ) -> dict[str, float]:
        """Canonical liquidation math used by all UIs.

        Business rule confirmed by the user:
        1) Commercial discount is taken from gross sales.
        2) Manual liquidation fees are deducted before the partner commission.
        3) TVA is always treated as a recoverable amount and is added to the
           montant liquidation before applying the partner commission.
        4) Partner commission is computed on the montant liquidation.
        5) Customs / dédouanement is deducted after commission.
        6) The other_manual_fees column is now a rapprochement adjustment:
           it is added only to the final Net a facturer and does not affect
           liquidation base, commission or customs.
        7) The legacy tva_add_amount field is kept only for backward database
           compatibility and remains ignored in calculations.
        """
        try:
            gross = float(gross_sales or 0)
        except Exception:
            gross = 0.0
        try:
            rate = float(commission_rate if commission_rate is not None else LIQUIDATION_PARTNER_COMMISSION_RATE)
        except Exception:
            rate = LIQUIDATION_PARTNER_COMMISSION_RATE
        try:
            discount_rate = float(commercial_discount_rate if commercial_discount_rate is not None else LIQUIDATION_COMMERCIAL_DISCOUNT_RATE)
        except Exception:
            discount_rate = LIQUIDATION_COMMERCIAL_DISCOUNT_RATE
        try:
            liq_fees = float(manual_fees or 0)
        except Exception:
            liq_fees = 0.0
        try:
            other_liq_fees = float(other_manual_fees or 0)
        except Exception:
            other_liq_fees = 0.0
        try:
            customs = float(customs_amount or 0)
        except Exception:
            customs = 0.0
        try:
            tva = float(tva_amount or 0)
        except Exception:
            tva = 0.0
        # Legacy field kept only for backward database compatibility.
        tva_add = 0.0

        remise = round(gross * (discount_rate / 100.0), 2)
        # TVA récupérable belongs to the liquidation commercial base, then the
        # partner commission is applied on that resulting amount.
        base_sale = round(gross - remise - liq_fees + tva, 2)
        net_document = base_sale
        commission = round(net_document * (rate / 100.0), 2)
        other_fees = round(liq_fees + customs, 2)
        net = round(net_document - commission - customs + other_liq_fees, 2)
        return {
            'gross_sales': round(gross, 2),
            'commercial_discount_rate': round(discount_rate, 4),
            'commercial_discount_amount': remise,
            'base_sale': base_sale,
            # Display/business alias: “Montant liquidation” equals the commercial
            # amount before the 3% commission and customs deduction.
            'montant_liquidation': net_document,
            'commission_rate': round(rate, 4),
            'commission_amount': commission,
            'manual_fee_amount': round(liq_fees, 2),
            'other_manual_fee_amount': round(other_liq_fees, 2),
            'customs_amount': round(customs, 2),
            'other_fees': other_fees,
            'tva_amount': round(tva, 2),
            'tva_add_amount': round(tva_add, 2),
            'net_document_amount': net_document,
            'net_amount': net,
        }

    def liquidation_financial_snapshot(self, liquidation_id: int) -> dict[str, float]:
        row = self.one(
            "SELECT shipment_id, gross_sales, commercial_discount_rate, commission_rate, manual_fees, other_manual_fees, tva_amount, tva_add_amount FROM partner_liquidations WHERE id=?",
            (int(liquidation_id),),
        )
        if not row:
            return self.compute_liquidation_amounts(0)
        trailer_no = self.get_shipment_trailer_no(row['shipment_id'])
        manual_fees = self.get_liquidation_manual_fee_total(int(liquidation_id))
        other_manual_fees = self.get_liquidation_other_manual_fee_total(int(liquidation_id))
        # Customs is resolved from shipment_id/liquidation_id. Trailer/remorque
        # is only a display value and can repeat across companies or clients.
        customs_amount = self.get_customs_total_for_liquidation(int(liquidation_id))
        snap = self.compute_liquidation_amounts(
            row['gross_sales'],
            row['commission_rate'],
            manual_fees,
            customs_amount,
            row['tva_amount'],
            row['commercial_discount_rate'],
            row['tva_add_amount'],
            other_manual_fees=other_manual_fees,
        )
        snap['trailer_no'] = trailer_no
        snap['invoice_qty'] = self.get_shipment_invoice_qty(row['shipment_id'])
        return snap

    def recompute_liquidation(self, liquidation_id: int) -> dict[str, float]:
        snap = self.liquidation_financial_snapshot(int(liquidation_id))
        self.exec(
            "UPDATE partner_liquidations SET commission_rate=?, commission_amount=?, other_fees=?, net_amount=?, updated_at=? WHERE id=?",
            (
                float(snap['commission_rate']),
                float(snap['commission_amount']),
                float(snap['other_fees']),
                float(snap['net_amount']),
                now_iso(),
                int(liquidation_id),
            ),
        )
        return snap

    def recompute_liquidation_for_shipment(self, shipment_id: int | None) -> None:
        if not shipment_id:
            return
        rows = self.q(
            "SELECT id FROM partner_liquidations WHERE shipment_id=? AND IFNULL(active,1)=1",
            (int(shipment_id),),
        )
        for row in rows:
            try:
                self.recompute_liquidation(int(row['id']))
            except Exception as e:
                log_exception(f'recompute_liquidation_for_shipment({shipment_id})', e)

    def recompute_liquidations_for_trailer(self, trailer_no: str | None, company_id: int | None = None) -> None:
        norm = normalize_trailer_no(trailer_no)
        if not norm:
            return
        params: list[Any] = []
        company_filter = ""
        if company_id:
            company_filter = " AND s.company_id=?"
            params.append(int(company_id))
        rows = self.q(
            "SELECT pl.id, IFNULL(s.trailer_no,'') AS trailer_no "
            "FROM partner_liquidations pl "
            "LEFT JOIN shipments s ON s.id=pl.shipment_id "
            "WHERE IFNULL(pl.active,1)=1" + company_filter,
            tuple(params),
        )
        for row in rows:
            if normalize_trailer_no(row['trailer_no']) != norm:
                continue
            try:
                self.recompute_liquidation(int(row['id']))
            except Exception as e:
                log_exception(f'recompute_liquidations_for_trailer({trailer_no})', e)

    def get_invoice_due(self, invoice_id: int) -> float:
        row = self.one(
            """SELECT IFNULL(i.total_ttc,0) AS total,
                      -- Paiements directs liés à la facture. Un acompte peut aussi
                      -- nommer la facture d'avance qu'il règle, alors que sa
                      -- ventilation suit les remorques.
                      IFNULL((SELECT SUM(p.amount)
                              FROM payments p
                              WHERE p.invoice_id=i.id AND IFNULL(p.active,1)=1
                                AND (IFNULL(p.payment_kind,'INVOICE')='INVOICE'
                                     OR (p.payment_kind='ADVANCE' AND NOT EXISTS (
                                            SELECT 1 FROM client_payment_allocations x
                                             WHERE x.payment_id=p.id AND x.invoice_id IS NOT NULL
                                               AND IFNULL(x.active,1)=1)))),0) AS paid_direct,
                      -- Ventilation depuis des paiements non liés à une facture (acompte / paiement groupé)
                      IFNULL((SELECT SUM(a.amount)
                              FROM client_payment_allocations a
                              JOIN payments p2 ON p2.id=a.payment_id
                              WHERE a.invoice_id=i.id AND IFNULL(a.active,1)=1 AND IFNULL(p2.active,1)=1),0) AS paid_alloc
               FROM invoices i
               WHERE i.id=?""",
            (int(invoice_id),),
        )
        if not row:
            return 0.0
        paid = float(row["paid_direct"] or 0) + float(row["paid_alloc"] or 0)
        due = float(row["total"] or 0) - paid
        return 0.0 if due < 0 else due

    def get_supplier_invoice_due(self, supplier_invoice_id: int) -> float:
        row = self.one(
            """SELECT IFNULL(si.total,0) AS total,
                      IFNULL((SELECT SUM(amount) FROM supplier_invoice_payments sp
                               WHERE sp.supplier_invoice_id=si.id AND IFNULL(sp.active,1)=1),0) AS paid
               FROM supplier_invoices si
               WHERE si.id=?""",
            (int(supplier_invoice_id),),
        )
        if not row:
            return 0.0
        due = float(row["total"] or 0) - float(row["paid"] or 0)
        return 0.0 if due < 0 else due

    def apply_supplier_invoice_payment(
        self,
        supplier_invoice_id: int,
        pay_date: str,
        amount: float,
        currency_id: Optional[int],
        method: str = "",
        bank_ref: str = "",
        dossier_id: Optional[int] = None,
        notes: str = "",
    ) -> int:
        supplier_invoice_id = int(supplier_invoice_id)
        amount = float(amount or 0)
        if amount <= 0:
            raise ValueError("Montant invalide")

        due = self.get_supplier_invoice_due(supplier_invoice_id)
        # Tolérance arrondi flottant: si l'excédent est dans EPS_PAYMENT, on plafonne
        # au lieu de rejeter (évite les erreurs sur 0.005 de différence).
        excess = amount - due
        if excess > EPS_PAYMENT:
            raise ValueError("Montant dépasse le reste dû")
        if excess > 0:
            amount = due  # clamp silencieux dans la tolérance

        cur_id = int(currency_id) if currency_id else None
        invoice_cur_id = self.val("SELECT currency_id FROM supplier_invoices WHERE id=?", (supplier_invoice_id,))
        if cur_id and invoice_cur_id and int(invoice_cur_id) != cur_id:
            raise ValueError("La devise du règlement ne correspond pas à celle de la facture fournisseur")

        return self.exec(
            """INSERT INTO supplier_invoice_payments(
                    supplier_invoice_id, date, amount, currency_id, method, bank_ref, dossier_id, notes, created_at, active
               ) VALUES (?,?,?,?,?,?,?,?,?,1)""",
            (supplier_invoice_id, pay_date, amount, cur_id, method or "", bank_ref or "", dossier_id, notes or "", now_iso()),
        )

    # Aliases kept for older/newer UI
    def apply_supplier_payment(self, *args, **kwargs):
        # Historical name; current UI uses apply_supplier_invoice_payment.
        return self.apply_supplier_invoice_payment(*args, **kwargs)

    def get_supplier_invoice_due_total(self, supplier_id: int, currency_id: Optional[int] = None) -> float:
        # Convenience (not used by current ui.py but kept for compatibility)
        if currency_id is None:
            row = self.one(
                """SELECT IFNULL(SUM(IFNULL(si.total,0) - IFNULL(p.paid,0)),0) AS due
                   FROM supplier_invoices si
                   LEFT JOIN (
                       SELECT supplier_invoice_id, SUM(amount) AS paid
                       FROM supplier_invoice_payments
                       WHERE IFNULL(active,1)=1
                       GROUP BY supplier_invoice_id
                   ) p ON p.supplier_invoice_id=si.id
                   WHERE si.supplier_id=? AND IFNULL(si.active,1)=1""",
                (int(supplier_id),),
            )
        else:
            row = self.one(
                """SELECT IFNULL(SUM(IFNULL(si.total,0) - IFNULL(p.paid,0)),0) AS due
                   FROM supplier_invoices si
                   LEFT JOIN (
                       SELECT supplier_invoice_id, SUM(amount) AS paid
                       FROM supplier_invoice_payments
                       WHERE IFNULL(active,1)=1
                       GROUP BY supplier_invoice_id
                   ) p ON p.supplier_invoice_id=si.id
                   WHERE si.supplier_id=? AND si.currency_id=? AND IFNULL(si.active,1)=1""",
                (int(supplier_id), int(currency_id)),
            )
        return float(row["due"] or 0) if row else 0.0

    def upsert_debt_from_shipment(self, shipment_id: int) -> None:
        """
        Create/update a debt row from a shipment reception:
        total_amount = IFNULL(arrival_weight,0) * IFNULL(unit_price,0)

        Note (V2):
        - Cette table sert uniquement comme indicateur de contrôle dans "Dettes clients" (colonne Expéditions).
        - La devise doit suivre la devise de l'expédition (shipments.currency_id) ou, à défaut, celle de la facture liée.
        """
        s = self.one(
            """SELECT id,
                      COALESCE(partner_id, client_id) AS client_id,
                      company_id,
                      currency_id,
                      arrival_weight,
                      unit_price
               FROM shipments
               WHERE id=? AND IFNULL(active,1)=1""",
            (int(shipment_id),),
        )
        if not s:
            return

        total = float(s["arrival_weight"] or 0) * float(s["unit_price"] or 0)

        # Currency: shipment.currency_id -> invoice.currency_id -> first active currency
        cur_id = None
        try:
            cur_id = int(s["currency_id"]) if s.get("currency_id") else None
        except Exception:
            try:
                cur_id = int(s["currency_id"]) if s["currency_id"] else None
            except Exception:
                cur_id = None
        if not cur_id:
            try:
                cur_id = self.val(
                    """SELECT currency_id FROM invoices
                       WHERE shipment_id=? AND IFNULL(active,1)=1
                       ORDER BY id DESC LIMIT 1""",
                    (int(shipment_id),),
                )
            except Exception:
                cur_id = None
        if not cur_id:
            cur_id = self.val("SELECT id FROM currencies WHERE active=1 ORDER BY id LIMIT 1") or 1

        d = self.one("SELECT id, IFNULL(paid,0) AS paid FROM debts WHERE shipment_id=?", (int(shipment_id),))
        if d:
            paid = float(d["paid"] or 0)
            due = total - paid
            if due < 0:
                due = 0.0
            self.exec(
                """UPDATE debts
                   SET currency_id=?, total=?, total_amount=?, due=?, updated_at=?
                   WHERE id=?""",
                (int(cur_id), total, total, due, now_iso(), int(d["id"])),
            )
        else:
            self.exec(
                """INSERT INTO debts (shipment_id, client_id, company_id, currency_id,
                                     total, total_amount, paid, due, created_at, updated_at, active)
                   VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, 1)""",
                (int(shipment_id), s["client_id"], s["company_id"], int(cur_id), total, total, total, now_iso(), now_iso()),
            )

    # ------------------------------------------------------------------
    # Dettes transporteurs / chauffeurs (1 ligne par expédition)
    # ------------------------------------------------------------------
    def upsert_carrier_debt_from_shipment(self, shipment_id: int) -> None:
        """Ensure there is a carrier_debts row for a shipment.

        This is intentionally *not* linked to suppliers invoices.
        It is a lightweight operational tracker (transport cost / advances / fees).
        """
        s = self.one(
            """SELECT id, company_id, currency_id
                 FROM shipments
                WHERE id=? AND IFNULL(active,1)=1""",
            (int(shipment_id),),
        )
        if not s:
            return

        # Default currency: shipment.currency_id -> first active currency
        cur_id = None
        try:
            cur_id = int(s["currency_id"]) if s["currency_id"] else None
        except Exception:
            cur_id = None
        if not cur_id:
            cur_id = self.val("SELECT id FROM currencies WHERE active=1 ORDER BY id LIMIT 1") or 1

        d = self.one("SELECT id FROM carrier_debts WHERE shipment_id=?", (int(shipment_id),))
        if d:
            # Keep existing values; only touch timestamps + fill missing currency_id
            try:
                self.exec(
                    """UPDATE carrier_debts
                       SET currency_id=COALESCE(currency_id, ?), updated_at=?
                       WHERE id=?""",
                    (int(cur_id), now_iso(), int(d["id"])),
                )
            except Exception:
                pass
            return

        self.exec(
            """INSERT INTO carrier_debts (shipment_id, transport_cost, currency_id, transfer_fee, advance_amount, advance_amount2, closed_flag, created_at, updated_at, active)
               VALUES (?, 0, ?, 0, 0, 0, 0, ?, ?, 1)""",
            (int(shipment_id), int(cur_id), now_iso(), now_iso()),
        )

    def save_carrier_debt(
        self,
        shipment_id: int,
        transport_cost: float,
        currency_id: int | None,
        transfer_fee: float,
        advance_amount: float,
        advance_amount2: float,
        # payment 1 metadata
        advance_fee1: float = 0.0,
        advance_date1: str | None = None,
        advance_note1: str | None = None,
        # payment 2 metadata
        advance_fee2: float = 0.0,
        advance_date2: str | None = None,
        advance_note2: str | None = None,
        closed_flag: int = 0,
    ) -> None:
        """Upsert carrier debt values for a given shipment."""
        self.upsert_carrier_debt_from_shipment(int(shipment_id))
        self.exec(
            """UPDATE carrier_debts
                   SET transport_cost=?,
                       currency_id=?,
                       transfer_fee=?,
                       advance_amount=?,
                       advance_amount2=?,
                       advance_fee1=?,
                       advance_date1=?,
                       advance_note1=?,
                       advance_fee2=?,
                       advance_date2=?,
                       advance_note2=?,
                       closed_flag=?,
                       updated_at=?
                 WHERE shipment_id=?""",
            (
                float(transport_cost or 0),
                int(currency_id) if currency_id else None,
                float(transfer_fee or 0),
                float(advance_amount or 0),
                float(advance_amount2 or 0),
                float(advance_fee1 or 0),
                (advance_date1 or "") if advance_date1 is not None else "",
                (advance_note1 or "") if advance_note1 is not None else "",
                float(advance_fee2 or 0),
                (advance_date2 or "") if advance_date2 is not None else "",
                (advance_note2 or "") if advance_note2 is not None else "",
                int(closed_flag or 0),
                now_iso(),
                int(shipment_id),
            ),
        )


    def carrier_extra_payments(self, shipment_id: int) -> List[float]:
        """List of extra payments (beyond advance_amount + advance_amount2)."""
        rows = self.q(
            "SELECT amount FROM carrier_payments WHERE shipment_id=? AND IFNULL(active,1)=1 ORDER BY id",
            (int(shipment_id),),
        )
        out: List[float] = []
        for r in rows:
            try:
                out.append(float(r["amount"] or 0))
            except Exception:
                out.append(0.0)
        return out

    def replace_carrier_extra_payments(self, shipment_id: int, amounts: List[float]) -> None:
        """Replace all extra payments for a shipment (soft-delete then insert new)."""
        with self.transaction():
            self.exec("UPDATE carrier_payments SET active=0 WHERE shipment_id=?", (int(shipment_id),))
            for a in (amounts or []):
                try:
                    val = float(a or 0)
                except Exception:
                    val = 0.0
                if val <= 0:
                    continue
                self.exec(
                    "INSERT INTO carrier_payments (shipment_id, amount, created_at, active) VALUES (?, ?, ?, 1)",
                    (int(shipment_id), float(val), now_iso()),
                )

    # --- New (vNext): payments with frais/date/note ---
    def carrier_payment_details(self, shipment_id: int) -> List[Dict[str, Any]]:
        """Extra payments with metadata (beyond advance_amount + advance_amount2)."""
        rows = self.q(
            """SELECT amount,
                      IFNULL(transfer_fee,0) AS transfer_fee,
                      IFNULL(pay_date,'') AS pay_date,
                      IFNULL(note,'') AS note
                 FROM carrier_payments
                WHERE shipment_id=? AND IFNULL(active,1)=1
                ORDER BY id""",
            (int(shipment_id),),
        )
        out: List[Dict[str, Any]] = []
        for r in rows:
            # sqlite3.Row behaves like a mapping via [] but has no .get()
            try:
                amount = float(r["amount"] or 0)
            except Exception:
                amount = 0.0
            try:
                fee = float(r["transfer_fee"] or 0)
            except Exception:
                fee = 0.0
            pay_date = (r["pay_date"] or "") if ("pay_date" in r.keys()) else ""
            note = (r["note"] or "") if ("note" in r.keys()) else ""
            out.append({"amount": amount, "transfer_fee": fee, "pay_date": pay_date, "note": note})
        return out

    def replace_carrier_payment_details(self, shipment_id: int, details: List[Dict[str, Any]]) -> None:
        """Replace all extra payments (soft-delete then insert)."""
        with self.transaction():
            self.exec("UPDATE carrier_payments SET active=0 WHERE shipment_id=?", (int(shipment_id),))
            for d in (details or []):
                try:
                    amount = float((d or {}).get("amount") or 0)
                except Exception:
                    amount = 0.0
                try:
                    fee = float((d or {}).get("transfer_fee") or 0)
                except Exception:
                    fee = 0.0
                pay_date = str((d or {}).get("pay_date") or "").strip()
                note = str((d or {}).get("note") or "").strip()
                # Keep only meaningful lines
                if amount <= 0 and fee <= 0 and not pay_date and not note:
                    continue
                self.exec(
                    """INSERT INTO carrier_payments (shipment_id, amount, transfer_fee, pay_date, note, created_at, active)
                       VALUES (?, ?, ?, ?, ?, ?, 1)""",
                    (int(shipment_id), float(amount), float(fee), pay_date, note, now_iso()),
                )

    # --- New (vNext): route fees ---
    def carrier_route_fee_details(self, shipment_id: int) -> List[Dict[str, Any]]:
        rows = self.q(
            """SELECT amount,
                      IFNULL(fee_date,'') AS fee_date,
                      IFNULL(note,'') AS note
                 FROM carrier_route_fees
                WHERE shipment_id=? AND IFNULL(active,1)=1
                ORDER BY id""",
            (int(shipment_id),),
        )
        out: List[Dict[str, Any]] = []
        for r in rows:
            try:
                amount = float(r["amount"] or 0)
            except Exception:
                amount = 0.0
            fee_date = (r["fee_date"] or "") if ("fee_date" in r.keys()) else ""
            note = (r["note"] or "") if ("note" in r.keys()) else ""
            out.append({"amount": amount, "fee_date": fee_date, "note": note})
        return out

    def replace_carrier_route_fee_details(self, shipment_id: int, details: List[Dict[str, Any]]) -> None:
        with self.transaction():
            self.exec("UPDATE carrier_route_fees SET active=0 WHERE shipment_id=?", (int(shipment_id),))
            for d in (details or []):
                try:
                    amount = float((d or {}).get("amount") or 0)
                except Exception:
                    amount = 0.0
                fee_date = str((d or {}).get("fee_date") or "").strip()
                note = str((d or {}).get("note") or "").strip()
                if amount <= 0 and not fee_date and not note:
                    continue
                self.exec(
                    """INSERT INTO carrier_route_fees (shipment_id, amount, fee_date, note, created_at, active)
                       VALUES (?, ?, ?, ?, ?, 1)""",
                    (int(shipment_id), float(amount), fee_date, note, now_iso()),
                )


    def carrier_debts_rows(self, company_id: int | None = None, search_text: str = ""):
        """Rows for the Carrier Debts tab (joined + computed columns).

        Notes:
        - The first 2 payments are kept in carrier_debts.advance_amount / advance_amount2 (backward compatible).
        - Additional payments are stored in carrier_payments (normalized).
        - Payment completion is checked ONLY against transport_cost (fees excluded).
        """
        where = "WHERE IFNULL(s.active,1)=1"
        params: list[Any] = []
        if company_id:
            where += " AND s.company_id=?"
            params.append(int(company_id))

        q = (search_text or "").strip()
        if q:
            where += " AND (IFNULL(s.export_no,'') LIKE ? OR IFNULL(s.driver_name,'') LIKE ? OR IFNULL(s.driver_phone,'') LIKE ? OR IFNULL(s.trailer_no,'') LIKE ? OR IFNULL(t.name,'') LIKE ? OR IFNULL(co.name,'') LIKE ?)"
            like = f"%{q}%"
            params.extend([like, like, like, like, like, like])

        return self.q(
            f"""SELECT
                    s.id AS shipment_id,
                    IFNULL(s.export_no,'') AS export_no,
                    IFNULL(s.date,'') AS shipment_date,
                    IFNULL(co.name,'') AS company,
                    IFNULL(t.name,'') AS transporter,
                    IFNULL(s.driver_name,'') AS driver_name,
                    IFNULL(s.driver_phone,'') AS driver_phone,
                    IFNULL(s.trailer_no,'') AS trailer_no,
                    ROUND(IFNULL(cd.transport_cost,0), 2) AS transport_cost,
                    IFNULL(cur.code,'') AS currency,
                    -- total transfer fees (legacy + per-payment fees)
                    ROUND(
                        IFNULL(cd.transfer_fee,0)
                        + IFNULL(cd.advance_fee1,0)
                        + IFNULL(cd.advance_fee2,0)
                        + COALESCE((
                            SELECT SUM(IFNULL(cp.transfer_fee,0))
                              FROM carrier_payments cp
                             WHERE cp.shipment_id = s.id AND IFNULL(cp.active,1)=1
                        ),0)
                    , 2) AS transfer_fee_total,
                    -- total route fees
                    ROUND(COALESCE((
                        SELECT SUM(IFNULL(rf.amount,0))
                          FROM carrier_route_fees rf
                         WHERE rf.shipment_id=s.id AND IFNULL(rf.active,1)=1
                    ),0), 2) AS route_fee_total,
                    ROUND(IFNULL(cd.advance_amount,0), 2) AS advance_amount,
                    ROUND(IFNULL(cd.advance_amount2,0), 2) AS advance_amount2,
                    ROUND(COALESCE((
                        SELECT SUM(cp.amount)
                          FROM carrier_payments cp
                         WHERE cp.shipment_id = s.id AND IFNULL(cp.active,1)=1
                    ),0), 2) AS extra_payments,
                    ROUND(IFNULL(cd.advance_amount,0) + IFNULL(cd.advance_amount2,0) + COALESCE((
                        SELECT SUM(cp.amount)
                          FROM carrier_payments cp
                         WHERE cp.shipment_id = s.id AND IFNULL(cp.active,1)=1
                    ),0), 2) AS advances_total,
                    ROUND(IFNULL(cd.transport_cost,0) - (IFNULL(cd.advance_amount,0) + IFNULL(cd.advance_amount2,0) + COALESCE((
                        SELECT SUM(cp.amount)
                          FROM carrier_payments cp
                         WHERE cp.shipment_id = s.id AND IFNULL(cp.active,1)=1
                    ),0)), 2) AS reste,
                    -- paid_total = transport payments + transfer fees + route fees
                    ROUND(
                        (IFNULL(cd.advance_amount,0) + IFNULL(cd.advance_amount2,0) + COALESCE((
                            SELECT SUM(cp.amount)
                              FROM carrier_payments cp
                             WHERE cp.shipment_id = s.id AND IFNULL(cp.active,1)=1
                        ),0))
                        + (
                            IFNULL(cd.transfer_fee,0)
                            + IFNULL(cd.advance_fee1,0)
                            + IFNULL(cd.advance_fee2,0)
                            + COALESCE((
                                SELECT SUM(IFNULL(cp.transfer_fee,0))
                                  FROM carrier_payments cp
                                 WHERE cp.shipment_id = s.id AND IFNULL(cp.active,1)=1
                            ),0)
                        )
                        + COALESCE((
                            SELECT SUM(IFNULL(rf.amount,0))
                              FROM carrier_route_fees rf
                             WHERE rf.shipment_id=s.id AND IFNULL(rf.active,1)=1
                        ),0)
                    , 2) AS paid_total,
                    CASE
                        -- Closed by hand in the form, or transport fully paid (fees excluded)
                        WHEN IFNULL(cd.closed_flag,0)=1 THEN 'Clôturé'
                        WHEN IFNULL(cd.transport_cost,0) > 0 AND (IFNULL(cd.transport_cost,0) - (IFNULL(cd.advance_amount,0)+IFNULL(cd.advance_amount2,0)+COALESCE((
                            SELECT SUM(cp.amount)
                              FROM carrier_payments cp
                             WHERE cp.shipment_id = s.id AND IFNULL(cp.active,1)=1
                        ),0))) <= 0.000001 THEN 'Clôturé'
                        ELSE 'Ouvert'
                    END AS statut,
                    IFNULL(cd.closed_flag,0) AS closed_flag,
                    IFNULL(cd.currency_id, s.currency_id) AS currency_id
               FROM shipments s
               LEFT JOIN companies co ON co.id=s.company_id
               LEFT JOIN transporters t ON t.id=s.transporter_id
               LEFT JOIN carrier_debts cd ON cd.shipment_id=s.id AND IFNULL(cd.active,1)=1
               LEFT JOIN currencies cur ON cur.id=COALESCE(cd.currency_id, s.currency_id)
               {where}
               ORDER BY s.date ASC, s.id ASC""",
            tuple(params),
        )
    def sync_debt_control_currency(self) -> None:
        """Align debts.currency_id (rows linked to shipments) with shipments/invoices currency.

        This prevents duplicate rows per client in the "Dettes clients" dashboard when the control
        row was inserted with a default currency.
        """
        try:
            self.exec(
                """UPDATE debts
                   SET currency_id = COALESCE(
                        (SELECT s.currency_id FROM shipments s WHERE s.id=debts.shipment_id),
                        (SELECT i.currency_id FROM invoices i
                         WHERE i.shipment_id=debts.shipment_id AND IFNULL(i.active,1)=1
                         ORDER BY i.id DESC LIMIT 1),
                        debts.currency_id
                   ),
                       updated_at = COALESCE(debts.updated_at, ?)
                   WHERE debts.shipment_id IS NOT NULL AND IFNULL(debts.active,1)=1""",
                (now_iso(),),
            )
        except Exception:
            # never block app on this maintenance step
            return

    # -------------------------
    # Expédition -> Facture (auto)
    # -------------------------
    def ensure_invoice_from_shipment(
        self,
        shipment_id: int,
        update_if_exists: bool = False,
        *,
        update_client_only: bool = False,
    ) -> Optional[int]:
        """Create (and optionally update) the invoice + item line linked to a shipment.

        Rules (V2):
        - invoice_no = shipment.export_no
        - one invoice per shipment (invoices.shipment_id)
        - one main invoice_item sourced from shipment (invoice_items.from_shipment=1)
        - qty/poids_net comes from shipments.arrival_weight
        - unit_price comes from shipments.unit_price
        - total = qty * unit_price

        If required foreign keys are missing (company_id/client_id), the function returns None.

        Safety notes:
        - update_if_exists=True: updates invoice header + shipment-sourced item (may overwrite values).
        - update_client_only=True: ONLY updates invoices.client_id (and updated_at) when an invoice already exists.
          This is used when the user edits a shipment and changes its client/partner, without wanting to
          recalculate totals or overwrite invoice lines.
        """
        try:
            sh = self.one(
                """SELECT * FROM shipments
                   WHERE id=? AND IFNULL(active,1)=1""",
                (int(shipment_id),),
            )
            if not sh:
                return None

            company_id = sh.get("company_id") if hasattr(sh, "get") else sh["company_id"]
            # client: partenaire si défini, sinon client
            client_id = None
            try:
                client_id = sh["partner_id"] if ("partner_id" in sh.keys() and sh["partner_id"]) else sh["client_id"]
            except Exception:
                client_id = sh["client_id"]
            if not company_id or not client_id:
                return None

            # currency
            currency_id = None
            try:
                currency_id = sh["currency_id"] if ("currency_id" in sh.keys() and sh["currency_id"]) else None
            except Exception:
                currency_id = None
            if not currency_id:
                currency_id = self.val("SELECT id FROM currencies WHERE active=1 ORDER BY id LIMIT 1") or 1

            # status (Non Payée)
            st = self.val("SELECT id FROM invoice_statuses WHERE label=?", ("Non Payée",))
            if not st:
                st = self.exec(
                    "INSERT INTO invoice_statuses(label,created_at,active) VALUES(?,?,1)",
                    ("Non Payée", now_iso()),
                )

            inv = self.one("SELECT * FROM invoices WHERE shipment_id=? AND IFNULL(active,1)=1", (int(shipment_id),))
            export_no = (sh["export_no"] if ("export_no" in sh.keys()) else None) or ""
            inv_date = (sh["date"] if ("date" in sh.keys()) else None) or today_ymd()

            # weights & price
            qty = 0.0
            try:
                aw = sh["arrival_weight"] if ("arrival_weight" in sh.keys()) else 0
                qty = float(aw or 0)
            except Exception:
                qty = 0.0
            pu = 0.0
            try:
                up = sh["unit_price"] if ("unit_price" in sh.keys()) else 0
                pu = float(up or 0)
            except Exception:
                pu = 0.0
            total = float(qty) * float(pu)

            # V2 (final): mapping requested by the user
            # - description = Nature marchandise (shipments.commodity)
            # - marque      = shipments.brand_id
            # - unité       = Type emballage (shipments.package_type)
            desc = None
            try:
                desc = (sh["commodity"] if ("commodity" in sh.keys()) else None)
            except Exception:
                desc = None
            if not desc:
                # keep a safe default to avoid empty lines in templates
                desc = "Marchandise"

            brand_id = None
            try:
                brand_id = sh["brand_id"] if ("brand_id" in sh.keys()) else None
            except Exception:
                brand_id = None

            nowts = now_iso()

            if not inv:
                inv_id = self.exec(
                    """INSERT INTO invoices(
                           company_id, invoice_no, date, client_id, currency_id, status_id,
                           total_ht, total_ttc, linked_from_shipment, shipment_id,
                           created_at, updated_at, active
                       ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                    (int(company_id), export_no, inv_date, int(client_id), int(currency_id), int(st), total, total, 1, int(shipment_id), nowts, nowts),
                )
            else:
                inv_id = int(inv["id"])
                if update_client_only:
                    # Minimal + safe update: do not touch totals/lines (may have been adjusted manually)
                    self.exec(
                        "UPDATE invoices SET client_id=?, updated_at=? WHERE id=?",
                        (int(client_id), nowts, inv_id),
                    )
                elif update_if_exists:
                    # IMPORTANT: do NOT overwrite a user-edited invoice number.
                    # Default invoice_no is shipment.export_no, but user may change it later.
                    try:
                        cur_no = str(inv.get('invoice_no') or '').strip() if hasattr(inv, 'get') else str(inv['invoice_no'] or '').strip()
                    except Exception:
                        cur_no = ''

                    if not cur_no:
                        self.exec(
                            """UPDATE invoices SET invoice_no=?, date=?, client_id=?, currency_id=?,
                                   total_ht=?, total_ttc=?, updated_at=?
                               WHERE id=?""",
                            (export_no, inv_date, int(client_id), int(currency_id), total, total, nowts, inv_id),
                        )
                    else:
                        self.exec(
                            """UPDATE invoices SET date=?, client_id=?, currency_id=?,
                                   total_ht=?, total_ttc=?, updated_at=?
                               WHERE id=?""",
                            (inv_date, int(client_id), int(currency_id), total, total, nowts, inv_id),
                        )

            # Ensure one shipment-sourced item exists
            it = self.one(
                """SELECT id FROM invoice_items
                   WHERE invoice_id=? AND IFNULL(from_shipment,0)=1 AND shipment_id=? AND IFNULL(active,1)=1
                   ORDER BY id DESC LIMIT 1""",
                (int(inv_id), int(shipment_id)),
            )
            frigo = sh["trailer_no"] if ("trailer_no" in sh.keys()) else None
            plomb = sh["plomb"] if ("plomb" in sh.keys()) else None
            nb_colis = sh["box_count"] if ("box_count" in sh.keys()) else None
            emb = sh["package_type"] if ("package_type" in sh.keys()) else None
            poids_brut = sh["gross_weight"] if ("gross_weight" in sh.keys()) else None
            objet = sh["objet"] if ("objet" in sh.keys()) else None
            variety = sh["variety"] if ("variety" in sh.keys()) else None

            # Unit displayed in invoice item: requested to be the packaging type (Box, ...)
            unit_val = (emb or "")

            if not it:
                self.exec(
                    """INSERT INTO invoice_items(
                           invoice_id, description, unit, qty, unit_price, total, created_at, active,
                           brand_id, from_shipment, shipment_id,
                           frigo, plomb, nb_colis, emb, poids_brut, poids_net,
                           objet, variety, currency_id
                       ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        int(inv_id), desc, unit_val, float(qty), float(pu), float(total), nowts, 1,
                        brand_id, 1, int(shipment_id),
                        frigo, plomb, nb_colis, emb, poids_brut, float(qty),
                        objet, variety, int(currency_id),
                    ),
                )
            else:
                if update_if_exists:
                    self.exec(
                        """UPDATE invoice_items
                           SET description=?, unit=?, qty=?, unit_price=?, total=?,
                               brand_id=?, frigo=?, plomb=?, nb_colis=?, emb=?, poids_brut=?, poids_net=?,
                               objet=?, variety=?, currency_id=?, created_at=?
                           WHERE id=?""",
                        (
                            desc, unit_val, float(qty), float(pu), float(total),
                            brand_id, frigo, plomb, nb_colis, emb, poids_brut, float(qty),
                            objet, variety, int(currency_id), nowts, int(it["id"]),
                        ),
                    )

            return int(inv_id)
        except Exception:
            return None

    # -------------------------
    # Backups
    # -------------------------


    @contextmanager
    def _complete_zip(self, final_path: str):
        """Yield a writable ZIP that only appears at final_path once complete.

        An interrupted export (full disk, unplugged drive) must not leave behind a
        file that looks like a valid backup but misses data.
        """
        import zipfile

        partial = f"{final_path}.part"
        try:
            with zipfile.ZipFile(partial, 'w', zipfile.ZIP_DEFLATED) as z:
                yield z
            os.replace(partial, final_path)
        except BaseException:
            try:
                if os.path.exists(partial):
                    os.remove(partial)
            except OSError as e:
                log_exception(f"Could not remove incomplete archive: {partial}", e)
            raise

    def backup_db(
        self,
        backup_dir: str = None,
        *,
        dest_dir: str = None,
        archive_dir: str = None,
        include_archives: bool = True,
        archive_rel_paths: Sequence[str] | None = None,
    ) -> str:
        """Crée un fichier ZIP de sauvegarde.

        Contenu:
        - la base SQLite (fichier .db)
        - (optionnel) le dossier Archives (PDF / pièces jointes)

        Compatibilité:
        - ancien code: backup_db(backup_dir)
        - UI: backup_db(dest_dir=..., archive_dir=...)
        """
        import zipfile

        archive_dir = archive_dir or self.storage_root("archive_root")
        selected_rel_paths = [str(p).replace('/', os.sep).replace('\\', os.sep).lstrip(os.sep) for p in (archive_rel_paths or []) if str(p or '').strip()]

        if include_archives and not selected_rel_paths:
            self.materialize_attachment_storage(archive_dir, copy_missing=True)

        out_dir = dest_dir or backup_dir
        if not out_dir:
            raise TypeError("backup_db() missing required argument: 'dest_dir' or 'backup_dir'")
        os.makedirs(out_dir, exist_ok=True)

        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        zip_path = os.path.join(out_dir, f'backup_{ts}.zip')

        # commit + checkpoint WAL avant copie (évite de perdre des modifications)
        try:
            self.conn.commit()
        except Exception:
            pass
        try:
            self.cur.execute("PRAGMA wal_checkpoint(FULL)")
            self.conn.commit()
        except Exception:
            pass

        db_basename = os.path.basename(self.path)

        with self._complete_zip(zip_path) as z:
            if os.path.exists(self.path):
                z.write(self.path, arcname=db_basename)

            if include_archives and archive_dir and os.path.isdir(archive_dir):
                if selected_rel_paths:
                    seen: set[str] = set()
                    for rel in selected_rel_paths:
                        rel_norm = os.path.normpath(rel)
                        if rel_norm in seen:
                            continue
                        seen.add(rel_norm)
                        full = os.path.join(archive_dir, rel_norm)
                        if not os.path.isfile(full):
                            continue
                        z.write(full, arcname=os.path.join('archives', rel_norm), compress_type=zipfile.ZIP_STORED)
                else:
                    for root, _, files in os.walk(archive_dir):
                        for fn in files:
                            full = os.path.join(root, fn)
                            rel = os.path.relpath(full, archive_dir)
                            z.write(full, arcname=os.path.join('archives', rel))

        return zip_path

    # -------------------------
    # DataPack (1 fichier portable)
    # -------------------------

    def _build_datapack_manifest(
        self,
        *,
        includes_archives: bool,
        pack_kind: str | None = None,
        recent_days: int | None = None,
        archive_attachment_count: int | None = None,
    ) -> Dict[str, Any]:
        def _count(sql):
            try:
                r = self.one(sql)
                if not r:
                    return 0
                return int(r[0])
            except Exception:
                return 0

        version_token = self._export_version_token()
        display_version = self._export_timestamp_label()
        normalized_kind = (pack_kind or ('full' if includes_archives else 'db_only')).strip().lower()
        includes_recent = normalized_kind in {'recent', 'recent_attachments', 'attachments_recent'}

        return {
            "created_at": datetime.now().isoformat(timespec='seconds'),
            "version": version_token,
            "data_version": version_token,
            "display_version": display_version,
            "data_full_version": version_token if normalized_kind == 'full' else "",
            "data_db_only_version": version_token if normalized_kind == 'db_only' else "",
            "data_recent_attachments_version": version_token if includes_recent else "",
            "db_file": os.path.basename(self.path),
            "pack_kind": normalized_kind,
            "includes_archives": bool(includes_archives),
            "preserve_local_attachments": normalized_kind == 'db_only',
            "recent_attachment_days": int(recent_days or 0) if includes_recent else 0,
            "counts": {
                "companies": _count("SELECT COUNT(1) FROM companies WHERE active=1"),
                "clients": _count("SELECT COUNT(1) FROM clients WHERE active=1"),
                "shipments": _count("SELECT COUNT(1) FROM shipments WHERE IFNULL(active,1)=1"),
                "invoices": _count("SELECT COUNT(1) FROM invoices"),
                "payments": _count("SELECT COUNT(1) FROM payments"),
                "partner_liquidations": _count("SELECT COUNT(1) FROM partner_liquidations"),
                "attachments": _count("SELECT COUNT(1) FROM attachments"),
                "archived_attachments_in_pack": int(archive_attachment_count or 0),
            },
        }

    def _export_timestamp_label(self) -> str:
        now = datetime.now()
        return now.strftime('%d.%m.%Y - %H') + 'H' + now.strftime('%M')

    def _export_version_token(self) -> str:
        now = datetime.now()
        return now.strftime('%Y-%m-%d-%Hh%M')

    def _datapack_filename(self, *, include_archives: bool, filename_prefix: str | None = None) -> str:
        base_name = (filename_prefix or ('DB' if include_archives else 'DB Only')).strip()
        if base_name.lower().endswith('.tmpack'):
            base_name = base_name[:-7].rstrip()
        if not base_name:
            base_name = 'DB' if include_archives else 'DB Only'
        return f'{base_name} - {self._export_timestamp_label()}.tmpack'

    def export_datapack(
        self,
        *,
        dest_dir: str,
        archive_dir: str = None,
        include_archives: bool = True,
        filename_prefix: str | None = None,
    ) -> str:
        """Exporte toutes les données dans UN seul fichier (.tmpack).

        Contenu:
        - base SQLite (après checkpoint WAL)
        - archives (si include_archives=True)
        - manifest.json (compteurs + date)
        """
        import json

        archive_dir = archive_dir or self.storage_root("archive_root")
        if include_archives:
            self.materialize_attachment_storage(archive_dir, copy_missing=True)

        archive_members: list[tuple[str, str]] = []
        if include_archives and archive_dir and os.path.isdir(archive_dir):
            for root, _, files in os.walk(archive_dir):
                for fn in files:
                    full = os.path.join(root, fn)
                    rel = os.path.relpath(full, archive_dir)
                    archive_members.append((full, os.path.join('archives', rel)))

        os.makedirs(dest_dir, exist_ok=True)
        pack_path = os.path.join(dest_dir, self._datapack_filename(include_archives=include_archives, filename_prefix=filename_prefix))

        # commit + checkpoint WAL pour garantir que trade_manager.db contient tout
        try:
            self.conn.commit()
        except Exception:
            pass
        try:
            self.cur.execute("PRAGMA wal_checkpoint(FULL)")
            self.conn.commit()
        except Exception:
            pass

        manifest = self._build_datapack_manifest(
            includes_archives=include_archives,
            pack_kind='full' if include_archives else 'db_only',
            archive_attachment_count=len(archive_members),
        )

        db_basename = os.path.basename(self.path)

        with self._complete_zip(pack_path) as z:
            # db
            z.write(self.path, arcname=db_basename)
            # manifest
            z.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
            # archives
            for full, arcname in archive_members:
                z.write(full, arcname=arcname)

        return pack_path

    def export_datapack_db_only(self, *, dest_dir: str) -> str:
        return self.export_datapack(
            dest_dir=dest_dir,
            include_archives=False,
            filename_prefix='DB Only',
        )

    def _parse_attachment_created_at(self, value: Any) -> datetime | None:
        raw = str(value or '').strip()
        if not raw:
            return None
        for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d'):
            try:
                return datetime.strptime(raw, fmt)
            except Exception:
                continue
        return None

    def _recent_attachment_members(
        self,
        *,
        archive_dir: str,
        days: int = 7,
    ) -> List[Tuple[str, str]]:
        cutoff = datetime.now() - timedelta(days=max(1, int(days or 7)))
        members: list[tuple[str, str]] = []
        seen: set[str] = set()
        rows = self.q(
            """
            SELECT entity_type, entity_id, filename, created_at
              FROM attachments
             WHERE IFNULL(active,1)=1
               AND IFNULL(filename,'')<>''
            """
        )
        for row in rows:
            src = self.attachment_archive_path(str(row['entity_type']), int(row['entity_id']), str(row['filename']))
            created_at = self._parse_attachment_created_at(row['created_at'])
            if created_at is not None:
                include = created_at >= cutoff
            else:
                include = False
            if created_at is None and os.path.exists(src):
                try:
                    include = datetime.fromtimestamp(os.path.getmtime(src)) >= cutoff
                except Exception:
                    include = False
            if not include or not os.path.exists(src):
                continue
            rel = os.path.relpath(src, archive_dir)
            arcname = os.path.join('archives', rel)
            if arcname in seen:
                continue
            seen.add(arcname)
            members.append((src, arcname))
        return members

    def export_datapack_recent_attachments(self, *, dest_dir: str, archive_dir: str = None, days: int = 7) -> str:
        import json

        archive_dir = archive_dir or self.storage_root("archive_root")
        self.materialize_attachment_storage(archive_dir, copy_missing=True)

        os.makedirs(dest_dir, exist_ok=True)
        pack_path = os.path.join(
            dest_dir,
            self._datapack_filename(include_archives=True, filename_prefix='DB + pieces 7 jours'),
        )

        try:
            self.conn.commit()
        except Exception:
            pass
        try:
            self.cur.execute("PRAGMA wal_checkpoint(FULL)")
            self.conn.commit()
        except Exception:
            pass

        members = self._recent_attachment_members(archive_dir=archive_dir, days=days)
        manifest = self._build_datapack_manifest(
            includes_archives=True,
            pack_kind='recent_attachments',
            recent_days=days,
            archive_attachment_count=len(members),
        )

        db_basename = os.path.basename(self.path)
        with self._complete_zip(pack_path) as z:
            z.write(self.path, arcname=db_basename)
            z.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
            for src, arcname in members:
                z.write(src, arcname=arcname)
        return pack_path

    def import_datapack(
        self,
        pack_path: str,
        *,
        archive_dir: str = None,
        preserve_attachments: bool | None = None,
        progress: Callable[[int | None, str], None] | None = None,
    ) -> Dict[str, Any]:
        """Importe un DataPack (.tmpack/.mpack) ou un backup ZIP/.db.

        Pour la simplicité et la fiabilité, l'import remplace la base courante.
        """
        # Reuse restore_db (supports .zip/.tmpack/.mpack/.db). For .tmpack/.mpack, it's a zip.
        return self.restore_db(
            pack_path,
            archive_dir=archive_dir or self.storage_root("archive_root"),
            preserve_attachments=preserve_attachments,
            progress=progress,
        )

    def factory_reset(self, *, archive_dir: str = None) -> None:
        """Réinitialisation usine: supprime la base courante et en crée une neuve et vide.

        La base est réellement supprimée: aucune base fournie avec l'application n'est
        copiée, car elle pourrait contenir des données réelles ou de démonstration.
        """
        archive_dir = archive_dir or self.storage_root("archive_root")
        db_path = os.path.abspath(self.path)
        self.close()
        self.cur = None
        self.conn = None
        try:
            import gc
            gc.collect()
        except Exception:
            pass

        # The database itself goes last: if a file is locked, it is still there to reopen.
        for path in (db_path + "-journal", db_path + "-wal", db_path + "-shm", db_path):
            try:
                if os.path.exists(path):
                    os.remove(path)
            except Exception as e:
                self._open_connection()
                raise RuntimeError(f"Impossible de supprimer la base de données: {path}") from e

        # Keep backups/exports, but remove archived attachments/documents
        # linked to the deleted DB so the program restarts cleanly.
        if archive_dir and os.path.isdir(archive_dir):
            try:
                shutil.rmtree(archive_dir)
            except Exception:
                pass
        if archive_dir:
            try:
                os.makedirs(archive_dir, exist_ok=True)
            except Exception:
                pass

        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.path = db_path
        self._open_connection()
        self._ensure_schema()
        self._migrate_schema()
        self._ensure_seed()
        self.ensure_storage_settings()
        self.materialize_attachment_storage(archive_dir, copy_missing=False)

    def _snapshot_attachment_rows(self) -> List[Dict[str, Any]]:
        rows = self.q(
            """
            SELECT id, entity_type, entity_id, doc_type, filename, path, created_at, active
              FROM attachments
             ORDER BY id
            """
        )
        return [dict(r) for r in rows]

    def _restore_attachment_rows(self, rows: Sequence[Dict[str, Any]]) -> None:
        """Replace the attachment list. Runs inside the caller's transaction."""
        self.exec("DELETE FROM attachments")

        max_id = 0
        for row in rows or []:
            attach_id = int(row.get('id') or 0)
            max_id = max(max_id, attach_id)
            self.exec(
                """
                INSERT INTO attachments(id, entity_type, entity_id, doc_type, filename, path, created_at, active)
                VALUES(?,?,?,?,?,?,?,?)
                """,
                (
                    attach_id,
                    str(row.get('entity_type') or ''),
                    int(row.get('entity_id') or 0),
                    str(row.get('doc_type') or 'GENERIC'),
                    row.get('filename'),
                    row.get('path'),
                    row.get('created_at'),
                    int(row.get('active') or 0),
                ),
            )

        try:
            self.exec("DELETE FROM sqlite_sequence WHERE name='attachments'")
            if max_id > 0:
                self.exec("INSERT INTO sqlite_sequence(name, seq) VALUES(?, ?)", ('attachments', max_id))
        except Exception:
            pass

    def _pack_manifest(self, backup_path: str) -> Dict[str, Any]:
        import json
        import zipfile

        bp = str(backup_path or '').lower()
        try:
            with open(backup_path, 'rb') as f:
                head = f.read(4)
        except Exception:
            head = b''
        if not (bp.endswith('.zip') or bp.endswith('.tmpack') or bp.endswith('.mpack') or head.startswith(b'PK')):
            return {}
        try:
            with zipfile.ZipFile(backup_path, 'r') as z:
                if 'manifest.json' not in z.namelist():
                    return {}
                raw = z.read('manifest.json')
        except Exception:
            return {}
        try:
            return json.loads(raw.decode('utf-8', errors='replace'))
        except Exception:
            return {}

    def _pack_preserves_local_attachments(self, backup_path: str) -> bool:
        manifest = self._pack_manifest(backup_path)
        if not manifest:
            return False
        if bool(manifest.get('preserve_local_attachments')):
            return True
        pack_kind = str(manifest.get('pack_kind') or manifest.get('mode') or '').strip().lower()
        if pack_kind in {'db_only', 'database_only', 'base_only', 'light'}:
            return True
        if manifest.get('includes_archives') is False:
            return True
        return False

    def _emit_restore_progress(
        self,
        progress: Callable[[int | None, str], None] | None,
        percent: int | None,
        message: str = '',
    ) -> None:
        if not callable(progress):
            return
        try:
            progress(percent, str(message or ''))
        except Exception:
            pass

    def _copy_zip_member_to_path(self, zf, member_name: str, dst_path: str, *, chunk_size: int = 1024 * 1024) -> None:
        os.makedirs(os.path.dirname(dst_path), exist_ok=True)
        with zf.open(member_name, 'r') as src, open(dst_path, 'wb') as dst:
            shutil.copyfileobj(src, dst, chunk_size)

    @staticmethod
    def _safe_archive_relpath(rel: str) -> str:
        """Return rel as a path that cannot leave the archive folder, else raise."""
        parts = [p for p in str(rel or '').replace('\\', '/').split('/') if p not in ('', '.')]
        for part in parts:
            # '..', '.. ' and '...' all resolve upwards on Windows; ':' means a
            # drive letter or an NTFS stream. Real attachments never use them.
            if not part.strip(' .') or ':' in part or '\x00' in part:
                raise ValueError(
                    "Import refusé : le fichier contient un chemin de pièce jointe non autorisé "
                    f"({rel}). Vos données actuelles n'ont pas été modifiées."
                )
        if not parts:
            raise ValueError("Import refusé : le fichier contient une pièce jointe sans nom.")
        return os.path.join(*parts)

    def _pick_pack_database(self, infos: Sequence[Any]) -> Any:
        """Choose the database member: current file name first, then the largest .db."""
        wanted = os.path.basename(self.path).lower()
        candidates = [
            info for info in infos
            if str(info.filename or '').lower().endswith('.db')
            and not str(info.filename or '').replace('\\', '/').lower().startswith('archives/')
        ]
        if not candidates:
            raise ValueError('Backup ZIP invalide: aucun fichier .db trouvé.')
        return max(
            candidates,
            key=lambda info: (
                os.path.basename(str(info.filename or '')).lower() == wanted,
                int(getattr(info, 'file_size', 0) or 0),
            ),
        )

    def _check_restore_candidate(self, path: str) -> None:
        """Refuse a staged file that is not a healthy Oudex database."""
        damaged = (
            "La base contenue dans ce fichier est endommagée. "
            "Vos données actuelles n'ont pas été modifiées."
        )
        probe = None
        try:
            probe = sqlite3.connect(path, timeout=30)
            probe.execute("PRAGMA journal_mode = DELETE;")
            verdict = probe.execute("PRAGMA integrity_check").fetchone()
            tables = {str(r[0]) for r in probe.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        except sqlite3.DatabaseError as exc:
            raise ValueError(damaged) from exc
        finally:
            if probe is not None:
                probe.close()
        if not verdict or str(verdict[0]).lower() != 'ok':
            raise ValueError(damaged)
        if not tables.issuperset(self._CORE_TABLES):
            raise ValueError(
                "Ce fichier est une base SQLite, mais pas une base Oudex. "
                "Vos données actuelles n'ont pas été modifiées."
            )

    def _unpack_restore_source(
        self,
        backup_path: str,
        staged_db: str,
        staging_dir: str | None,
        progress: Callable[[int | None, str], None] | None,
    ) -> List[str]:
        """Unpack backup_path beside the live data and return the staged attachments.

        staging_dir is None when the local attachments must be kept. Reading every
        member to the end also verifies its checksum.
        """
        import zipfile
        import zlib

        with open(backup_path, 'rb') as f:
            head = f.read(2048)

        # A downloaded pack may lose its extension, so trust the file signature
        # before the filename.
        if head.startswith(b"SQLite format 3"):
            shutil.copyfile(backup_path, staged_db)
            self._emit_restore_progress(progress, 98)
            return []

        if not (head.startswith(b'PK') or zipfile.is_zipfile(backup_path)):
            low = head.lower()
            if b"<html" in low or b"<!doctype html" in low:
                # A Google Drive link can return its confirmation/quota page instead of the file.
                raise ValueError(
                    "Le fichier téléchargé n'est pas un DataPack valide. "
                    "Il s'agit probablement d'une page HTML (Google Drive: confirmation/quota). "
                    "Re-téléchargez le DataPack via un lien direct, ou utilisez le manifest.json avec drive_file_id."
                )
            raise ValueError(
                "Le fichier sélectionné n'est ni une base SQLite ni un DataPack ZIP valide. "
                "Vérifiez le fichier de mise à jour avant de l'importer."
            )

        staged: List[str] = []
        try:
            with zipfile.ZipFile(backup_path, 'r') as z:
                infos = [info for info in z.infolist() if not info.is_dir()]
                db_info = self._pick_pack_database(infos)

                members: list[tuple[Any, str]] = []
                if staging_dir:
                    for info in infos:
                        name = str(info.filename or '').replace('\\', '/')
                        if name.lower().startswith('archives/') and name[9:].strip('/'):
                            members.append((info, self._safe_archive_relpath(name[9:])))

                needed = 2 * int(db_info.file_size) + sum(int(info.file_size) for info, _rel in members)
                if shutil.disk_usage(os.path.dirname(staged_db)).free < needed:
                    raise ValueError(
                        f"Espace disque insuffisant : l'import a besoin d'environ {needed // (1024 * 1024) + 1} Mo libres. "
                        "Vos données actuelles n'ont pas été modifiées."
                    )

                self._emit_restore_progress(progress, 96)
                self._copy_zip_member_to_path(z, db_info.filename, staged_db)

                total = len(members)
                emit_every = max(1, total // 24)
                for idx, (info, rel) in enumerate(members, start=1):
                    self._copy_zip_member_to_path(z, info.filename, os.path.join(str(staging_dir), rel))
                    staged.append(rel)
                    if idx == total or (idx % emit_every) == 0:
                        self._emit_restore_progress(progress, min(98, 96 + int((idx * 2) / total)))
        except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError) as exc:
            raise ValueError(
                "Le fichier est incomplet ou endommagé. Téléchargez-le ou exportez-le de nouveau. "
                "Vos données actuelles n'ont pas été modifiées."
            ) from exc
        self._emit_restore_progress(progress, 98)
        return staged

    def _copy_database_to(self, path: str) -> None:
        """A complete copy of the open database, through SQLite's own backup."""
        if self.conn.in_transaction:
            self.conn.commit()
        target = sqlite3.connect(path)
        try:
            self.conn.backup(target)
        finally:
            target.close()

    def _write_safety_copy(self) -> str:
        """Copy the current database to the backup folder before it is replaced."""
        folder = self.storage_root("backup_root")
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        path = os.path.join(folder, f"{self._SAFETY_COPY_PREFIX}{stamp}.db")
        self._copy_database_to(path)

        copies = sorted(
            name for name in os.listdir(folder)
            if name.startswith(self._SAFETY_COPY_PREFIX) and name.endswith('.db')
        )
        for name in copies[:-self._SAFETY_COPIES_KEPT]:
            try:
                os.remove(os.path.join(folder, name))
            except OSError as e:
                log_exception(f"Could not remove old safety copy: {name}", e)
        return path

    @staticmethod
    def _replace_file(src: str, dst: str) -> None:
        """os.replace, retried briefly: antivirus scans hold new files for a moment."""
        import time

        for attempt in range(20):
            try:
                os.replace(src, dst)
                return
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(0.1)

    def _install_staged_attachments(self, staging_dir: str, archive_dir: str, rel_paths: Sequence[str]) -> List[str]:
        """Move unpacked attachments into place; return those that could not be replaced."""
        import filecmp

        failed: List[str] = []
        for rel in rel_paths:
            src = os.path.join(staging_dir, rel)
            dst = os.path.join(archive_dir, rel)
            try:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.replace(src, dst)
            except OSError as e:
                # Typically a document open in a viewer: harmless when it is the same file.
                try:
                    if filecmp.cmp(src, dst, shallow=False):
                        continue
                except OSError:
                    pass
                log_exception(f"Could not restore attachment: {rel}", e)
                failed.append(rel)
        return failed

    def restore_db(
        self,
        backup_path: str,
        *,
        archive_dir: str = None,
        preserve_attachments: bool | None = None,
        progress: Callable[[int | None, str], None] | None = None,
    ) -> Dict[str, Any]:
        """Remplace la base courante par un .db, un backup .zip ou un DataPack.

        Le contenu est d'abord extrait et vérifié à côté des données actuelles, puis
        le fichier de base est remplacé en une seule opération. En cas d'échec, la
        base précédente reste (ou revient) en place et la connexion reste utilisable.

        Retourne {'safety_copy': chemin de la copie de la base précédente,
        'failed_attachments': pièces jointes qui n'ont pas pu être remplacées}.
        """
        import tempfile

        archive_dir = archive_dir or self.storage_root("archive_root")
        if preserve_attachments is None:
            preserve_attachments = self._pack_preserves_local_attachments(backup_path)
        attachment_rows = self._snapshot_attachment_rows() if preserve_attachments else []

        staged_db = f"{self.path}.import"
        staging_dir = None
        try:
            self._emit_restore_progress(progress, 95)
            if not preserve_attachments:
                # Same volume as the archive folder, so each file is moved, not copied again.
                parent = os.path.dirname(os.path.abspath(archive_dir))
                os.makedirs(parent, exist_ok=True)
                staging_dir = tempfile.mkdtemp(prefix='~r', dir=parent)
            staged_files = self._unpack_restore_source(backup_path, staged_db, staging_dir, progress)
            self._check_restore_candidate(staged_db)
            self._emit_restore_progress(progress, 99)

            safety_copy = self._write_safety_copy()
            self._swap_database(staged_db, safety_copy, attachment_rows if preserve_attachments else None)

            failed = self._install_staged_attachments(staging_dir, archive_dir, staged_files) if staging_dir else []
            try:
                self.materialize_attachment_storage(archive_dir, copy_missing=False)
            except Exception as e:
                # Paths are refreshed again at every startup.
                log_exception("materialize_attachment_storage after restore", e)
        finally:
            for leftover in (staged_db, f"{staged_db}-journal", f"{staged_db}-wal", f"{staged_db}-shm"):
                try:
                    if os.path.exists(leftover):
                        os.remove(leftover)
                except OSError as e:
                    log_exception(f"Could not remove staged file: {leftover}", e)
            if staging_dir:
                shutil.rmtree(staging_dir, ignore_errors=True)

        self._emit_restore_progress(progress, 100)
        return {'safety_copy': safety_copy, 'failed_attachments': failed}

    def _swap_database(self, staged_db: str, safety_copy: str, attachment_rows: Sequence[Dict[str, Any]] | None) -> None:
        """Replace the live database file; put the previous one back if anything fails."""
        swapped = False
        self.close()
        try:
            # A journal left by the old file must never be replayed on the new one.
            for suffix in ('-journal', '-wal', '-shm'):
                if os.path.exists(self.path + suffix):
                    os.remove(self.path + suffix)
            self._replace_file(staged_db, self.path)
            swapped = True
            self._open_connection()
            self._ensure_schema()
            self._migrate_schema()
            self._ensure_seed()
            if attachment_rows is not None:
                with self.transaction():
                    self._restore_attachment_rows(attachment_rows)
            self.ensure_storage_settings()
        except BaseException as exc:
            log_exception("Database import failed, previous database kept", exc)
            try:
                self.conn.close()
            except Exception:
                pass
            if swapped:
                rollback = f"{self.path}.rollback"
                shutil.copyfile(safety_copy, rollback)
                self._replace_file(rollback, self.path)
            self._open_connection()
            raise


    def reset_db(self) -> None:
        """
        Drops all application tables and recreates schema + seed.
        Intended for test/dev.
        """
        self.cur.execute("PRAGMA foreign_keys = OFF;")
        self.conn.commit()
        tables = [r["name"] for r in self.q("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        for t in tables:
            self.exec(f"DROP TABLE IF EXISTS {t}")
        self.cur.execute("PRAGMA foreign_keys = ON;")
        self.conn.commit()
        self._ensure_schema()
        self._migrate_schema()
        self._ensure_seed()

    # Compatibility alias kept for older tooling that still calls db.seed()
    def seed(self) -> None:
        self._ensure_seed()

    # -------------------------
    # Schema
    # -------------------------
    def _ensure_schema(self) -> None:
        # NOTE: We keep constraints light to allow upgrades without heavy table recreation.
        self.executescript("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT,
            updated_at TEXT
        );

        CREATE TABLE IF NOT EXISTS attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entity_type TEXT NOT NULL,
            entity_id INTEGER NOT NULL,
            doc_type TEXT DEFAULT 'GENERIC',
            filename TEXT,
            path TEXT,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS customs_clearances (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT,
            company_id INTEGER,
            client_id INTEGER,
            trailer_no TEXT,
            supplier_id INTEGER,
            invoice_no TEXT,
            invoice_date TEXT,
            amount REAL,
            currency_id INTEGER,
            tva_auto_amount REAL,
            supplier_invoice_id INTEGER,
            expense_id INTEGER,
            notes TEXT,
            created_at TEXT,
            updated_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS reference_data (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            label TEXT NOT NULL,
            created_at TEXT,
            active INTEGER DEFAULT 1,
            UNIQUE(category, label)
        );

        CREATE TABLE IF NOT EXISTS supplier_categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            label TEXT UNIQUE,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS companies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            address TEXT,
            bank_name TEXT,
            rib TEXT,
            swift TEXT,
            nif TEXT,
            rc TEXT,
            created_at TEXT,
            updated_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS cities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE,
            label TEXT UNIQUE,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

                CREATE TABLE IF NOT EXISTS clients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER,
            name TEXT,
            legal_form TEXT,
            address TEXT,
            city TEXT,
            country TEXT,
            city_id INTEGER,
            phone TEXT,
            email TEXT,
            nif TEXT,
            nis TEXT,
            rc TEXT,
            art_impo TEXT,
            rib TEXT,
            trust_level INTEGER,
            is_partner INTEGER DEFAULT 0,
            role TEXT DEFAULT 'client',
            created_at TEXT,
            active INTEGER DEFAULT 1
        );


        CREATE TABLE IF NOT EXISTS suppliers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER,
            name TEXT,
            category TEXT,
            category_id INTEGER,
            address TEXT,
            city TEXT,
            city_id INTEGER,
            phone TEXT,
            email TEXT,
            nif TEXT,
            nis TEXT,
            rc TEXT,
            art_impo TEXT,
            rib TEXT,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS currencies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE,
            label TEXT,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS payment_methods (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            label TEXT UNIQUE,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS invoice_statuses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            label TEXT UNIQUE,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );


        CREATE TABLE IF NOT EXISTS brands (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            label TEXT UNIQUE,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS shipment_statuses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            label TEXT UNIQUE,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS units (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE,
            label TEXT UNIQUE,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS expense_categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            label TEXT UNIQUE,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS transporters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE,
            phone TEXT,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

                CREATE TABLE IF NOT EXISTS shipments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            export_no TEXT,
            company_id INTEGER,
            client_id INTEGER,
            partner_id INTEGER,
            multi_final_clients_enabled INTEGER DEFAULT 0,
            sale_mode TEXT,
            date TEXT,
            transporter_id INTEGER,
            truck_no TEXT,
            trailer_no TEXT,
            plomb TEXT,
            driver_name TEXT,
            driver_phone TEXT,
            driver2_enabled INTEGER DEFAULT 0,
            driver2_name TEXT,
            driver2_phone TEXT,
            destination_text TEXT,
            commodity TEXT,
            package_type TEXT,
            gross_weight REAL,
            arrival_weight REAL,
            unit_price REAL,
            box_count INTEGER,
            status_id INTEGER,
            received_at TEXT,
            notes TEXT,
            pdf_path TEXT,
            created_at TEXT,
            updated_at TEXT,
            active INTEGER DEFAULT 1
        );

        -- Dettes transporteurs / chauffeurs (1 ligne par expédition)
        CREATE TABLE IF NOT EXISTS carrier_debts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            shipment_id INTEGER NOT NULL UNIQUE,
            transport_cost REAL DEFAULT 0,
            currency_id INTEGER,
            -- Legacy/global transfer fee (older versions). New versions use per-payment fees.
            transfer_fee REAL DEFAULT 0,
            advance_amount REAL DEFAULT 0,
            advance_amount2 REAL DEFAULT 0,
            -- Metadata for the first two payments (fees + date + note)
            advance_fee1 REAL DEFAULT 0,
            advance_date1 TEXT,
            advance_note1 TEXT,
            advance_fee2 REAL DEFAULT 0,
            advance_date2 TEXT,
            advance_note2 TEXT,
            closed_flag INTEGER DEFAULT 0,
            created_at TEXT,
            updated_at TEXT,
            active INTEGER DEFAULT 1
        );



        -- Paiements supplémentaires transporteurs (au-delà des 2 premières colonnes)
        CREATE TABLE IF NOT EXISTS carrier_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            shipment_id INTEGER NOT NULL,
            amount REAL DEFAULT 0,
            transfer_fee REAL DEFAULT 0,
            pay_date TEXT,
            note TEXT,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS idx_carrier_payments_ship ON carrier_payments(shipment_id);

        -- Frais de route (plusieurs lignes par expédition)
        CREATE TABLE IF NOT EXISTS carrier_route_fees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            shipment_id INTEGER NOT NULL,
            amount REAL DEFAULT 0,
            fee_date TEXT,
            note TEXT,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS idx_carrier_route_fees_ship ON carrier_route_fees(shipment_id);
        CREATE TABLE IF NOT EXISTS invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER,
            invoice_no TEXT,
            date TEXT,
            client_id INTEGER,
            currency_id INTEGER,
            vat_rate REAL DEFAULT 0,
            discount_rate REAL DEFAULT 0,
            notes TEXT,
            status_id INTEGER,
            total_ht REAL DEFAULT 0,
            total_ttc REAL DEFAULT 0,
            is_ht INTEGER DEFAULT 0,
            pdf_path TEXT,
            created_at TEXT,
            updated_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS invoice_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER,
            description TEXT,
            unit TEXT,
            qty REAL DEFAULT 0,
            qty_display TEXT,
            unit_price REAL DEFAULT 0,
            total REAL DEFAULT 0,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER,
            method_id INTEGER,
            amount REAL DEFAULT 0,
            received_bank REAL,
            currency_id INTEGER,
            date TEXT,
            notes TEXT,
            bank_ref TEXT,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        

        -- Ventilation des paiements clients (un paiement peut couvrir plusieurs factures / expéditions)
        CREATE TABLE IF NOT EXISTS client_payment_allocations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            payment_id INTEGER NOT NULL,
            invoice_id INTEGER,
            shipment_id INTEGER,
            liquidation_id INTEGER,
            amount REAL DEFAULT 0,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS idx_client_pay_alloc_pay ON client_payment_allocations(payment_id);
        CREATE INDEX IF NOT EXISTS idx_client_pay_alloc_inv ON client_payment_allocations(invoice_id);
        CREATE INDEX IF NOT EXISTS idx_client_pay_alloc_ship ON client_payment_allocations(shipment_id);
        CREATE TABLE IF NOT EXISTS invoice_shipment_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER NOT NULL,
            shipment_id INTEGER NOT NULL,
            liquidation_id INTEGER,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS idx_invoice_ship_link_invoice ON invoice_shipment_links(invoice_id);
        CREATE INDEX IF NOT EXISTS idx_invoice_ship_link_shipment ON invoice_shipment_links(shipment_id);
        CREATE TABLE IF NOT EXISTS invoice_advance_allocations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            advance_invoice_id INTEGER NOT NULL,
            target_invoice_id INTEGER,
            shipment_id INTEGER,
            liquidation_id INTEGER,
            advance_invoice_no TEXT,
            target_invoice_no TEXT,
            trailer_no TEXT,
            client_final TEXT,
            allocated_amount REAL DEFAULT 0,
            target_initial_amount REAL DEFAULT 0,
            target_remaining_amount REAL DEFAULT 0,
            source_file TEXT,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS idx_invoice_adv_alloc_adv ON invoice_advance_allocations(advance_invoice_id);
        CREATE INDEX IF NOT EXISTS idx_invoice_adv_alloc_target ON invoice_advance_allocations(target_invoice_id);
        CREATE INDEX IF NOT EXISTS idx_invoice_adv_alloc_ship ON invoice_advance_allocations(shipment_id);
CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER,
            date TEXT,
            supplier_id INTEGER,
            category_id INTEGER,
            currency_id INTEGER,
            amount REAL DEFAULT 0,
            paid_amount REAL DEFAULT 0,
            method_id INTEGER,
            bank_ref TEXT,
            notes TEXT,
            pdf_path TEXT,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS dossiers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT,
            partner_type TEXT,
            partner_id INTEGER,
            reference TEXT,
            date TEXT,
            notes TEXT,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS supplier_invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_id INTEGER,
            company_id INTEGER,
            date TEXT,
            reference TEXT,
            total REAL DEFAULT 0,
            currency_id INTEGER,
            dossier_id INTEGER,
            notes TEXT,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS supplier_invoice_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_invoice_id INTEGER,
            date TEXT,
            amount REAL DEFAULT 0,
            currency_id INTEGER,
            method TEXT,
            bank_ref TEXT,
            dossier_id INTEGER,
            notes TEXT,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS debts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            shipment_id INTEGER,
            invoice_id INTEGER,
            client_id INTEGER,
            supplier_id INTEGER,
            company_id INTEGER,
            currency_id INTEGER,
            total REAL DEFAULT 0,
            total_amount REAL DEFAULT 0,
            paid REAL DEFAULT 0,
            due REAL DEFAULT 0,
            created_at TEXT,
            updated_at TEXT,
            active INTEGER DEFAULT 1
        );

        -- Liquidations / ventes via partenaire (export)
        CREATE TABLE IF NOT EXISTS partner_liquidations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER,
            partner_id INTEGER,
            client_id INTEGER,
            shipment_id INTEGER,
            invoice_id INTEGER,
            partner_ref TEXT,
            doc_date TEXT,
            currency_id INTEGER,
            gross_sales REAL DEFAULT 0,
            commercial_discount_rate REAL DEFAULT 10,
            commission_rate REAL DEFAULT 0,
            commission_amount REAL DEFAULT 0,
            manual_fees REAL DEFAULT 0,
            other_manual_fees REAL DEFAULT 0,
            other_fees REAL DEFAULT 0,
            tva_amount REAL DEFAULT 0,
            tva_add_amount REAL DEFAULT 0,
            net_amount REAL DEFAULT 0,
            notes TEXT,
            created_at TEXT,
            updated_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS partner_liquidation_sale_lines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            liquidation_id INTEGER,
            line_type TEXT DEFAULT 'SALE',
            final_client_id INTEGER,
            description TEXT,
            boxes INTEGER DEFAULT 0,
            net_weight REAL DEFAULT 0,
            gross_weight REAL DEFAULT 0,
            unit_price REAL DEFAULT 0,
            amount REAL DEFAULT 0,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS partner_liquidation_fee_lines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            liquidation_id INTEGER,
            category_id INTEGER,
            description TEXT,
            amount REAL DEFAULT 0,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS partner_liquidation_transfers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            liquidation_id INTEGER,
            date TEXT,
            amount REAL DEFAULT 0,
            currency_id INTEGER,
            method TEXT,
            bank_ref TEXT,
            notes TEXT,
            created_at TEXT,
            active INTEGER DEFAULT 1
        );

        -- The money between a partner and their own clients (app/partner_view.py).
        CREATE TABLE IF NOT EXISTS partner_operations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT,
            partner_id INTEGER,
            client_id INTEGER,
            liquidation_id INTEGER,
            date TEXT,
            amount REAL DEFAULT 0,
            currency_id INTEGER,
            settled INTEGER DEFAULT 0,
            bank_ref TEXT,
            notes TEXT,
            created_at TEXT,
            updated_at TEXT,
            active INTEGER DEFAULT 1
        );
        """)

    def _migrate_schema(self) -> None:
        # settings + attachments
        self._ensure_column("settings", "updated_at", "updated_at TEXT")
        self._ensure_column("attachments", "active", "active INTEGER DEFAULT 1")
        # attachments: classify shipment documents (CMR/PHYTO/etc.)
        self._ensure_column("attachments", "doc_type", "doc_type TEXT DEFAULT 'GENERIC'")
        try:
            self.exec(
                """
                UPDATE attachments
                   SET doc_type='FACTURE_DOUANE'
                 WHERE entity_type='customs_clearance'
                   AND REPLACE(REPLACE(UPPER(TRIM(IFNULL(doc_type,''))), 'Ç', 'C'), 'ç', 'C') IN ('DAU', 'RECU')
                """
            )
        except Exception:
            pass

        # customs_clearances: link to supplier_invoices for debts/payments
        self._ensure_column("customs_clearances", "supplier_invoice_id", "supplier_invoice_id INTEGER")
        self._ensure_column("customs_clearances", "shipment_id", "shipment_id INTEGER")
        try:
            self.exec("CREATE INDEX IF NOT EXISTS idx_customs_clearances_shipment ON customs_clearances(shipment_id)")
        except Exception:
            pass
        try:
            self.backfill_customs_shipment_ids()
        except Exception as e:
            log_exception('backfill_customs_shipment_ids', e)

        # companies
        self._ensure_column("companies", "bank_name", "bank_name TEXT")
        self._ensure_column("companies", "swift", "swift TEXT")
        self._ensure_column("companies", "updated_at", "updated_at TEXT")
        self._ensure_column("companies", "address", "address TEXT")
        self._ensure_column("companies", "rib", "rib TEXT")
        self._ensure_column("companies", "nif", "nif TEXT")
        self._ensure_column("companies", "rc", "rc TEXT")
        self._ensure_column("companies", "legal_form", "legal_form TEXT")
        self._ensure_column("companies", "city", "city TEXT")
        self._ensure_column("companies", "country", "country TEXT")
        # company assets for invoice templates
        self._ensure_column("companies", "logo_path", "logo_path TEXT")
        # Code of the invoice template chosen by hand; empty: see app/invoice_templates.py.
        self._ensure_column("companies", "invoice_template", "invoice_template TEXT")

        # cities
        self._ensure_column("cities", "name", "name TEXT")
        self._ensure_column("cities", "label", "label TEXT")

        # clients + suppliers
        self._ensure_column("clients", "legal_form", "legal_form TEXT")
        self._ensure_column("clients", "country", "country TEXT")
        self._ensure_column("clients", "trust_level", "trust_level INTEGER")
        self._ensure_column("clients", "is_partner", "is_partner INTEGER DEFAULT 0")
        self._ensure_column("clients", "role", "role TEXT DEFAULT 'client'")
        self._ensure_column("clients", "address", "address TEXT")
        self._ensure_column("clients", "city", "city TEXT")
        self._ensure_column("clients", "phone", "phone TEXT")
        self._ensure_column("clients", "email", "email TEXT")
        self._ensure_column("clients", "nif", "nif TEXT")
        self._ensure_column("clients", "nis", "nis TEXT")
        self._ensure_column("clients", "rc", "rc TEXT")
        self._ensure_column("clients", "art_impo", "art_impo TEXT")
        self._ensure_column("clients", "rib", "rib TEXT")
        self._ensure_column("clients", "active", "active INTEGER DEFAULT 1")
        # No longer used: the template comes from the company's record (app/invoice_templates.py)
        self._ensure_column("clients", "invoice_template", "invoice_template TEXT")
        self._ensure_column("suppliers", "city", "city TEXT")
        self._ensure_column("suppliers", "category", "category TEXT")
        self._ensure_column("suppliers", "legal_form", "legal_form TEXT")
        self._ensure_column("suppliers", "country", "country TEXT")

        # units
        self._ensure_column("units", "code", "code TEXT")
        self._ensure_column("units", "label", "label TEXT")

        # shipments
        self._ensure_column("shipments", "export_no", "export_no TEXT")
        self._ensure_column("shipments", "partner_id", "partner_id INTEGER")
        self._ensure_column("shipments", "multi_final_clients_enabled", "multi_final_clients_enabled INTEGER DEFAULT 0")
        # Référence de réconciliation émise par le partenaire (ex: N° Bon / Référence partenaire)
        self._ensure_column("shipments", "partner_ref", "partner_ref TEXT")
        self._ensure_column("shipments", "sale_mode", "sale_mode TEXT")
        self._ensure_column("shipments", "brand_id", "brand_id INTEGER")
        self._ensure_column("shipments", "currency_id", "currency_id INTEGER")
        self._ensure_column("shipments", "objet", "objet TEXT")
        self._ensure_column("shipments", "variety", "variety TEXT")

        self._ensure_column("shipments", "driver_name", "driver_name TEXT")
        self._ensure_column("shipments", "driver_phone", "driver_phone TEXT")
        self._ensure_column("shipments", "driver2_enabled", "driver2_enabled INTEGER DEFAULT 0")
        self._ensure_column("shipments", "driver2_name", "driver2_name TEXT")
        self._ensure_column("shipments", "driver2_phone", "driver2_phone TEXT")
        self._ensure_column("shipments", "destination_text", "destination_text TEXT")
        self._ensure_column("shipments", "commodity", "commodity TEXT")
        self._ensure_column("shipments", "package_type", "package_type TEXT")
        self._ensure_column("shipments", "updated_at", "updated_at TEXT")
        try:
            self.exec(
                """
                CREATE TABLE IF NOT EXISTS shipment_final_clients (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    shipment_id INTEGER NOT NULL,
                    client_id INTEGER NOT NULL,
                    created_at TEXT,
                    active INTEGER DEFAULT 1
                )
                """
            )
            self.exec("CREATE INDEX IF NOT EXISTS idx_shipment_final_clients_shipment ON shipment_final_clients(shipment_id)")
            self.exec("CREATE INDEX IF NOT EXISTS idx_shipment_final_clients_client ON shipment_final_clients(client_id)")
        except Exception:
            pass
        self._ensure_column("partner_liquidation_sale_lines", "line_type", "line_type TEXT DEFAULT 'SALE'")

        # Export number and partner reference are unique among active shipments only:
        # the number of a deleted shipment can be used again. The first two names are
        # the indexes of older versions, which also covered deleted rows.
        for sql in (
            "DROP INDEX IF EXISTS idx_shipments_export_no",
            "DROP INDEX IF EXISTS idx_shipments_partner_ref",
            """CREATE UNIQUE INDEX IF NOT EXISTS idx_shipments_active_export_no
                   ON shipments(export_no)
                WHERE IFNULL(active,1)=1 AND export_no<>''""",
            """CREATE UNIQUE INDEX IF NOT EXISTS idx_shipments_active_partner_ref
                   ON shipments(partner_id, partner_ref)
                WHERE IFNULL(active,1)=1 AND partner_ref<>''""",
        ):
            try:
                self.exec(sql)
            except Exception as e:
                log_exception("shipments unique indexes", e)

        # Natural key for Smart Import (prevents duplicates when importing Excel)
        # We use (company_id, date, trailer_no, plomb) as a stable identifier.
        try:
            self.exec("""CREATE UNIQUE INDEX IF NOT EXISTS idx_shipments_natkey
                         ON shipments(company_id, date, trailer_no, plomb)
                         WHERE IFNULL(active,1)=1""")
        except Exception:
            pass

        self._ensure_column("supplier_invoices", "company_id", "company_id INTEGER")
        self._ensure_column("transporters", "company_id", "company_id INTEGER")

        # Shipments: champs utilisés par l'UI (compatibilité anciennes DB)
        self._ensure_column("shipments", "gross_weight", "gross_weight REAL")
        self._ensure_column("shipments", "box_count", "box_count INTEGER")
        self._ensure_column("shipments", "arrival_weight", "arrival_weight REAL")
        self._ensure_column("shipments", "unit_price", "unit_price REAL")

# invoices + items
        self._ensure_column("invoices", "vat_rate", "vat_rate REAL DEFAULT 0")
        self._ensure_column("invoices", "discount_rate", "discount_rate REAL DEFAULT 0")
        self._ensure_column("invoices", "total_ht", "total_ht REAL DEFAULT 0")
        self._ensure_column("invoices", "is_ht", "is_ht INTEGER DEFAULT 0")
        self._ensure_column("invoices", "updated_at", "updated_at TEXT")
        # V2: lien automatique Expédition -> Facture
        self._ensure_column("invoices", "shipment_id", "shipment_id INTEGER")
        self._ensure_column("invoices", "linked_from_shipment", "linked_from_shipment INTEGER DEFAULT 0")
        self._ensure_column("invoices", "invoice_recipient_mode", "invoice_recipient_mode TEXT DEFAULT 'client'")
        self._ensure_column("invoices", "invoice_recipient_id", "invoice_recipient_id INTEGER")
        self._ensure_column("invoice_items", "description", "description TEXT")
        self._ensure_column("invoice_items", "unit", "unit TEXT")
        self._ensure_column("invoice_items", "qty_display", "qty_display TEXT")
        self._ensure_column("invoice_items", "brand_id", "brand_id INTEGER")
        # V2: champs importés depuis l’expédition
        self._ensure_column("invoice_items", "from_shipment", "from_shipment INTEGER DEFAULT 0")
        self._ensure_column("invoice_items", "shipment_id", "shipment_id INTEGER")
        self._ensure_column("invoice_items", "frigo", "frigo TEXT")
        self._ensure_column("invoice_items", "plomb", "plomb TEXT")
        self._ensure_column("invoice_items", "nb_colis", "nb_colis INTEGER")
        self._ensure_column("invoice_items", "emb", "emb TEXT")
        self._ensure_column("invoice_items", "poids_brut", "poids_brut REAL")
        self._ensure_column("invoice_items", "poids_net", "poids_net REAL")
        self._ensure_column("invoice_items", "objet", "objet TEXT")
        self._ensure_column("invoice_items", "variety", "variety TEXT")
        self._ensure_column("invoice_items", "currency_id", "currency_id INTEGER")
        try:
            self.exec(
                """
                CREATE TABLE IF NOT EXISTS invoice_shipment_links (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    invoice_id INTEGER NOT NULL,
                    shipment_id INTEGER NOT NULL,
                    created_at TEXT,
                    active INTEGER DEFAULT 1
                )
                """
            )
            self.exec("CREATE INDEX IF NOT EXISTS idx_invoice_ship_link_invoice ON invoice_shipment_links(invoice_id)")
            self.exec("CREATE INDEX IF NOT EXISTS idx_invoice_ship_link_shipment ON invoice_shipment_links(shipment_id)")
        except Exception:
            pass

        # debts
        self._ensure_column("debts", "total_amount", "total_amount REAL DEFAULT 0")

        # partner liquidations
        self._ensure_column("partner_liquidations", "company_id", "company_id INTEGER")
        self._ensure_column("partner_liquidations", "partner_id", "partner_id INTEGER")
        self._ensure_column("partner_liquidations", "client_id", "client_id INTEGER")
        self._ensure_column("partner_liquidations", "shipment_id", "shipment_id INTEGER")
        self._ensure_column("partner_liquidations", "partner_ref", "partner_ref TEXT")
        self._ensure_column("partner_liquidations", "doc_date", "doc_date TEXT")
        self._ensure_column("partner_liquidations", "currency_id", "currency_id INTEGER")
        self._ensure_column("partner_liquidations", "gross_sales", "gross_sales REAL DEFAULT 0")
        self._ensure_column("partner_liquidations", "commercial_discount_rate", "commercial_discount_rate REAL DEFAULT 10")
        self._ensure_column("partner_liquidations", "commission_rate", "commission_rate REAL DEFAULT 0")
        self._ensure_column("partner_liquidations", "commission_amount", "commission_amount REAL DEFAULT 0")
        self._ensure_column("partner_liquidations", "manual_fees", "manual_fees REAL DEFAULT 0")
        self._ensure_column("partner_liquidations", "other_manual_fees", "other_manual_fees REAL DEFAULT 0")
        self._ensure_column("partner_liquidations", "other_fees", "other_fees REAL DEFAULT 0")
        self._ensure_column("partner_liquidations", "tva_amount", "tva_amount REAL DEFAULT 0")
        self._ensure_column("partner_liquidations", "tva_add_amount", "tva_add_amount REAL DEFAULT 0")
        self._ensure_column("partner_liquidations", "net_amount", "net_amount REAL DEFAULT 0")
        self._ensure_column("partner_liquidations", "invoice_id", "invoice_id INTEGER")
        self._ensure_column("partner_liquidations", "updated_at", "updated_at TEXT")

        try:
            self.exec("CREATE INDEX IF NOT EXISTS idx_partner_liq_partner_date ON partner_liquidations(partner_id, doc_date)")
        except Exception:
            pass

        # Backfill a few compatibility fields if empty
        try:
            # cities: if label exists but name missing, copy
            if "label" in self.table_columns("cities") and "name" in self.table_columns("cities"):
                self.exec("UPDATE cities SET name=label WHERE (name IS NULL OR name='') AND label IS NOT NULL AND label!=''")
                self.exec("UPDATE cities SET label=name WHERE (label IS NULL OR label='') AND name IS NOT NULL AND name!=''")
            # units: if label exists but code missing, copy
            if "label" in self.table_columns("units") and "code" in self.table_columns("units"):
                self.exec("UPDATE units SET code=label WHERE (code IS NULL OR code='') AND label IS NOT NULL AND label!=''")
                self.exec("UPDATE units SET label=code WHERE (label IS NULL OR label='') AND code IS NOT NULL AND code!=''")
            # shipments: old databases kept the partner in client_id. Copy it only when that
            # contact really is a partner: a shipment sent to a plain client has no partner.
            if "partner_id" in self.table_columns("shipments") and "client_id" in self.table_columns("shipments"):
                self.exec("""UPDATE shipments
                            SET partner_id=client_id
                            WHERE (partner_id IS NULL OR partner_id=0)
                              AND client_id IN (SELECT id FROM clients
                                                 WHERE IFNULL(is_partner,0)=1 OR LOWER(IFNULL(role,''))='partner')""")

            # shipment_statuses: renommer 'Arrivé' -> 'Reçu par le partenaire' (logique: réception chez le partenaire)
            try:
                old = self.one("SELECT id FROM shipment_statuses WHERE label=?", ("Arrivé",))
                new = self.one("SELECT id FROM shipment_statuses WHERE label=?", ("Reçu par le partenaire",))
                if old and not new:
                    self.exec("UPDATE shipment_statuses SET label=? WHERE id=?", ("Reçu par le partenaire", old["id"]))
                elif old and new:
                    self.exec("UPDATE shipments SET status_id=? WHERE status_id=?", (new["id"], old["id"]))
                    try:
                        self.exec("DELETE FROM shipment_statuses WHERE id=?", (old["id"],))
                    except Exception:
                        pass
            except Exception:
                pass
            # clients: keep role aligned with is_partner
            if "role" in self.table_columns("clients") and "is_partner" in self.table_columns("clients"):
                self.exec("""UPDATE clients
                            SET role='partner'
                            WHERE IFNULL(is_partner,0)=1 AND (role IS NULL OR role='' OR role='client')""")
# debts: keep total_amount aligned
            self.exec("UPDATE debts SET total_amount=total WHERE IFNULL(total_amount,0)=0 AND IFNULL(total,0)<>0")
        except Exception:
            pass

        # carrier_debts: allow second payment / complement (advance_amount2)
        self._ensure_column("carrier_debts", "advance_amount2", "advance_amount2 REAL DEFAULT 0")

        # carrier_debts: payment metadata (fees/date/note)
        self._ensure_column("carrier_debts", "advance_fee1", "advance_fee1 REAL DEFAULT 0")
        self._ensure_column("carrier_debts", "advance_date1", "advance_date1 TEXT")
        self._ensure_column("carrier_debts", "advance_note1", "advance_note1 TEXT")
        self._ensure_column("carrier_debts", "advance_fee2", "advance_fee2 REAL DEFAULT 0")
        self._ensure_column("carrier_debts", "advance_date2", "advance_date2 TEXT")
        self._ensure_column("carrier_debts", "advance_note2", "advance_note2 TEXT")

        # carrier_payments: add metadata (frais transfert + date + note)
        self._ensure_column("carrier_payments", "transfer_fee", "transfer_fee REAL DEFAULT 0")
        self._ensure_column("carrier_payments", "pay_date", "pay_date TEXT")
        self._ensure_column("carrier_payments", "note", "note TEXT")

        # carrier_route_fees: new table for route expenses per shipment
        try:
            self.executescript("""
            CREATE TABLE IF NOT EXISTS carrier_route_fees (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                shipment_id INTEGER NOT NULL,
                amount REAL DEFAULT 0,
                fee_date TEXT,
                note TEXT,
                created_at TEXT,
                active INTEGER DEFAULT 1
            );
            CREATE INDEX IF NOT EXISTS idx_carrier_route_fees_ship ON carrier_route_fees(shipment_id);
            """)
        except Exception:
            pass

        # payments (clients)
        self._ensure_column("payments", "client_id", "client_id INTEGER")
        self._ensure_column("payments", "company_id", "company_id INTEGER")
        self._ensure_column("payments", "payment_kind", "payment_kind TEXT DEFAULT 'INVOICE'")
        self._ensure_column("payments", "transfer_fee", "transfer_fee REAL DEFAULT 0")
        self._ensure_column("payments", "received_bank", "received_bank REAL")
        try:
            self.exec(
                """UPDATE payments
                      SET received_bank = ROUND(IFNULL(amount,0) - IFNULL(transfer_fee,0), 2)
                    WHERE received_bank IS NULL"""
            )
        except Exception:
            pass
        # backfill client_id for existing rows
        try:
            self.exec(
                """UPDATE payments
                   SET client_id = (SELECT i.client_id FROM invoices i WHERE i.id=payments.invoice_id)
                   WHERE client_id IS NULL AND invoice_id IS NOT NULL"""
            )
        except Exception:
            pass

        # backfill company_id for existing rows (from invoice when possible)
        try:
            self.exec(
                """UPDATE payments
                   SET company_id = (SELECT i.company_id FROM invoices i WHERE i.id=payments.invoice_id)
                   WHERE company_id IS NULL AND invoice_id IS NOT NULL"""
            )
        except Exception:
            pass

        try:
            self.exec("UPDATE payments SET payment_kind='INVOICE' WHERE payment_kind IS NULL")
        except Exception:
            pass

        # allocations table
        try:
            self.executescript(
                """
                CREATE TABLE IF NOT EXISTS client_payment_allocations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    payment_id INTEGER NOT NULL,
                    invoice_id INTEGER,
                    shipment_id INTEGER,
                    liquidation_id INTEGER,
                    amount REAL DEFAULT 0,
                    created_at TEXT,
                    active INTEGER DEFAULT 1
                );
                CREATE INDEX IF NOT EXISTS idx_client_pay_alloc_pay ON client_payment_allocations(payment_id);
                CREATE INDEX IF NOT EXISTS idx_client_pay_alloc_inv ON client_payment_allocations(invoice_id);
                CREATE INDEX IF NOT EXISTS idx_client_pay_alloc_ship ON client_payment_allocations(shipment_id);
                """
            )
        except Exception:
            pass

        self._ensure_liquidation_coverage_schema()

        try:
            if self.get_setting('liquidation_rapprochement_formula_v1', '') != '1':
                for row in self.q("SELECT id FROM partner_liquidations WHERE IFNULL(active,1)=1"):
                    try:
                        self.recompute_liquidation(int(row['id']))
                    except Exception as e:
                        log_exception(f"liquidation_rapprochement_formula_v1({row['id']})", e)
                self.set_setting('liquidation_rapprochement_formula_v1', '1')
        except Exception as e:
            log_exception('liquidation_rapprochement_formula_v1', e)

    def _ensure_seed(self) -> None:
        # Currencies
        if not self.one("SELECT 1 FROM currencies LIMIT 1"):
            self.exec("INSERT INTO currencies(code,label,created_at,active) VALUES(?,?,?,1)", ("MRU", "Ouguiya", now_iso()))
            self.exec("INSERT INTO currencies(code,label,created_at,active) VALUES(?,?,?,1)", ("EUR", "Euro", now_iso()))
            self.exec("INSERT INTO currencies(code,label,created_at,active) VALUES(?,?,?,1)", ("USD", "Dollar", now_iso()))

        # Payment methods
        if not self.one("SELECT 1 FROM payment_methods LIMIT 1"):
            for lab in ["Espèces", "Chèque", "Virement", "Carte"]:
                self.exec("INSERT INTO payment_methods(label,created_at,active) VALUES(?,?,1)", (lab, now_iso()))

        # Invoice statuses
        if not self.one("SELECT 1 FROM invoice_statuses LIMIT 1"):
            for lab in ["Non Payée", "Partielle", "Payée"]:
                self.exec("INSERT INTO invoice_statuses(label,created_at,active) VALUES(?,?,1)", (lab, now_iso()))

        # Shipment statuses
        if not self.one("SELECT 1 FROM shipment_statuses LIMIT 1"):
            for lab in ["Chargé", "En Route", "Reçu par le partenaire", "Déchargé"]:
                self.exec("INSERT INTO shipment_statuses(label,created_at,active) VALUES(?,?,1)", (lab, now_iso()))

        # Units
        if not self.one("SELECT 1 FROM units LIMIT 1"):
            for code in ["Kg", "T", "Palette", "Colis", "Emballage"]:
                self.exec("INSERT INTO units(code,label,created_at,active) VALUES(?,?,?,1)", (code, code, now_iso()))

        # brands
        if not self.one("SELECT 1 FROM brands LIMIT 1"):
            for lab in ["Sultana", "Malika"]:
                try:
                    self.exec("INSERT INTO brands(label,created_at,active) VALUES(?,?,1)", (lab, now_iso()))
                except Exception:
                    pass


        # Expense categories
        if not self.one("SELECT 1 FROM expense_categories LIMIT 1"):
            for lab in ["Transport", "Douane", "Frais bancaires", "Divers"]:
                self.exec("INSERT INTO expense_categories(label,created_at,active) VALUES(?,?,1)", (lab, now_iso()))

        # Ensure "Douane / Transit" exists (used by customs clearance auto-expense)
        try:
            if not self.one("SELECT 1 FROM expense_categories WHERE label=? LIMIT 1", ("Douane / Transit",)):
                self.exec("INSERT INTO expense_categories(label,created_at,active) VALUES(?,?,1)", ("Douane / Transit", now_iso()))
        except Exception:
            pass


        # Supplier categories
        if not self.one("SELECT 1 FROM supplier_categories LIMIT 1"):
            for lab in ["Transport", "Douane", "Fournitures", "Prestations", "Autre"]:
                self.exec("INSERT INTO supplier_categories(label,created_at,active) VALUES(?,?,1)", (lab, now_iso()))

        # Merchandise types (export)
        if not self.one("SELECT 1 FROM reference_data WHERE category='MERCHANDISE_TYPE' AND active=1 LIMIT 1"):
            for lab in ["Pastèque", "Melon"]:
                self.ref_add("MERCHANDISE_TYPE", lab)

        # Canonical storage roots used by the Qt application.
        self.ensure_storage_settings()
        # ------------------------------------------------------------------
        # Auto-seeding (SAFE): seed ONLY when tables are empty.
        # IMPORTANT: never overwrite user-maintained référentiels.
        # ------------------------------------------------------------------
        try:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

            # Allow disabling auto seed explicitly (e.g. after restoring a full DB)
            if self.get_setting('autoseed_disabled', '') == '1':
                return

            # 1) Référentiels CMR (villes, sociétés, clients, transporteurs...)
            need_ref = not self.one("SELECT 1 FROM reference_data WHERE active=1 LIMIT 1")
            if not need_ref:
                need_ref = not self.one("SELECT 1 FROM reference_data WHERE category IN ('CITY','CMR_CITY') AND active=1 LIMIT 1")
            if need_ref:
                fp = os.path.join(base_dir, "seed_cmr_refdata.sql")
                if os.path.exists(fp):
                    self.executescript_file(fp)

            # IMPORTANT: we never auto-seed shipments.
            # Reason: the user explicitly requires an empty shipments table on delivery,
            # and real data is imported via Excel (Smart Import).

            # NOTE: seed_data_updates.sql is intentionally NOT executed automatically.
            # User data is authoritative; we avoid overwriting référentiels.
        except Exception:
            pass
