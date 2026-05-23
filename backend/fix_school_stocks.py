from supabase_client import get_supabase
import copy

supabase = get_supabase()

def fix_stocks():
    print("Fetching all school_stocks rows...")
    resp = supabase.table("school_stocks").select("*").execute()
    rows = resp.data or []
    print(f"Found {len(rows)} total rows in school_stocks")

    unisex_rows = []
    for r in rows:
        gender = str(r.get("gender") or "").strip().lower()
        if gender not in ["boy", "girl"]:
            unisex_rows.append(r)

    print(f"Found {len(unisex_rows)} unisex rows (gender is empty or not boy/girl)")

    if not unisex_rows:
        print("No unisex rows to fix!")
        return

    # For each unisex row, we want to:
    # 1. Update the existing row to have gender = 'boy'
    # 2. Insert a new row with identical details but gender = 'girl'
    
    print("\nStarting fix...")
    success_count = 0
    duplicate_count = 0
    
    for r in unisex_rows:
        row_id = r["id"]
        item = r.get("item")
        std = r.get("standard")
        size = r.get("size")
        school_id = r.get("school_id")
        
        print(f"Fixing unisex row: ID={row_id}, School={school_id}, Item={item}, Std={std}, Size={size}")
        
        # 1. Update existing row to 'boy'
        try:
            supabase.table("school_stocks").update({"gender": "boy"}).eq("id", row_id).execute()
            success_count += 1
        except Exception as e:
            print(f"  Error updating row {row_id} to boy: {e}")
            continue

        # 2. Create duplicate row for 'girl'
        new_row = copy.deepcopy(r)
        new_row.pop("id", None)
        new_row.pop("created_at", None)
        new_row.pop("updated_at", None)
        new_row["gender"] = "girl"
        
        try:
            supabase.table("school_stocks").insert(new_row).execute()
            duplicate_count += 1
        except Exception as e:
            print(f"  Error inserting girl duplicate for {item}: {e}")

    print(f"\nFix complete! Updated {success_count} rows to 'boy', inserted {duplicate_count} new rows for 'girl'")

if __name__ == "__main__":
    fix_stocks()
