"""List schools from Supabase (prints id and school_name)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_PATH = os.path.join(ROOT, "backend")
if BACKEND_PATH not in sys.path:
    sys.path.insert(0, BACKEND_PATH)

from supabase_client import get_supabase

def main():
    supabase = get_supabase()
    resp = supabase.table("schools").select("id, school_name").execute()
    rows = resp.data or []
    for r in rows:
        print(r.get("id"), "|", r.get("school_name"))

if __name__ == '__main__':
    main()
