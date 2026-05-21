"""Remove specific item names for a given school across stock tables.

Usage:
  python scripts/remove_items_for_school.py --school-id <id> --items "Boy Pant,Girl Pant"
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_PATH = os.path.join(ROOT, "backend")
if BACKEND_PATH not in sys.path:
    sys.path.insert(0, BACKEND_PATH)

from supabase_client import get_supabase

def existing_stock_tables(supabase):
    candidates = [
        "school_stocks",
        "stocks",
        "samata_school_unifrom_cost",
        "samata_schools_unifrom_cost",
        "samata_school_uniform_cost",
        "samata_schools_uniform_cost",
    ]
    out = []
    for t in candidates:
        try:
            supabase.table(t).select("*").limit(1).execute()
            out.append(t)
        except Exception:
            continue
    return out

def normalize(s: str) -> str:
    return (s or "").strip().lower()

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--school-id", required=True)
    parser.add_argument("--items", required=True, help="Comma separated item names to remove")
    args = parser.parse_args()

    school_id = args.school_id
    items = [normalize(x) for x in args.items.split(",") if x.strip()]
    if not items:
        print("No items provided")
        sys.exit(2)

    supabase = get_supabase()
    tables = existing_stock_tables(supabase)
    if not tables:
        print("No stock tables found")
        sys.exit(1)

    total_deleted = 0
    for t in tables:
        try:
            resp = supabase.table(t).select("id,item").eq("school_id", school_id).execute()
            rows = resp.data or []
        except Exception as e:
            print(f"Skipping {t}, error reading: {e}")
            continue

        ids_to_delete = []
        for r in rows:
            it = normalize(r.get("item"))
            if it in items:
                if r.get("id"):
                    ids_to_delete.append(r.get("id"))

        if not ids_to_delete:
            print(f"{t}: no matching rows to delete")
            continue

        # delete in batches
        deleted = 0
        for i in range(0, len(ids_to_delete), 200):
            batch = ids_to_delete[i:i+200]
            try:
                supabase.table(t).delete().in_("id", batch).execute()
                deleted += len(batch)
            except Exception as e:
                print(f"Failed deleting batch in {t}: {e}")

        print(f"{t}: deleted {deleted} rows")
        total_deleted += deleted

    print(f"Total deleted: {total_deleted}")

if __name__ == '__main__':
    main()
