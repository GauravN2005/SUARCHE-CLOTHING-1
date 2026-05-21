"""Show catalog and raw stock rows for a given school."""
import os
import sys
import json
import urllib.request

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


def fetch_catalog_items(school_id):
    url = f"http://127.0.0.1:5000/uniform-catalog/{school_id}"
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.load(resp)
            items = data.get("items") or []
            return items
    except Exception as e:
        print(f"Error fetching catalog: {e}")
        return []


def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/show_school_data.py <school_id>")
        sys.exit(2)
    school_id = sys.argv[1]
    supabase = get_supabase()

    print('\nCatalog items from /uniform-catalog:')
    items = fetch_catalog_items(school_id)
    for it in items:
        print('-', it.get('item_name') or it.get('item'), '| db_field:', it.get('db_field'))

    print('\nRaw stock rows from DB tables:')
    tables = existing_stock_tables(supabase)
    for t in tables:
        print(f'\nTable: {t}')
        try:
            resp = supabase.table(t).select('*').eq('school_id', school_id).execute()
            rows = resp.data or []
        except Exception as e:
            print('  Error reading:', e)
            continue
        if not rows:
            print('  (no rows)')
            continue
        for r in rows:
            print('  -', r.get('item'), '| gender:', r.get('gender'), '| size:', r.get('size'), '| price:', r.get('price'))


if __name__ == '__main__':
    main()
