"""Restore specific item rows for a school from the reference CSV.

Usage:
  python scripts/restore_items_from_reference.py --school-id <id> --items "Boy Pant"

Reads `Pune School MRP.csv` from the repo root and inserts matching rows into the
first available stock table.
"""
import csv
import os
import sys
import argparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_PATH = os.path.join(ROOT, "backend")
REF_CSV = os.path.join(ROOT, "Pune School MRP.csv")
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


def norm(s):
    return (s or "").strip().lower()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--school-id", required=True)
    parser.add_argument("--items", required=True, help="Comma-separated item names to restore")
    args = parser.parse_args()

    if not os.path.exists(REF_CSV):
        print(f"Reference CSV not found: {REF_CSV}")
        sys.exit(1)

    wanted = {norm(x) for x in args.items.split(",") if x.strip()}
    if not wanted:
        print("No item names supplied")
        sys.exit(2)

    supabase = get_supabase()
    tables = existing_stock_tables(supabase)
    if not tables:
        print("No stock table found")
        sys.exit(1)

    rows_to_insert = []
    with open(REF_CSV, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            item = norm(row.get("Item") or row.get("item"))
            if item not in wanted:
                continue
            gender_val = str(row.get("Gender") or row.get("gender") or "").strip().lower()
            if gender_val not in ["boy", "girl"]:
                rows_to_insert.append({
                    "school_id": args.school_id,
                    "standard": str(row.get("Standard") or row.get("standard") or "").strip(),
                    "item": str(row.get("Item") or row.get("item") or "").strip(),
                    "gender": "boy",
                    "size": str(row.get("size") or row.get("Size") or "").strip(),
                    "price": float(str(row.get("Price") or row.get("price") or "0").strip() or 0),
                    "stock": int(float(str(row.get("Stock") or row.get("stock") or "0").strip() or 0)),
                })
                rows_to_insert.append({
                    "school_id": args.school_id,
                    "standard": str(row.get("Standard") or row.get("standard") or "").strip(),
                    "item": str(row.get("Item") or row.get("item") or "").strip(),
                    "gender": "girl",
                    "size": str(row.get("size") or row.get("Size") or "").strip(),
                    "price": float(str(row.get("Price") or row.get("price") or "0").strip() or 0),
                    "stock": int(float(str(row.get("Stock") or row.get("stock") or "0").strip() or 0)),
                })
            else:
                rows_to_insert.append({
                    "school_id": args.school_id,
                    "standard": str(row.get("Standard") or row.get("standard") or "").strip(),
                    "item": str(row.get("Item") or row.get("item") or "").strip(),
                    "gender": gender_val,
                    "size": str(row.get("size") or row.get("Size") or "").strip(),
                    "price": float(str(row.get("Price") or row.get("price") or "0").strip() or 0),
                    "stock": int(float(str(row.get("Stock") or row.get("stock") or "0").strip() or 0)),
                })

    if not rows_to_insert:
        print("No matching rows found in reference CSV")
        sys.exit(1)

    # Use the first resolved stock table.
    table = tables[0]
    print(f"Using table: {table}")

    # Remove any existing rows for the selected items in this school before reinserting.
    for item_name in wanted:
        try:
            supabase.table(table).delete().eq("school_id", args.school_id).eq("item", item_name.title()).execute()
        except Exception:
            try:
                supabase.table(table).delete().eq("school_id", args.school_id).ilike("item", item_name).execute()
            except Exception:
                pass

    inserted = 0
    for i in range(0, len(rows_to_insert), 200):
        batch = rows_to_insert[i:i+200]
        supabase.table(table).insert(batch).execute()
        inserted += len(batch)

    print(f"Inserted {inserted} rows into {table}")


if __name__ == "__main__":
    main()
