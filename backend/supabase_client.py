"""
Direct Supabase PostgreSQL Client Adapter with Threaded Connection Pooling.
Executes query builder methods (select, insert, update, delete, eq, in_, ilike, order, limit, range, execute)
and raw transactional SQL against Supabase PostgreSQL via psycopg2 connection pool.
"""
import os
import threading
import time
import psycopg2
import psycopg2.extras
from psycopg2.pool import ThreadedConnectionPool

try:
    from .config import DATABASE_URL
except ImportError:
    from config import DATABASE_URL

_DB_POOL = None
_POOL_LOCK = threading.Lock()


def _require_database_url():
    dsn = str(DATABASE_URL or "").strip()
    if not dsn:
        raise RuntimeError(
            "DATABASE_URL is not configured. Set DATABASE_URL to your Supabase PostgreSQL connection string."
        )
    if "sslmode=" not in dsn:
        separator = "&" if "?" in dsn else "?"
        dsn = f"{dsn}{separator}sslmode=require"
    return dsn


def _get_pool():
    global _DB_POOL
    if _DB_POOL is None:
        with _POOL_LOCK:
            if _DB_POOL is None:
                dsn = _require_database_url()
                pool_min = int(os.getenv("DB_POOL_MIN", "1"))
                pool_max = int(os.getenv("DB_POOL_MAX", "20"))
                _DB_POOL = ThreadedConnectionPool(
                    minconn=pool_min,
                    maxconn=pool_max,
                    dsn=dsn,
                    connect_timeout=10,
                    keepalives=1,
                    keepalives_idle=30,
                    keepalives_interval=10,
                    keepalives_count=5,
                )
    return _DB_POOL


def _is_connection_alive(conn):
    if conn is None or getattr(conn, "closed", 1) != 0:
        return False
    try:
        prev_autocommit = conn.autocommit
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("SELECT 1;")
        conn.autocommit = prev_autocommit
        return True
    except Exception:
        return False


def get_connection(retries=100, delay=0.05):
    pool = _get_pool()
    for _ in range(retries):
        conn = None
        try:
            conn = pool.getconn()
        except Exception:
            time.sleep(delay)
            continue

        if conn and _is_connection_alive(conn):
            conn.autocommit = True
            return conn, pool

        # Discard stale/dead connection from the pool and retry
        if conn:
            try:
                pool.putconn(conn, close=True)
            except Exception:
                pass
        time.sleep(delay)

    raise RuntimeError("Supabase database connection pool exhausted; timed out waiting for connection slot")


def release_connection(conn, pool):
    if not conn:
        return
    is_broken = getattr(conn, "closed", 1) != 0
    if not is_broken:
        try:
            if not conn.autocommit:
                conn.rollback()
            conn.autocommit = True
        except Exception:
            is_broken = True

    if pool:
        try:
            pool.putconn(conn, close=is_broken)
            return
        except Exception:
            pass

    try:
        conn.close()
    except Exception:
        pass


def _adapt_value(val):
    if isinstance(val, dict):
        return psycopg2.extras.Json(val)
    return val


