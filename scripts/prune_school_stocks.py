"""Prune unwanted stock rows for a given school.

Usage:
  python scripts/prune_school_stocks.py --school-name "Unique Internation School Lohegaon, Pune"

This script:
 - finds the school by name (or accepts --school-id)
 - fetches the normalized catalog from the running backend `/uniform-catalog/<school_id>`
 - fetches stock rows from the resolved stock table
 - deletes stock rows for that `school_id` whose normalized item token is NOT present in the catalog
"""
import argparse
import sys
import os
import json
import urllib.request
import urllib.error

# Ensure backend package path is importable
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_PATH = os.path.join(ROOT, "backend")
if BACKEND_PATH not in sys.path:
    sys.path.insert(0, BACKEND_PATH)

from supabase_client import get_supabase


def normalize_token(value: str) -> str:
    import re
    token = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")
    token = re.sub(r"_+", "_", token)
    return token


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
            tokens = {normalize_token(it.get("item_name") or it.get("item") or "") for it in items}
            tokens = {t for t in tokens if t}
            return tokens
    except urllib.error.HTTPError as e:
        print(f"HTTP error fetching catalog: {e}")
    except Exception as e:
        print(f"Error fetching catalog: {e}")
    return set()


def find_school_by_name(supabase, name):
    resp = supabase.table("schools").select("*").execute()
    rows = resp.data or []
    for r in rows:
        if str(r.get("school_name") or "").strip().lower() == name.strip().lower():
            return r.get("id")
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--school-name", help="School name to find")
    parser.add_argument("--school-id", help="School ID (uuid)")
    args = parser.parse_args()

    if not args.school_id and not args.school_name:
        print("Provide --school-id or --school-name")
        sys.exit(2)

    supabase = get_supabase()

    school_id = args.school_id
    if not school_id:
        school_id = find_school_by_name(supabase, args.school_name)
        if not school_id:
            print(f"School not found by name: {args.school_name}")
            sys.exit(1)

    print(f"Pruning stocks for school_id={school_id}")

    stock_tables = existing_stock_tables(supabase)
    if not stock_tables:
        print("No stock table found in Supabase")
        sys.exit(1)

    catalog_tokens = fetch_catalog_items(school_id)
    if not catalog_tokens:
        print("Warning: catalog items empty or could not be fetched; aborting to avoid mass delete")
        sys.exit(1)

    deleted_total = 0
    for stock_table in stock_tables:
        print(f"Checking table: {stock_table}")
        try:
            resp = supabase.table(stock_table).select("item,id").eq("school_id", school_id).execute()
            rows = resp.data or []
        except Exception as e:
            print(f"Error reading stock rows from {stock_table}: {e}")
            rows = []

        to_delete_ids = []
        to_delete_items = []
        for r in rows:
            item = str(r.get("item") or "").strip()
            token = normalize_token(item)
            if token and token not in catalog_tokens:
                rid = r.get("id")
                if rid:
                    to_delete_ids.append(rid)
                else:
                    to_delete_items.append(item)

        print(f"  Found {len(to_delete_ids)} ids and {len(to_delete_items)} items to delete in {stock_table}")

        deleted = 0
        if to_delete_ids:
            for i in range(0, len(to_delete_ids), 200):
                batch = to_delete_ids[i:i+200]
                try:
                    supabase.table(stock_table).delete().in_("id", batch).execute()
                    deleted += len(batch)
                except Exception as e:
                    print(f"  Failed deleting ids batch in {stock_table}: {e}")

        if to_delete_items:
            for i in range(0, len(to_delete_items), 200):
                batch = to_delete_items[i:i+200]
                try:
                    supabase.table(stock_table).delete().in_("item", batch).eq("school_id", school_id).execute()
                    deleted += len(batch)
                except Exception as e:
                    print(f"  Failed deleting items batch in {stock_table}: {e}")

        print(f"  Deleted ~{deleted} rows from {stock_table} for school {school_id}")
        deleted_total += deleted

    print(f"Total deleted ~{deleted_total} rows across {len(stock_tables)} tables for school {school_id}")


if __name__ == "__main__":
    main()
