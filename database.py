import re
import sqlite3
import ssl
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import unquote, urlparse

from config import settings

try:
    import pg8000.dbapi as pg_dbapi
except ImportError:
    pg_dbapi = None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_postgres() -> bool:
    url = (settings.DATABASE_URL or "").strip().lower()
    return url.startswith("postgres://") or url.startswith("postgresql://")


class PgRow:
    def __init__(self, columns: list[str], values: tuple[Any, ...]):
        self._columns = columns
        self._values = values
        self._map = dict(zip(columns, values))

    def __getitem__(self, key: int | str) -> Any:
        return self._values[key] if isinstance(key, int) else self._map[key]

    def keys(self) -> list[str]:
        return list(self._columns)

    def __iter__(self):
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)


_TABLES_WITH_ID = {
    "users", "otp_codes", "vodafone_cash_payments", "credit_transactions",
    "ai_messages", "bot_logs", "support_tickets", "audit_logs",
}


def _to_pg_sql(sql: str) -> str:
    out, in_single, i, n = [], False, 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single = not in_single
        elif ch == "?" and not in_single:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out).strip()


class PgCursorWrapper:
    def __init__(self, raw_cur: Any, lastrowid: int | None = None):
        self._cur = raw_cur
        self.lastrowid = lastrowid
        self.rowcount = getattr(raw_cur, "rowcount", -1)

    def _cols(self) -> list[str]:
        return [d[0] for d in (self._cur.description or [])]

    def fetchone(self) -> PgRow | None:
        row = self._cur.fetchone()
        return None if row is None else PgRow(self._cols(), tuple(row))

    def fetchall(self) -> list[PgRow]:
        cols = self._cols()
        return [PgRow(cols, tuple(r)) for r in self._cur.fetchall()]


class PgConnectionWrapper:
    def __init__(self, raw_conn: Any):
        self._conn = raw_conn

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> PgCursorWrapper:
        pg_sql = _to_pg_sql(sql)
        needs_id = False
        m = re.match(r"^INSERT\s+INTO\s+([a-zA-Z_][a-zA-Z0-9_]*)\b", pg_sql, flags=re.IGNORECASE)
        if m and m.group(1).lower() in _TABLES_WITH_ID and "RETURNING" not in pg_sql.upper():
            pg_sql = pg_sql.rstrip(";") + " RETURNING id"
            needs_id = True
        cur = self._conn.cursor()
        cur.execute(pg_sql, tuple(params) if params else ())
        lastrowid = None
        if needs_id:
            r = cur.fetchone()
            lastrowid = r[0] if r else None
        return PgCursorWrapper(cur, lastrowid=lastrowid)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


def _connect_postgres() -> PgConnectionWrapper:
    if pg_dbapi is None:
        raise RuntimeError("pg8000 is required when DATABASE_URL is set.")
    parsed = urlparse(settings.DATABASE_URL)
    ssl_ctx = ssl.create_default_context()
    raw_conn = pg_dbapi.connect(
        user=unquote(parsed.username or ""),
        password=unquote(parsed.password or ""),
        host=parsed.hostname or "localhost",
        port=parsed.port or 5432,
        database=(parsed.path or "/neondb").lstrip("/"),
        ssl_context=ssl_ctx,
    )
    return PgConnectionWrapper(raw_conn)


def get_connection() -> Any:
    if _is_postgres():
        return _connect_postgres()
    db_path = Path(settings.DATABASE_PATH)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def db_session() -> Iterator[Any]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


_TABLES = [
    ("users", "id {PK}, identifier TEXT NOT NULL UNIQUE, full_name TEXT NOT NULL DEFAULT '', password_hash TEXT NOT NULL DEFAULT '', accepted_terms INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'pending_approval', plan TEXT NOT NULL DEFAULT 'free', subscription_expires_at TEXT, trial_expires_at TEXT, credits_balance INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, approved_at TEXT, study_stage TEXT NOT NULL DEFAULT 'secondary', weekly_xp INTEGER NOT NULL DEFAULT 0, total_xp INTEGER NOT NULL DEFAULT 0, leaderboard_opt_in INTEGER NOT NULL DEFAULT 1, referral_code TEXT NOT NULL DEFAULT '', referred_by TEXT NOT NULL DEFAULT ''"),
    ("otp_codes", "id {PK}, identifier TEXT NOT NULL, code_hash TEXT NOT NULL, expires_at TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, consumed INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL"),
    ("sessions", "token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, device_name TEXT NOT NULL DEFAULT '', expires_at TEXT NOT NULL, created_at TEXT NOT NULL"),
    ("activation_codes", "code TEXT PRIMARY KEY, plan TEXT NOT NULL DEFAULT 'pro', duration_days INTEGER NOT NULL DEFAULT 30, bonus_credits INTEGER NOT NULL DEFAULT 250, max_uses INTEGER NOT NULL DEFAULT 1, used_count INTEGER NOT NULL DEFAULT 0, is_active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL"),
    ("vodafone_cash_payments", "id {PK}, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, amount_egp INTEGER NOT NULL, sender_phone TEXT NOT NULL, reference_code TEXT NOT NULL UNIQUE, note TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending', plan_granted TEXT NOT NULL DEFAULT 'pro', duration_days INTEGER NOT NULL DEFAULT 30, credits_granted INTEGER NOT NULL DEFAULT 250, admin_note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, reviewed_at TEXT"),
    ("credit_transactions", "id {PK}, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, delta INTEGER NOT NULL, reason TEXT NOT NULL, balance_after INTEGER NOT NULL, created_at TEXT NOT NULL"),
    ("ai_messages", "id {PK}, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, role TEXT NOT NULL, content TEXT NOT NULL, model TEXT NOT NULL DEFAULT '', credits_used INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL"),
    ("bot_logs", "id {PK}, platform TEXT NOT NULL, sender_id TEXT NOT NULL, message_text TEXT NOT NULL, reply_text TEXT NOT NULL, created_at TEXT NOT NULL"),
    ("support_tickets", "id {PK}, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, subject TEXT NOT NULL, message TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', admin_reply TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT"),
    ("app_settings", "key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL"),
    ("audit_logs", "id {PK}, actor TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL DEFAULT '', details TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL"),
]


def init_db() -> None:
    is_pg = _is_postgres()
    pk = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    with db_session() as conn:
        for name, cols in _TABLES:
            conn.execute(f"CREATE TABLE IF NOT EXISTS {name} ({cols.format(PK=pk)})")
        migrations = [
            ("study_stage", "TEXT NOT NULL DEFAULT 'secondary'"),
            ("weekly_xp", "INTEGER NOT NULL DEFAULT 0"),
            ("total_xp", "INTEGER NOT NULL DEFAULT 0"),
            ("leaderboard_opt_in", "INTEGER NOT NULL DEFAULT 1"),
            ("referral_code", "TEXT NOT NULL DEFAULT ''"),
            ("referred_by", "TEXT NOT NULL DEFAULT ''"),
        ]
        if is_pg:
            for col, spec in migrations:
                conn.execute(f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {col} {spec}")
        else:
            existing = {r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
            for col, spec in migrations:
                if col not in existing:
                    conn.execute(f"ALTER TABLE users ADD COLUMN {col} {spec}")