class PostgresTableQuery:
    def __init__(self, table_name, db_url):
        self.table_name = table_name
        self.db_url = db_url
        self._select_cols = "*"
        self._where_clauses = []
        self._where_params = []
        self._order_clause = ""
        self._limit_clause = ""
        self._offset_clause = ""
        self._op = "select"
        self._payload = None
        self.data = []

    def select(self, *columns):
        if not columns:
            self._select_cols = "*"
        elif len(columns) == 1:
            self._select_cols = columns[0] or "*"
        else:
            self._select_cols = ", ".join(str(c).strip() for c in columns if str(c).strip())
        return self

    def eq(self, column, value):
        self._where_clauses.append(f"{column} = %s")
        self._where_params.append(value)
        return self

    def ilike(self, column, pattern):
        self._where_clauses.append(f"{column} ILIKE %s")
        self._where_params.append(pattern)
        return self

    def in_(self, column, values):
        if not values:
            self._where_clauses.append("1=0")
        else:
            placeholders = ", ".join(["%s"] * len(values))
            self._where_clauses.append(f"{column} IN ({placeholders})")
            self._where_params.extend(values)
        return self

    def order(self, column, desc=False):
        direction = "DESC" if desc else "ASC"
        self._order_clause = f"ORDER BY {column} {direction}"
        return self

    def limit(self, count):
        self._limit_clause = f"LIMIT {int(count)}"
        return self

    def range(self, start, end):
        limit = (end - start) + 1
        self._limit_clause = f"LIMIT {int(limit)}"
        self._offset_clause = f"OFFSET {int(start)}"
        return self

    def execute(self):
        if self._op == "insert":
            return self._execute_insert()
        if self._op == "update":
            return self._execute_update()
        if self._op == "delete":
            return self._execute_delete()

        conn, pool = get_connection()
        cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

        where_str = (" WHERE " + " AND ".join(self._where_clauses)) if self._where_clauses else ""
        query = (
            f"SELECT {self._select_cols} FROM {self.table_name}"
            f"{where_str} {self._order_clause} {self._limit_clause} {self._offset_clause};"
        )

        try:
            cursor.execute(query, tuple(self._where_params))
            rows = cursor.fetchall()
            self.data = [dict(row) for row in rows]
        except Exception:
            try:
                if not conn.autocommit:
                    conn.rollback()
            except Exception:
                pass
            raise
        finally:
            cursor.close()
            release_connection(conn, pool)

        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def _execute_insert(self):
        payload = self._payload
        records = payload if isinstance(payload, list) else [payload]
        if not records:
            self.data = []
            return self

        columns = list(dict.fromkeys(col for rec in records for col in rec.keys()))
        cols_str = ", ".join(columns)

        conn, pool = get_connection()
        cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        inserted_rows = []
        try:
            if len(records) > 1:
                values_list = [tuple(_adapt_value(rec.get(c)) for c in columns) for rec in records]
                query = f"INSERT INTO {self.table_name} ({cols_str}) VALUES %s RETURNING *;"
                rows = psycopg2.extras.execute_values(cursor, query, values_list, fetch=True)
                inserted_rows = [dict(r) for r in (rows or [])]
            else:
                vals_placeholders = ", ".join(["%s"] * len(columns))
                vals = [_adapt_value(records[0].get(c)) for c in columns]
                query = f"INSERT INTO {self.table_name} ({cols_str}) VALUES ({vals_placeholders}) RETURNING *;"
                cursor.execute(query, tuple(vals))
                row = cursor.fetchone()
                if row:
                    inserted_rows.append(dict(row))
        except Exception:
            try:
                if not conn.autocommit:
                    conn.rollback()
            except Exception:
                pass
            raise
        finally:
            cursor.close()
            release_connection(conn, pool)

        self.data = inserted_rows
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def _execute_update(self):
        payload = self._payload
        conn, pool = get_connection()
        cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

        set_clauses = []
        params = []
        for col, val in payload.items():
            set_clauses.append(f"{col} = %s")
            params.append(_adapt_value(val))

        set_str = ", ".join(set_clauses)
        where_str = (" WHERE " + " AND ".join(self._where_clauses)) if self._where_clauses else ""
        params.extend(self._where_params)

        query = f"UPDATE {self.table_name} SET {set_str}{where_str} RETURNING *;"
        try:
            cursor.execute(query, tuple(params))
            rows = cursor.fetchall()
            self.data = [dict(r) for r in rows]
        except Exception:
            try:
                if not conn.autocommit:
                    conn.rollback()
            except Exception:
                pass
            raise
        finally:
            cursor.close()
            release_connection(conn, pool)

        return self

    def delete(self):
        self._op = "delete"
        return self

    def _execute_delete(self):
        conn, pool = get_connection()
        cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

        where_str = (" WHERE " + " AND ".join(self._where_clauses)) if self._where_clauses else ""
        query = f"DELETE FROM {self.table_name}{where_str} RETURNING *;"
        try:
            cursor.execute(query, tuple(self._where_params))
            rows = cursor.fetchall()
            self.data = [dict(r) for r in rows]
        except Exception:
            try:
                if not conn.autocommit:
                    conn.rollback()
            except Exception:
                pass
            raise
        finally:
            cursor.close()
            release_connection(conn, pool)

        return self


class PostgresSupabaseClient:
    def __init__(self, db_url):
        self.db_url = db_url

    def table(self, table_name):
        return PostgresTableQuery(table_name, self.db_url)


def get_supabase():
    dsn = _require_database_url()
    return PostgresSupabaseClient(dsn)


supabase = get_supabase()
