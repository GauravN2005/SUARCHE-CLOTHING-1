"""
Database Setup Script for Supabase PostgreSQL.
Loads DATABASE_URL from environment variables (.env) and executes SUPABASE_INIT.sql
to create all required tables, constraints, indexes, triggers, sequences, and RLS.
"""
import os
import sys
import psycopg2
from dotenv import load_dotenv

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
BACKEND_ENV = os.path.join(REPO_ROOT, "backend", ".env")
ROOT_ENV = os.path.join(REPO_ROOT, ".env")
SCHEMA_PATH = os.path.join(REPO_ROOT, "SUPABASE_INIT.sql")

load_dotenv(BACKEND_ENV)
load_dotenv(ROOT_ENV)

DB_URL = os.getenv("DATABASE_URL", "").strip()


def run_migrations():
    if not DB_URL:
        print("ERROR: DATABASE_URL environment variable is not set.", file=sys.stderr)
        sys.exit(1)

    if not os.path.exists(SCHEMA_PATH):
        print(f"ERROR: Schema file not found at {SCHEMA_PATH}", file=sys.stderr)
        sys.exit(1)

    with open(SCHEMA_PATH, "r", encoding="utf-8") as fh:
        sql_script = fh.read()

    host_label = DB_URL.split("@")[-1].split("?")[0]
    print(f"Connecting to Supabase PostgreSQL ({host_label})...")
    conn = psycopg2.connect(DB_URL, connect_timeout=15)
    conn.autocommit = True
    cursor = conn.cursor()

    try:
        cursor.execute(sql_script)
        print("Executed SUPABASE_INIT.sql successfully.")

        cursor.execute("""
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
            ORDER BY table_name;
        """)
        tables = [row[0] for row in cursor.fetchall()]
        print("\nVerified Tables in Public Schema:")
        for t in tables:
            print(f" - {t}")

        cursor.execute("""
            SELECT sequence_name
            FROM information_schema.sequences
            WHERE sequence_schema = 'public'
            ORDER BY sequence_name;
        """)
        sequences = [row[0] for row in cursor.fetchall()]
        print("\nVerified Sequences in Public Schema:")
        for s in sequences:
            print(f" - {s}")
    finally:
        cursor.close()
        conn.close()

    print("\nDatabase setup complete!")


if __name__ == "__main__":
    run_migrations()
