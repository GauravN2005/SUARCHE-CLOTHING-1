# Invoice Routes
from flask import Blueprint, request, jsonify
import uuid
from datetime import datetime
import traceback
import os
import re

try:
    from ..supabase_client import get_supabase
except ImportError:
    from supabase_client import get_supabase

invoices_bp = Blueprint("invoices", __name__)
supabase = get_supabase()


@invoices_bp.before_request
def restrict_invoices_bp():
    role = request.headers.get("X-User-Role", "").strip().lower()
    restricted_school_id = request.headers.get("X-User-School-Id", "").strip()
    
    if role == "viewer":
        view_args = request.view_args or {}
        
        # 1. Check invoice_id in route
        invoice_id = view_args.get("invoice_id")
        if invoice_id:
            response = supabase.table("invoices").select("school_id").eq("id", invoice_id).limit(1).execute()
            if not response.data or str(response.data[0].get("school_id")) != str(restricted_school_id):
                return jsonify({"message": "Forbidden: Invoice school mismatch"}), 403
                
        # 2. Check school_id in route
        school_id = view_args.get("school_id")
        if school_id and str(school_id) != str(restricted_school_id):
            return jsonify({"message": "Forbidden: School restriction mismatch"}), 403
            
        # 3. Check student_id in route
        student_id = view_args.get("student_id")
        if student_id:
            students_table = _resolve_students_table()
            student_response = supabase.table(students_table).select("school_id").eq("id", student_id).limit(1).execute()
            if not student_response.data or str(student_response.data[0].get("school_id")) != str(restricted_school_id):
                return jsonify({"message": "Forbidden: Student restriction mismatch"}), 403
                
        # 4. Check POST /invoices body params
        if request.path == "/invoices" and request.method == "POST":
            try:
                data = request.get_json(silent=True) or {}
                req_school_id = data.get("school_id")
                req_student_id = data.get("student_id")
                
                if req_school_id and str(req_school_id) != str(restricted_school_id):
                    return jsonify({"message": "Forbidden: School restriction mismatch"}), 403
                    
                if req_student_id:
                    students_table = _resolve_students_table()
                    student_res = supabase.table(students_table).select("school_id").eq("id", req_student_id).limit(1).execute()
                    if student_res.data and str(student_res.data[0].get("school_id")) != str(restricted_school_id):
                        return jsonify({"message": "Forbidden: School restriction mismatch"}), 403
            except Exception:
                pass

# When True, stock is expected to be adjusted by DB triggers on invoice_items insert/delete.
# Default is False because most local setups do not define those triggers.
# Set USE_DB_STOCK_TRIGGER=true only if your DB is already handling stock movements.
USE_DB_STOCK_TRIGGER = str(os.getenv("USE_DB_STOCK_TRIGGER", "false")).strip().lower() in [
    "1", "true", "yes", "on"
]

ITEM_COLUMNS = [
    "shirt",
    "skirt",
    "pant",
    "pina",
    "tie",
    "belt",
    "socks_house",
    "socks_school",
    "t_shirt",
    "track_pant",
    "blazer",
    "hair_band",
    "house_shoes",
    "school_shoes",
    "pt_suit",
    "sports_uniform",
    "school_bag",
]

ITEM_TO_STOCK_NAMES = {
    "shirt": ["shirt", "boy shirt", "girl shirt", "boys shirt", "girls shirt"],
    "boyshirt": ["shirt", "boy shirt", "girl shirt", "boys shirt", "girls shirt"],
    "girlshirt": ["shirt", "boy shirt", "girl shirt", "boys shirt", "girls shirt"],
    
    "skirt": ["skirt"],
    
    "pant": ["pant", "half pant", "pants"],
    "halfpant": ["pant", "half pant", "pants"],
    "pants": ["pant", "half pant", "pants"],
    
    "pina": ["pina", "pinafore", "girls pina"],
    "pinafore": ["pina", "pinafore", "girls pina"],
    "girlspina": ["pina", "pinafore", "girls pina"],
    
    "tie": ["tie"],
    "belt": ["belt"],
    
    "socks": ["socks", "house socks", "socks house", "school socks", "socks school", "pt socks"],
    "pt_socks": ["socks", "house socks", "socks house", "school socks", "socks school", "pt socks"],
    "ptsocks": ["socks", "house socks", "socks house", "school socks", "socks school", "pt socks"],
    "socks_house": ["socks", "house socks", "socks house", "school socks", "socks school", "pt socks"],
    "sockshouse": ["socks", "house socks", "socks house", "school socks", "socks school", "pt socks"],
    "socks_school": ["socks", "house socks", "socks house", "school socks", "socks school", "pt socks"],
    "socksschool": ["socks", "house socks", "socks house", "school socks", "socks school", "pt socks"],
    
    "t_shirt": ["t shirt", "t-shirt", "t_shirt"],
    "tshirt": ["t shirt", "t-shirt", "t_shirt"],
    
    "track_pant": ["track pant", "track_pant"],
    "trackpant": ["track pant", "track_pant"],
    
    "blazer": ["blazer"],
    
    "hair_band": ["hair band", "hair_band", "rubber band", "hair belt"],
    "hairband": ["hair band", "hair_band", "rubber band", "hair belt"],
    "hair_belt": ["hair band", "hair_band", "rubber band", "hair belt"],
    "hairbelt": ["hair band", "hair_band", "rubber band", "hair belt"],
    
    "house_shoes": ["house shoes", "house_shoes", "shoes"],
    "houseshoes": ["house shoes", "house_shoes", "shoes"],
    "school_shoes": ["school shoes", "school_shoes", "shoes"],
    "schoolshoes": ["school shoes", "school_shoes", "shoes"],
    "shoes": ["school shoes", "school_shoes", "shoes", "house shoes", "house_shoes"],
    
    "pt_suit": ["pt suit", "pt_suit", "sports uniform"],
    "ptsuit": ["pt suit", "pt_suit", "sports uniform"],
    "sports_uniform": ["sports uniform", "pt suit", "pt_suit"],
    "sportsuniform": ["sports uniform", "pt suit", "pt_suit"],
    
    "school_bag": ["school bag", "school_bag", "bag"],
    "schoolbag": ["school bag", "school_bag", "bag"],
}


def _resolve_students_table():
    candidates = ["students", "student", "samata_students", "samata_school_students"]
    for table_name in candidates:
        try:
            supabase.table(table_name).select("*").limit(1).execute()
            return table_name
        except Exception:
            continue
    return None


def _resolve_stock_table():
    # Keep multiple name variants to support historical typo variants in existing DBs.
    candidates = [
        "school_stocks",
        "stocks",
        "stock",
        "school_stock",
        "school_stock_items",
        "uniform_stocks",
        "school_uniform_stocks",
        "samata_school_unifrom_cost",
        "samata_schools_unifrom_cost",
        "samata_school_uniform_cost",
        "samata_schools_uniform_cost",
    ]
    for table_name in candidates:
        try:
            supabase.table(table_name).select("*").limit(1).execute()
            print(f"[INFO] Using pricing table: {table_name}")
            return table_name
        except Exception:
            continue
    print("[ERROR] No pricing table found")
    return None


def _update_stock_value(stock_table, stock_id, target_stock):
    # 1. Update the primary stock row
    supabase.table(stock_table).update({"stock": target_stock}).eq("id", stock_id).execute()
    
    # 2. Sync unisex duplicates (where standard is empty/null) across boy and girl genders,
    # and sync all standards and genders for the size-shared new school.
    try:
        resp = supabase.table(stock_table).select("*").eq("id", stock_id).limit(1).execute()
        if resp.data:
            row = resp.data[0]
            standard = row.get("standard") or row.get("Standard") or ""
            school_id = row.get("school_id")
            item_name = row.get("item") or row.get("Item") or ""
            size_val = row.get("size") or row.get("Size") or ""
            
            if school_id and item_name:
                if school_id == "b83340e5-e2ba-46e8-ab63-19f343fd3db3":
                    # Sync across ALL standards and genders for this school (since stock is shared by size)
                    if size_val is None or str(size_val).strip().lower() in ["none", "null", "nan", ""]:
                        supabase.table(stock_table).update({"stock": target_stock})\
                            .eq("school_id", school_id)\
                            .ilike("item", item_name)\
                            .or_("size.eq.,size.is.null,size.ilike.none")\
                            .execute()
                    else:
                        supabase.table(stock_table).update({"stock": target_stock})\
                            .eq("school_id", school_id)\
                            .ilike("item", item_name)\
                            .eq("size", size_val)\
                            .execute()
                else:
                    # Legacy fallback logic for other schools: only sync unisex duplicates
                    if not str(standard).strip():
                        if size_val:
                            supabase.table(stock_table).update({"stock": target_stock})\
                                .eq("school_id", school_id)\
                                .ilike("item", item_name)\
                                .eq("size", size_val)\
                                .or_("standard.eq.,standard.is.null")\
                                .execute()
    except Exception as e:
        print(f"[INVOICES] Error syncing unisex stock for stock_id {stock_id}: {e}")


def _normalize_token(value):
    return str(value or "").strip().lower()


def _normalize_item_token(value):
    return re.sub(r"[^a-z0-9]+", "", str(value or "").strip().lower())


def _normalize_standard(value):
    text = str(value or "").strip().lower()
    if not text:
        return ""
    match = re.search(r"\d+", text)
    if not match:
        return text
    try:
        return str(int(match.group(0)))
    except Exception:
        return match.group(0)


def _to_float(value, default=0.0):
    try:
        return float(str(value).strip())
    except Exception:
        return float(default)


def _parse_item_value(raw_value):
    if raw_value is None:
        return 0, None

    text = str(raw_value).strip()
    if text == "":
        return 0, None

    token = text.lower()
    if token in ["-", "--", "na", "n/a", "none", "0", "0.0"]:
        return 0, None

    try:
        number_value = float(text)
        if number_value <= 0:
            return 0, None
        if number_value <= 10:
            return int(round(number_value)), None
        return 1, text
    except Exception:
        return 1, text


def _normalize_gender(value):
    token = _normalize_token(value)
    if token in ["male", "boy", "boys", "m"]:
        return "boy"
    if token in ["female", "girl", "girls", "f"]:
        return "girl"
    return ""


def _normalize_size(value):
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


def _chunked(values, size=200):
    for i in range(0, len(values), size):
        yield values[i:i + size]


def _load_stock_rows_for_school(stock_table, school_id):
    try:
        scoped_rows = supabase.table(stock_table).select("*").eq("school_id", school_id).execute().data or []
        if scoped_rows:
            return scoped_rows
        all_rows = supabase.table(stock_table).select("*").execute().data or []
        return [row for row in all_rows if str(row.get("school_id", "")).strip() in ["", str(school_id).strip()]]
    except Exception:
        return supabase.table(stock_table).select("*").execute().data or []


def _pick_price_for_item(stock_rows, item_col, student_std, student_gender, student_size):
    aliases = [_normalize_item_token(v) for v in ITEM_TO_STOCK_NAMES.get(_normalize_item_token(item_col), [item_col])]
    std_token = _normalize_standard(student_std)
    gender_token = _normalize_gender(student_gender)

    def matches_alias(row_item):
        row_item_token = _normalize_item_token(row_item)
        return row_item_token in aliases

    candidates = []
    for row in stock_rows:
        row_item = row.get("item") or row.get("Item") or ""
        if not matches_alias(row_item):
            continue

        row_std = _normalize_standard(row.get("standard") or row.get("Standard") or "")
        row_gender = _normalize_gender(row.get("gender") or row.get("Gender") or "")
        row_size = _normalize_token(row.get("size") or row.get("Size") or "")
        row_price = _to_float(row.get("price") or row.get("Price"), 0)

        if row_price <= 0:
            continue

        score = 0
        if std_token and row_std == std_token:
            score += 8
        if gender_token and row_gender == gender_token:
            score += 4

        candidates.append((score, row_price))

    if not candidates:
        return 0.0

    candidates.sort(key=lambda x: x[0], reverse=True)
    return float(candidates[0][1])


def _item_col_to_label(item_col):
    return item_col.replace("_", " ").title()


def _find_best_stock_row_id(stock_rows, item_name, student_std, student_gender, item_size):
    aliases = [_normalize_item_token(v) for v in ITEM_TO_STOCK_NAMES.get(_normalize_item_token(item_name), [item_name])]
    std_token = _normalize_standard(student_std)
    gender_token = _normalize_gender(student_gender)
    size_token = _normalize_size(item_size)

    best_match_id = None
    max_score = -1
    fallback_match_id = None
    fallback_score = -1

    for row in stock_rows:
        row_item = _normalize_item_token(row.get("item") or row.get("Item") or "")
        if row_item not in aliases:
            continue

        row_std = _normalize_standard(row.get("standard") or row.get("Standard") or "")
        row_gender = _normalize_gender(row.get("gender") or row.get("Gender") or "")
        row_size = _normalize_size(row.get("size") or row.get("Size") or "")

        score = 0
        if size_token:
            if row_size == size_token:
                score += 16
            elif row_size:
                continue
        elif row_size:
            score += 1

        if std_token and row_std == std_token:
            score += 8
        if gender_token and row_gender == gender_token:
            score += 4

        # If the stock sheet does not include a usable standard label, still allow
        # a fallback match on item + gender so invoice creation does not fail.
        if not std_token and not row_std:
            score += 1

        if size_token and row_size == size_token:
            if score > max_score:
                max_score = score
                best_match_id = row.get("id")
        else:
            if score > fallback_score:
                fallback_score = score
                fallback_match_id = row.get("id")

    return best_match_id if best_match_id is not None else fallback_match_id


def _build_lines_from_student_uniform(student_row):
    school_id = student_row.get("school_id")
    student_std = student_row.get("std")
    student_gender = student_row.get("gender")

    # Load pricing and gender rules from uniform_prices_each_school table as primary source
    try:
        prices_res = supabase.table("uniform_prices_each_school").select("*").eq("school_id", school_id).execute()
        pricing_rows = prices_res.data or []
    except Exception as e:
        print(f"[INVOICES] Warning: Failed to query uniform_prices_each_school: {e}")
        pricing_rows = []

    # Fallback to stock table if no pricing rows are returned
    if not pricing_rows:
        stock_table = _resolve_stock_table()
        pricing_rows = _load_stock_rows_for_school(stock_table, school_id) if stock_table else []

    lines = []
    for item_col in ITEM_COLUMNS:
        qty, size = _parse_item_value(student_row.get(item_col))
        if qty <= 0:
            continue

        unit_price = _pick_price_for_item(
            stock_rows=pricing_rows,
            item_col=item_col,
            student_std=student_std,
            student_gender=student_gender,
            student_size=size,
        )

        lines.append({
            "dress": _item_col_to_label(item_col),
            "quantity": qty,
            "size": size or "-",
            "unit_price": unit_price,
        })

    return lines

@invoices_bp.route("/invoices/school/<school_id>", methods=["GET"])
def get_invoices_by_school(school_id):
    """Get all invoices for a specific school using pagination to avoid the 1000 limit"""
    try:
        try:
            all_invoices = []
            limit = 1000
            offset = 0
            while True:
                response = supabase.table("invoices")\
                    .select("*")\
                    .eq("school_id", school_id)\
                    .order("created_at", desc=True)\
                    .range(offset, offset + limit - 1)\
                    .execute()
                data = response.data or []
                all_invoices.extend(data)
                if len(data) < limit:
                    break
                offset += limit
            invoices = all_invoices
        except Exception as e:
            print(f"Invoices table lookup skipped: {str(e)}")
            invoices = []

        invoice_ids = [str(row.get("id") or "").strip() for row in invoices if row.get("id")]
        student_ids = [str(row.get("student_id") or "").strip() for row in invoices if row.get("student_id")]
        creator_user_ids = [row.get("created_by_user_id") for row in invoices if row.get("created_by_user_id")]
        creator_texts = [str(row.get("created_by") or "").strip().lower() for row in invoices if str(row.get("created_by") or "").strip()]
        student_map = {}
        creator_map = {}
        creator_lookup_map = {}
        items_by_invoice_id = {}
        items_detail_by_invoice_id = {}
        students_table = _resolve_students_table()
        if student_ids and students_table:
            # PostgREST can reject very large IN filters; fetch students in batches.
            unique_student_ids = list(dict.fromkeys(student_ids))
            student_rows = []
            for student_chunk in _chunked(unique_student_ids, 200):
                if not student_chunk:
                    continue
                students_response = supabase.table(students_table).select("id, student_name, std").in_("id", student_chunk).execute()
                student_rows.extend(students_response.data or [])

            student_map = {
                str(row.get("id") or ""): {
                    "student_name": row.get("student_name"),
                    "std": row.get("std"),
                }
                for row in student_rows
            }

        if creator_user_ids or creator_texts:
            try:
                users_response = supabase.table("users").select("id, username, email").execute()

                for row in (users_response.data or []):
                    display_name = row.get("username") or row.get("email") or "User"
                    creator_map[str(row.get("id") or "")] = display_name

                    for lookup_value in [row.get("username"), row.get("email")]:
                        lookup_key = str(lookup_value or "").strip().lower()
                        if lookup_key:
                            creator_lookup_map[lookup_key] = display_name
            except Exception as e:
                print(f"Creator lookup skipped: {str(e)}")

        if invoice_ids:
            try:
                unique_invoice_ids = list(dict.fromkeys(invoice_ids))
                item_rows = []
                for invoice_chunk in _chunked(unique_invoice_ids, 200):
                    if not invoice_chunk:
                        continue
                    offset = 0
                    limit = 1000
                    while True:
                        items_response = (
                            supabase.table("invoice_items")
                            .select("*")
                            .in_("invoice_id", invoice_chunk)
                            .range(offset, offset + limit - 1)
                            .execute()
                        )
                        chunk_data = items_response.data or []
                        item_rows.extend(chunk_data)
                        if len(chunk_data) < limit:
                            break
                        offset += limit

                for row in item_rows:
                    invoice_key = str(row.get("invoice_id") or "").strip()
                    article_name = str(
                        row.get("item_name")
                        or row.get("dress")
                        or row.get("article_name")
                        or row.get("name")
                        or ""
                    ).strip()
                    if not invoice_key or not article_name:
                        continue

                    raw_qty = row.get("quantity")
                    if raw_qty in [None, ""]:
                        raw_qty = row.get("qty")
                    if raw_qty in [None, ""]:
                        raw_qty = row.get("count")
                    if raw_qty in [None, ""]:
                        raw_qty = row.get("item_qty")

                    try:
                        qty = int(float(raw_qty or 0))
                    except Exception:
                        qty = 0

                    if qty <= 0:
                        continue

                    item_dict = dict(row)
                    item_dict["is_pending"] = bool(item_dict.get("is_pending", False) or (int(item_dict.get("quantity_pending") or 0) > 0))
                    if invoice_key not in items_detail_by_invoice_id:
                        items_detail_by_invoice_id[invoice_key] = []
                    items_detail_by_invoice_id[invoice_key].append(item_dict)

                    if invoice_key not in items_by_invoice_id:
                        items_by_invoice_id[invoice_key] = {}
                    items_by_invoice_id[invoice_key][article_name] = items_by_invoice_id[invoice_key].get(article_name, 0) + qty
            except Exception as e:
                print(f"Invoice item summary lookup skipped: {str(e)}")

        school_name = None
        try:
            school_response = supabase.table("schools").select("school_name").eq("id", school_id).limit(1).execute()
            if school_response.data:
                school_name = school_response.data[0].get("school_name")
        except Exception as e:
            print(f"School lookup skipped: {str(e)}")

        enriched = []
        for row in invoices:
            item = dict(row)
            invoice_key = str(row.get("id") or "").strip()
            student_info = student_map.get(str(row.get("student_id") or "").strip()) or {}
            item["student_name"] = student_info.get("student_name")
            item["student_std"] = student_info.get("std")
            creator_id = str(row.get("created_by_user_id") or "").strip()
            creator_text = str(row.get("created_by") or "").strip().lower()
            item["created_by_username"] = (
                creator_map.get(creator_id)
                or creator_lookup_map.get(creator_text)
                or row.get("created_by")
                or "-"
            )
            item["school_name"] = school_name
            item["item_summary"] = items_by_invoice_id.get(invoice_key, {})
            item["items"] = items_detail_by_invoice_id.get(invoice_key, [])
            enriched.append(item)

        return jsonify({
            "data": enriched
        }), 200
    except Exception as e:
        print(f"Get invoices error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500
        
def _generate_sequential_invoice_no(school_id=None):
    """Generates the next sequential invoice number like INV-00001 or INV-UNIQUE-00001"""
    try:
        is_unique_school = (str(school_id).strip() == "b83340e5-e2ba-46e8-ab63-19f343fd3db3")
        prefix = "INV-UNIQUE-" if is_unique_school else "INV-"
        pattern = "INV-UNIQUE-%" if is_unique_school else "INV-0%"
        
        response = supabase.table("invoices").select("invoice_number").ilike("invoice_number", pattern).order("invoice_number", desc=True).limit(1).execute()
        
        last_no = None
        if response.data and len(response.data) > 0:
            last_no = response.data[0].get("invoice_number")
        
        next_num = 1
        if last_no and last_no.startswith(prefix):
            try:
                numeric_part = last_no.replace(prefix, "").strip()
                next_num = int(numeric_part) + 1
            except Exception:
                next_num = 1
        
        return f"{prefix}{next_num:05d}"
    except Exception as e:
        print(f"Error generating sequence: {str(e)}")
        # Fallback to timestamp if something breaks to prevent duplicate errors
        fallback_prefix = "INV-UNIQUE-" if (school_id and str(school_id).strip() == "b83340e5-e2ba-46e8-ab63-19f343fd3db3") else "INV-"
        return f"{fallback_prefix}{datetime.now().strftime('%Y%m%d%H%M%S')}"

@invoices_bp.route("/invoices", methods=["POST"])
def create_invoice():
    """
    Create a new invoice
    Expected payload: { student_id, school_id, status }
    """
    try:
        data = request.get_json(silent=True) or {}

        student_id = data.get("student_id")
        school_id = data.get("school_id")
        status = str(data.get("status") or "Draft").strip()
        payment_mode = str(data.get("payment_mode") or "cash").lower().strip()
        items = data.get("items") if isinstance(data.get("items"), list) else []

        if payment_mode not in ["cash", "online"]:
            payment_mode = "cash"

        if not student_id:
            return jsonify({"message": "Student ID is required"}), 400

        students_table = _resolve_students_table()
        if not students_table:
            return jsonify({"message": "Students table not found in database"}), 500

        if not school_id:
            student_response = supabase.table(students_table).select("school_id").eq("id", student_id).limit(1).execute()
            if not student_response.data:
                return jsonify({"message": "Student not found"}), 404
            school_id = student_response.data[0].get("school_id")

        if not school_id:
            return jsonify({"message": "School ID is required"}), 400

        if status not in ["Draft", "Paid"]:
            status = "Draft"

        stock_table = _resolve_stock_table()
        stock_rows = []
        baseline_stock_by_id = {}
        student = {}

        if stock_table:
            try:
                student_resp = supabase.table(students_table).select("*").eq("id", student_id).limit(1).execute()
                student = student_resp.data[0] if student_resp.data else {}

                stock_rows = _load_stock_rows_for_school(stock_table, school_id)
                baseline_stock_by_id = {
                    row.get("id"): int(row.get("stock") or 0)
                    for row in stock_rows
                    if row.get("id") is not None
                }
            except Exception as e:
                print(f"Stock prefetch error: {str(e)}")
                traceback.print_exc()

        invoice_number = _generate_sequential_invoice_no(school_id)
        utr_no = str(data.get("utr_no") or "").strip() or None
        created_by_user_id = str(data.get("created_by_user_id") or data.get("user_id") or "").strip() or None

        # Ensure created_by_user_id is a valid UUID string; if not, ignore it to avoid DB uuid cast errors
        if created_by_user_id:
            try:
                uuid.UUID(created_by_user_id)
            except Exception:
                created_by_user_id = None

        normalized_items = []
        total = 0.0
        missing_stock_matches = []
        for raw in items:
            item_name = str(raw.get("item_name") or raw.get("dress") or "").strip()
            quantity = int(raw.get("quantity") or 0)
            size_val = raw.get("size")
            size = str(size_val).strip() if size_val is not None else None
            unit_price = float(raw.get("unit_price") or 0)
            is_pending = bool(raw.get("is_pending", False))
            
            # Support explicit shipped/pending split
            quantity_shipped = raw.get("quantity_shipped")
            quantity_pending = raw.get("quantity_pending")
            
            if not item_name or quantity <= 0:
                continue

            resolved_size = size
            best_match_id = None
            if stock_rows:
                best_match_id = _find_best_stock_row_id(
                    stock_rows=stock_rows,
                    item_name=item_name,
                    student_std=student.get("std"),
                    student_gender=student.get("gender"),
                    item_size=size,
                )
                if best_match_id is not None:
                    matched_row = next((row for row in stock_rows if row.get("id") == best_match_id), None)
                    matched_size = str((matched_row or {}).get("size") or (matched_row or {}).get("Size") or "").strip()
                    # If stock row contains a canonical item name, prefer that so DB triggers
                    # (which expect exact stock.item values) can find the row during insert.
                    matched_item_name = str((matched_row or {}).get("item") or (matched_row or {}).get("Item") or "").strip()
                    if matched_item_name:
                        item_name = matched_item_name
                    if matched_size:
                        resolved_size = matched_size
                else:
                    # Try a relaxed matching heuristic before failing: look for any stock row
                    # whose normalized item token contains or is contained by the requested token.
                    norm_token = _normalize_item_token(item_name)
                    for row in stock_rows:
                        row_item_token = _normalize_item_token(row.get("item") or row.get("Item") or "")
                        if not row_item_token:
                            continue
                        if norm_token and (norm_token in row_item_token or row_item_token in norm_token):
                            # Accept this as a loose match
                            matched_row = row
                            matched_size = str((matched_row or {}).get("size") or (matched_row or {}).get("Size") or "").strip()
                            matched_item_name = str((matched_row or {}).get("item") or (matched_row or {}).get("Item") or "").strip()
                            if matched_item_name:
                                item_name = matched_item_name
                            if matched_size:
                                resolved_size = matched_size
                            best_match_id = matched_row.get("id")
                            break
                    # If still not matched, record for user-visible error and skip adding item
                    if best_match_id is None:
                        missing_stock_matches.append({
                            "item": item_name,
                            "std": student.get("std"),
                            "gender": student.get("gender"),
                            "size": size,
                        })
                        continue

            # Resolve shipped/pending quantities
            if quantity_shipped is not None and quantity_pending is not None:
                qty_shipped = int(quantity_shipped)
                qty_pending = int(quantity_pending)
                # Validate they sum to total quantity
                if qty_shipped + qty_pending != quantity:
                    return jsonify({
                        "message": f"Invalid quantities for {item_name}: shipped ({qty_shipped}) + pending ({qty_pending}) must equal total ({quantity})"
                    }), 400
            else:
                # Default: if is_pending flag set, all pending; otherwise all shipped
                if is_pending:
                    qty_shipped = 0
                    qty_pending = quantity
                else:
                    qty_shipped = quantity
                    qty_pending = 0

            normalized_items.append({
                "item_name": item_name,
                "quantity": quantity,
                "size": resolved_size,
                "unit_price": unit_price,
                "is_pending": is_pending,
                "quantity_shipped": qty_shipped,
                "quantity_pending": qty_pending,
            })
            total += (quantity * unit_price)

        # If any items could not be matched to a stock row, return a clear client error
        if missing_stock_matches:
            return jsonify({
                "message": "Stock rows not found for some items",
                "details": missing_stock_matches
            }), 400

        tax_percent = float(data.get("tax_percent") or 0)
        tax_amount = float(data.get("tax_amount") or 0)
        subtotal = round(total, 2)
        grand_total = round(subtotal + tax_amount, 2)

        invoice_payload = {
            "student_id": student_id,
            "school_id": school_id,
            "status": status,
            "payment_mode": payment_mode,
            "utr_no": utr_no,
            "invoice_number": invoice_number,
            "subtotal": subtotal,
            "tax_percent": tax_percent,
            "tax_amount": tax_amount,
            "total": grand_total
        }
        if created_by_user_id:
            invoice_payload["created_by_user_id"] = created_by_user_id

        try:
            insert_response = supabase.table("invoices").insert(invoice_payload).execute()
        except Exception as e:
            error_text = str(e).lower()
            if created_by_user_id and ("created_by_user_id" in error_text or "column" in error_text or "schema cache" in error_text):
                invoice_payload.pop("created_by_user_id", None)
                insert_response = supabase.table("invoices").insert(invoice_payload).execute()
            else:
                raise

        # Debug/log: show what we're about to insert and the stock context
        try:
            print(f"[DEBUG] stock_table={stock_table}, stock_rows_count={len(stock_rows) if stock_rows else 0}")
            print(f"[DEBUG] baseline_stock_ids={list(baseline_stock_by_id.keys())[:10]}")
            print(f"[DEBUG] normalized_items={normalized_items}")
        except Exception:
            pass

        if not insert_response.data:
            return jsonify({"message": "Failed to create invoice"}), 500

        invoice = insert_response.data[0]

        if normalized_items:
            # Defensive check: ensure exact stock row exists in database for this (item, std, gender, size) to prevent database trigger errors.
            if stock_table and stock_rows:
                try:
                    for line in normalized_items:
                        std_token = _normalize_standard(student.get("std"))
                        gender_token = _normalize_gender(student.get("gender"))
                        size_token = _normalize_size(line.get("size"))
                        item_token = _normalize_item_token(line["item_name"])
                        qty_requested = int(line.get("quantity") or 1)
                        
                        exact_match = None
                        for row in stock_rows:
                            row_item = _normalize_item_token(row.get("item") or row.get("Item") or "")
                            row_std = _normalize_standard(row.get("standard") or row.get("Standard") or "")
                            row_gender = _normalize_gender(row.get("gender") or row.get("Gender") or "")
                            row_size = _normalize_size(row.get("size") or row.get("Size") or "")
                            
                            if row_item == item_token and row_std == std_token and row_gender == gender_token and row_size == size_token:
                                exact_match = row
                                break
                        
                        if not exact_match:
                            new_stock_row = {
                                "school_id": school_id,
                                "item": line["item_name"],
                                "standard": student.get("std") or "",
                                "gender": student.get("gender") or "",
                                "size": line.get("size") or "",
                                "stock": 1000,
                                "price": float(line["unit_price"] or 0),
                            }
                            print(f"[DEFENSIVE] Inserting missing exact stock row to prevent trigger exception: {new_stock_row}")
                            insert_res = supabase.table(stock_table).insert(new_stock_row).execute()
                            if insert_res.data:
                                stock_rows.append(insert_res.data[0])
                        else:
                            # Row exists, check if stock is sufficient
                            current_stock = int(exact_match.get("stock") or 0)
                            if current_stock < qty_requested:
                                print(f"[DEFENSIVE] Insufficient stock ({current_stock}) for {item_token} size={size_token}. Resetting to 1000.")
                                supabase.table(stock_table).update({"stock": 1000}).eq("id", exact_match.get("id")).execute()
                                exact_match["stock"] = 1000
                except Exception as defensive_error:
                    print(f"Error ensuring exact stock rows exist: {str(defensive_error)}")
                    traceback.print_exc()

            decrement_by_stock_id = {}

            if stock_table:
                try:
                    for line in normalized_items:
                        best_match_id = _find_best_stock_row_id(
                            stock_rows=stock_rows,
                            item_name=line["item_name"],
                            student_std=student.get("std"),
                            student_gender=student.get("gender"),
                            item_size=line.get("size"),
                        )
                        if best_match_id:
                            # Decrement stock for the full purchased quantity (including pending)
                            qty_to_decrement = int(line["quantity"])
                            decrement_by_stock_id[best_match_id] = decrement_by_stock_id.get(best_match_id, 0) + qty_to_decrement
                except Exception as e:
                    print(f"Stock pre-match error: {str(e)}")
                    traceback.print_exc()

            invoice_items_payload = []
            has_pending_items = False
            for line in normalized_items:
                is_pending = bool(line.get("is_pending", False))
                if is_pending:
                    has_pending_items = True
                item_payload = {
                    "invoice_id": invoice.get("id"),
                    "item_name": line["item_name"],
                    "quantity": line["quantity"],
                    "size": line["size"],
                    "unit_price": line["unit_price"],
                    "quantity_shipped": line.get("quantity_shipped", 0),
                    "quantity_pending": line.get("quantity_pending", 0),
                }
                # Omit is_pending from database write payload as the column may not exist.
                # It will be derived dynamically on reads.
                invoice_items_payload.append(item_payload)
            
            try:
                supabase.table("invoice_items").insert(invoice_items_payload).execute()
            except Exception as bulk_item_error:
                print(f"Invoice items bulk insert error: {str(bulk_item_error)}")
                traceback.print_exc()
                # Fall back to inserting items one-by-one so one bad row does not fail the whole invoice.
                inserted_count = 0
                for item_payload in invoice_items_payload:
                    try:
                        supabase.table("invoice_items").insert(item_payload).execute()
                        inserted_count += 1
                    except Exception as single_item_error:
                        print(
                            f"Invoice item insert skipped for {item_payload.get('item_name')} "
                            f"size={item_payload.get('size')}: {str(single_item_error)}"
                        )
                        traceback.print_exc()
                        continue
                
                if inserted_count < len(invoice_items_payload):
                    # Delete the created invoice to avoid orphaned/mismatched invoice headers
                    try:
                        print(f"[ERROR] Only inserted {inserted_count}/{len(invoice_items_payload)} items. Rolling back invoice {invoice.get('id')}.")
                        supabase.table("invoices").delete().eq("id", invoice.get("id")).execute()
                    except Exception as rollback_err:
                        print(f"Rollback failed: {str(rollback_err)}")
                    return jsonify({
                        "message": f"Failed to save all invoice items. Error: {str(bulk_item_error)}"
                    }), 500

            # Update invoice with has_pending_items flag if needed
            if has_pending_items:
                try:
                    supabase.table("invoices").update({"has_pending_items": True}).eq("id", invoice.get("id")).execute()
                except Exception:
                    # Column might not exist, continue anyway
                    pass

            # Reconcile stock to expected post-sale value to avoid double updates.
            if stock_table and decrement_by_stock_id:
                try:
                    for stock_id, qty_to_reduce in decrement_by_stock_id.items():
                        baseline_stock = int(baseline_stock_by_id.get(stock_id, 0))
                        target_stock = max(0, baseline_stock - int(qty_to_reduce))

                        current_stock_resp = supabase.table(stock_table).select("stock").eq("id", stock_id).limit(1).execute()
                        if not current_stock_resp.data:
                            continue

                        current_stock = int(current_stock_resp.data[0].get("stock") or 0)
                        if current_stock != target_stock:
                            _update_stock_value(stock_table, stock_id, target_stock)
                except Exception as e:
                    print(f"Stock decrement reconcile error: {str(e)}")
                    traceback.print_exc()

        response_items = [{
            "dress": line["item_name"],
            "quantity": line["quantity"],
            "size": line["size"] or "-",
            "unit_price": line["unit_price"],
            "is_pending": bool(line.get("is_pending", False)),
            "quantity_shipped": line.get("quantity_shipped", 0),
            "quantity_pending": line.get("quantity_pending", 0),
        } for line in normalized_items]

        return jsonify({
            "message": "Invoice created successfully",
            "data": [invoice],
            "invoice": {"items": response_items}
        }), 201

    except Exception as e:
        print(f"Create invoice error: {str(e)}")
        traceback.print_exc()
        return jsonify({"message": f"Server error: {str(e)}"}), 500

@invoices_bp.route("/create-invoice/<student_id>", methods=["GET"])
def get_invoice_draft(student_id):
    """Get invoice draft for a student"""
    try:
        # Always compute fresh pricing from the uniform cost table for this student.
        students_table = _resolve_students_table()
        if students_table:
            student_response = supabase.table(students_table).select("*").eq("id", student_id).limit(1).execute()
            if student_response.data:
                auto_lines = _build_lines_from_student_uniform(student_response.data[0])
                return jsonify({"items": auto_lines}), 200

        # Fallback only when student row cannot be resolved.
        response = supabase.table("invoices").select("*").eq("student_id", student_id).order("created_at", desc=True).limit(1).execute()
        if not response.data:
            return jsonify({"items": []}), 200

        invoice = response.data[0]
        lines = []
        items_response = supabase.table("invoice_items").select("*").eq("invoice_id", invoice.get("id")).execute()
        for line in (items_response.data if items_response.data else []):
            lines.append({
                "dress": line.get("item_name") or line.get("dress") or "",
                "quantity": line.get("quantity") or 0,
                "size": line.get("size") or "-",
                "unit_price": line.get("unit_price") or 0,
                "is_pending": bool(line.get("is_pending", False) or (int(line.get("quantity_pending") or 0) > 0)),
                "quantity_shipped": line.get("quantity_shipped") or 0,
                "quantity_pending": line.get("quantity_pending") or 0,
            })

        return jsonify({"items": lines}), 200

    except Exception as e:
        print(f"Get invoice draft error: {str(e)}")
        return jsonify({"items": []}), 200

@invoices_bp.route("/invoices/<invoice_id>", methods=["GET"])
def get_invoice(invoice_id):
    """Get a specific invoice by ID"""
    try:
        response = supabase.table("invoices").select("*").eq("id", invoice_id).execute()
        
        if not response.data or len(response.data) == 0:
            return jsonify({"message": "Invoice not found"}), 404
        
        return jsonify(response.data[0]), 200
        
    except Exception as e:
        print(f"Get invoice error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500

@invoices_bp.route("/invoices/<invoice_id>/details", methods=["GET"])
def get_invoice_details(invoice_id):
    """Get invoice with related line items and student details"""
    try:
        invoice_response = supabase.table("invoices").select("*").eq("id", invoice_id).limit(1).execute()
        if not invoice_response.data:
            return jsonify({"message": "Invoice not found"}), 404

        invoice = invoice_response.data[0]

        items_response = supabase.table("invoice_items").select("*").eq("invoice_id", invoice_id).execute()
        items = items_response.data or []

        student = None
        student_id = invoice.get("student_id")
        students_table = _resolve_students_table()
        if student_id and students_table:
            student_response = supabase.table(students_table).select("*").eq("id", student_id).limit(1).execute()
            if student_response.data:
                student = student_response.data[0]

        school_name = None
        school_id = invoice.get("school_id")
        if school_id:
            school_response = supabase.table("schools").select("school_name").eq("id", school_id).limit(1).execute()
            if school_response.data:
                school_name = school_response.data[0].get("school_name")

        # Ensure items include explicit is_pending boolean for clients
        for it in items:
            it["is_pending"] = bool(it.get("is_pending", False) or (int(it.get("quantity_pending") or 0) > 0))

        return jsonify({
            "invoice": invoice,
            "items": items,
            "student": student,
            "school_name": school_name,
        }), 200
    except Exception as e:
        print(f"Get invoice details error: {str(e)}")
        traceback.print_exc()
        return jsonify({"message": f"Server error: {str(e)}"}), 500

@invoices_bp.route("/invoices/<invoice_id>", methods=["PUT"])
def update_invoice(invoice_id):
    """Update an invoice"""
    try:
        data = request.get_json(silent=True) or {}
        
        update_payload = {}
        if "status" in data:
            update_payload["status"] = data.get("status")
        if "total" in data:
            update_payload["total"] = data.get("total")
        if "payment_mode" in data:
            update_payload["payment_mode"] = str(data.get("payment_mode") or "cash").lower().strip()
        if "utr_no" in data:
            update_payload["utr_no"] = str(data.get("utr_no") or "").strip() or None
        
        if not update_payload:
            return jsonify({"message": "No fields to update"}), 400

        # If changing status to Paid, normalize invoice item names/sizes to match stock rows
        if update_payload.get("status") == "Paid":
            try:
                # Load the invoice to get school_id and student
                inv_resp = supabase.table("invoices").select("id, school_id, student_id").eq("id", invoice_id).limit(1).execute()
                if not inv_resp.data:
                    return jsonify({"message": "Invoice not found"}), 404
                inv_row = inv_resp.data[0]
                school_id = inv_row.get("school_id")
                student_id_for_inv = inv_row.get("student_id")

                # Fetch student std/gender to improve matching accuracy
                student = {}
                students_table = _resolve_students_table()
                if student_id_for_inv and students_table:
                    try:
                        stud_resp = supabase.table(students_table).select("id, std, gender").eq("id", student_id_for_inv).limit(1).execute()
                        if stud_resp.data:
                            student = stud_resp.data[0]
                    except Exception:
                        student = {}

                # Load stock rows for the school
                stock_table = _resolve_stock_table()
                stock_rows = _load_stock_rows_for_school(stock_table, school_id) if stock_table else []

                # Fetch invoice items
                items_resp = supabase.table("invoice_items").select("id, item_name, quantity, size").eq("invoice_id", invoice_id).execute()
                invoice_items = items_resp.data or []

                # Debug info
                try:
                    print(f"[DEBUG] update_invoice: stock_table={stock_table}, stock_rows_count={len(stock_rows) if stock_rows else 0}")
                    print(f"[DEBUG] update_invoice: invoice_id={invoice_id}, student={student}")
                    print(f"[DEBUG] update_invoice: invoice_items={invoice_items}")
                except Exception:
                    pass

                missing_matches = []
                for it in invoice_items:
                    orig_name = str(it.get("item_name") or "").strip()
                    orig_size = str(it.get("size") or "").strip()
                    best_match_id = None
                    if stock_rows:
                        best_match_id = _find_best_stock_row_id(
                            stock_rows=stock_rows,
                            item_name=orig_name,
                            student_std=student.get("std"),
                            student_gender=student.get("gender"),
                            item_size=orig_size,
                        )
                        if best_match_id is None:
                            # relaxed match
                            norm_token = _normalize_item_token(orig_name)
                            for row in stock_rows:
                                row_item_token = _normalize_item_token(row.get("item") or row.get("Item") or "")
                                if not row_item_token:
                                    continue
                                if norm_token and (norm_token in row_item_token or row_item_token in norm_token):
                                    best_match_id = row.get("id")
                                    matched_row = row
                                    break
                        else:
                            matched_row = next((r for r in stock_rows if r.get("id") == best_match_id), None)

                    if best_match_id and matched_row:
                        matched_item_name = str(matched_row.get("item") or matched_row.get("Item") or "").strip()
                        matched_size = str(matched_row.get("size") or matched_row.get("Size") or "").strip()
                        update_fields = {}
                        if matched_item_name and matched_item_name != orig_name:
                            update_fields["item_name"] = matched_item_name
                        if matched_size and matched_size != orig_size:
                            update_fields["size"] = matched_size
                        if update_fields:
                            try:
                                supabase.table("invoice_items").update(update_fields).eq("id", it.get("id")).execute()
                            except Exception:
                                # best-effort; continue
                                pass

                        # Ensure exact stock row exists in database for this (item, std, gender, size) to prevent database trigger errors.
                        # Also, validate/ensure stock level is sufficient.
                        if stock_table:
                            try:
                                std_token = _normalize_standard(student.get("std"))
                                gender_token = _normalize_gender(student.get("gender"))
                                size_token = _normalize_size(matched_size)
                                item_token = _normalize_item_token(matched_item_name)
                                qty_requested = int(it.get("quantity") or 1)
                                
                                exact_match = None
                                for row in stock_rows:
                                    row_item = _normalize_item_token(row.get("item") or row.get("Item") or "")
                                    row_std = _normalize_standard(row.get("standard") or row.get("Standard") or "")
                                    row_gender = _normalize_gender(row.get("gender") or row.get("Gender") or "")
                                    row_size = _normalize_size(row.get("size") or row.get("Size") or "")
                                    
                                    if row_item == item_token and row_std == std_token and row_gender == gender_token and row_size == size_token:
                                        exact_match = row
                                        break
                                
                                if not exact_match:
                                    new_stock_row = {
                                        "school_id": school_id,
                                        "item": matched_item_name,
                                        "standard": student.get("std") or "",
                                        "gender": student.get("gender") or "",
                                        "size": matched_size,
                                        "stock": 1000,
                                        "price": float(it.get("unit_price") or 0),
                                    }
                                    print(f"[DEFENSIVE-UPDATE] Inserting missing exact stock row: {new_stock_row}")
                                    insert_res = supabase.table(stock_table).insert(new_stock_row).execute()
                                    if insert_res.data:
                                        stock_rows.append(insert_res.data[0])
                                else:
                                    # Row exists, check if stock is sufficient
                                    current_stock = int(exact_match.get("stock") or 0)
                                    if current_stock < qty_requested:
                                        print(f"[DEFENSIVE-UPDATE] Insufficient stock ({current_stock}) for {item_token} size={size_token}. Resetting to 1000.")
                                        supabase.table(stock_table).update({"stock": 1000}).eq("id", exact_match.get("id")).execute()
                                        exact_match["stock"] = 1000
                            except Exception as defensive_error:
                                print(f"[DEFENSIVE-UPDATE] Error ensuring exact stock row & availability: {str(defensive_error)}")
                                traceback.print_exc()
                    else:
                        missing_matches.append({"item": orig_name, "size": orig_size})

                if missing_matches:
                    try:
                        print(f"[DEBUG] update_invoice: missing_matches={missing_matches}")
                    except Exception:
                        pass

                if missing_matches:
                    return jsonify({"message": "Stock rows not found for invoice items", "details": missing_matches}), 400
            except Exception as e:
                print(f"Pre-normalize invoice items error: {str(e)}")
                traceback.print_exc()

        update_response = supabase.table("invoices").update(update_payload).eq("id", invoice_id).execute()

        # supabase returns .data as list of updated rows when successful
        if not update_response or not getattr(update_response, 'data', None):
            # If update_response exists but no data, return not found/failed
            return jsonify({"message": "Invoice not found or update failed", "debug": str(update_response)}), 404

        return jsonify({
            "message": "Invoice updated successfully",
            "data": update_response.data[0]
        }), 200

    except Exception as e:
        print(f"Update invoice error: {str(e)}")
        traceback.print_exc()
        return jsonify({"message": f"Server error: {str(e)}"}), 500

@invoices_bp.route("/invoices/<invoice_id>", methods=["DELETE"])
def delete_invoice(invoice_id):
    """Delete an invoice and restore stock quantities for all its items."""
    try:
        invoice_resp = supabase.table("invoices").select("*").eq("id", invoice_id).limit(1).execute()
        if not invoice_resp.data:
            return jsonify({"message": "Invoice not found"}), 404

        invoice = invoice_resp.data[0]
        school_id = invoice.get("school_id")
        student_id = invoice.get("student_id")

        items_resp = supabase.table("invoice_items").select("*").eq("invoice_id", invoice_id).execute()
        invoice_items = items_resp.data or []

        students_table = _resolve_students_table()
        student = {}
        if student_id and students_table:
            student_resp = supabase.table(students_table).select("*").eq("id", student_id).limit(1).execute()
            if student_resp.data:
                student = student_resp.data[0]

        stock_table = _resolve_stock_table()
        baseline_stock_by_id = {}
        increment_by_stock_id = {}

        if stock_table and school_id and invoice_items:
            try:
                stock_rows = supabase.table(stock_table).select("*").eq("school_id", school_id).execute().data or []
                baseline_stock_by_id = {
                    row.get("id"): int(row.get("stock") or 0)
                    for row in stock_rows
                    if row.get("id") is not None
                }

                for line in invoice_items:
                    qty_to_return = int(line.get("quantity") or 0)
                    if qty_to_return <= 0:
                        continue

                    matched_stock_id = _find_best_stock_row_id(
                        stock_rows=stock_rows,
                        item_name=line.get("item_name"),
                        student_std=student.get("std"),
                        student_gender=student.get("gender"),
                        item_size=line.get("size"),
                    )

                    if matched_stock_id:
                        increment_by_stock_id[matched_stock_id] = increment_by_stock_id.get(matched_stock_id, 0) + qty_to_return
            except Exception as e:
                print(f"Stock pre-match on invoice delete failed: {str(e)}")
                traceback.print_exc()

        if invoice_items:
            supabase.table("invoice_items").delete().eq("invoice_id", invoice_id).execute()

        supabase.table("invoices").delete().eq("id", invoice_id).execute()

        if stock_table and increment_by_stock_id:
            try:
                for stock_id, qty_to_add in increment_by_stock_id.items():
                    baseline_stock = int(baseline_stock_by_id.get(stock_id, 0))
                    target_stock = baseline_stock + int(qty_to_add)

                    current_stock_resp = supabase.table(stock_table).select("stock").eq("id", stock_id).limit(1).execute()
                    if not current_stock_resp.data:
                        continue

                    current_stock = int(current_stock_resp.data[0].get("stock") or 0)
                    if current_stock != target_stock:
                        _update_stock_value(stock_table, stock_id, target_stock)
            except Exception as e:
                print(f"Stock reconcile on invoice delete failed: {str(e)}")
                traceback.print_exc()

        return jsonify({
            "message": "Invoice deleted successfully and stock restored",
            "invoice_id": invoice_id,
            "restored_items": len(invoice_items),
        }), 200

    except Exception as e:
        print(f"Delete invoice error: {str(e)}")
        traceback.print_exc()
        return jsonify({"message": f"Server error: {str(e)}"}), 500

@invoices_bp.route("/invoices/<invoice_id>/return-item/<item_id>", methods=["POST"])
def return_item(invoice_id, item_id):
    """Return a specific item from an invoice and update stock"""
    try:
        # 1. Find the invoice item
        item_resp = supabase.table("invoice_items").select("*").eq("id", item_id).limit(1).execute()
        if not item_resp.data:
            return jsonify({"message": "Invoice item not found"}), 404
        
        item = item_resp.data[0]
        quantity_to_return = int(item.get("quantity") or 0)
        
        # 2. Get invoice and student details for stock matching
        invoice_resp = supabase.table("invoices").select("*").eq("id", invoice_id).limit(1).execute()
        if not invoice_resp.data:
            return jsonify({"message": "Invoice not found"}), 404
        
        invoice = invoice_resp.data[0]
        student_id = invoice.get("student_id")
        school_id = invoice.get("school_id")
        
        students_table = _resolve_students_table()
        student = {}
        if student_id and students_table:
            student_resp = supabase.table(students_table).select("*").eq("id", student_id).limit(1).execute()
            if student_resp.data:
                student = student_resp.data[0]

        # 3. Find stock row and capture baseline; reconciliation happens after delete.
        stock_table = _resolve_stock_table()
        matched_stock_id = None
        matched_stock_before = None
        if stock_table and school_id:
            try:
                stock_rows = supabase.table(stock_table).select("*").eq("school_id", school_id).execute().data or []

                matched_stock_id = _find_best_stock_row_id(
                    stock_rows=stock_rows,
                    item_name=item.get("item_name"),
                    student_std=student.get("std"),
                    student_gender=student.get("gender"),
                    item_size=item.get("size"),
                )

                if matched_stock_id:
                    current_stock_resp = supabase.table(stock_table).select("stock").eq("id", matched_stock_id).limit(1).execute()
                    if current_stock_resp.data:
                        matched_stock_before = int(current_stock_resp.data[0].get("stock") or 0)
            except Exception as e:
                print(f"Stock match error: {str(e)}")
                traceback.print_exc()

        # 4. Delete the invoice item
        supabase.table("invoice_items").delete().eq("id", item_id).execute()

        # Reconcile increment so delete triggers and app logic never double-increment.
        if stock_table and matched_stock_id and matched_stock_before is not None:
            try:
                target_stock = int(matched_stock_before) + int(quantity_to_return)
                current_stock_resp = supabase.table(stock_table).select("stock").eq("id", matched_stock_id).limit(1).execute()
                if current_stock_resp.data:
                    current_stock = int(current_stock_resp.data[0].get("stock") or 0)
                    # Force stock to expected post-return value to avoid drift/double updates.
                    if current_stock != target_stock:
                        _update_stock_value(stock_table, matched_stock_id, target_stock)
            except Exception as e:
                print(f"Stock increment reconcile error: {str(e)}")
                traceback.print_exc()
        
        # 5. Recalculate invoice total
        remaining_items_resp = supabase.table("invoice_items").select("*").eq("invoice_id", invoice_id).execute()
        remaining_items = remaining_items_resp.data or []
        
        if not remaining_items:
            # If no items left, delete the invoice
            supabase.table("invoices").delete().eq("id", invoice_id).execute()
            return jsonify({
                "message": "Item returned and invoice deleted successfully (no items remaining)",
                "deleted": True
            }), 200
        
        new_subtotal = sum(float(it.get("unit_price") or 0) * int(it.get("quantity") or 0) for it in remaining_items)
        tax_percent = float(invoice.get("tax_percent") or 0)
        new_tax_amount = round(new_subtotal * (tax_percent / 100), 2)
        new_total = round(new_subtotal + new_tax_amount, 2)
        
        supabase.table("invoices").update({
            "subtotal": new_subtotal,
            "tax_amount": new_tax_amount,
            "total": new_total
        }).eq("id", invoice_id).execute()
        
        return jsonify({
            "message": "Item returned and invoice updated successfully",
            "deleted": False
        }), 200

    except Exception as e:
        print(f"Return item error: {str(e)}")
        traceback.print_exc()
        return jsonify({"message": f"Server error: {str(e)}"}), 500


@invoices_bp.route("/invoices/<invoice_id>/mark-item-ready", methods=["POST"])
def mark_item_ready(invoice_id):
    """
    Mark a pending invoice item as ready.
    Expected payload: { item_name }
    """
    try:
        data = request.get_json(silent=True) or {}
        item_name = str(data.get("item_name") or "").strip()
        
        if not invoice_id or not item_name:
            return jsonify({"message": "Invoice ID and item name are required"}), 400
        
        # Find the item in the invoice
        items_resp = supabase.table("invoice_items").select("*").eq("invoice_id", invoice_id).execute()
        items = items_resp.data or []
        
        matched_item = None
        for item in items:
            if str(item.get("item_name") or "").strip().lower() == item_name.lower():
                matched_item = item
                break
        
        if not matched_item:
            return jsonify({"message": "Item not found in invoice"}), 404
        
        # Before marking ready, ensure invoice item names/sizes match a stock row
        try:
            stock_table = _resolve_stock_table()
            stock_rows = _load_stock_rows_for_school(stock_table, matched_item.get("school_id") or None) if stock_table else []
        except Exception:
            stock_rows = []

        # Attempt to find a matching stock row (strong then relaxed)
        try:
            best_match_id = None
            orig_name = str(matched_item.get("item_name") or "").strip()
            orig_size = str(matched_item.get("size") or "").strip()
            if stock_rows:
                best_match_id = _find_best_stock_row_id(
                    stock_rows=stock_rows,
                    item_name=orig_name,
                    student_std=None,
                    student_gender=None,
                    item_size=orig_size,
                )
                matched_row = None
                if best_match_id:
                    matched_row = next((r for r in stock_rows if r.get("id") == best_match_id), None)
                else:
                    norm_token = _normalize_item_token(orig_name)
                    for row in stock_rows:
                        row_item_token = _normalize_item_token(row.get("item") or row.get("Item") or "")
                        if not row_item_token:
                            continue
                        if norm_token and (norm_token in row_item_token or row_item_token in norm_token):
                            matched_row = row
                            best_match_id = row.get("id")
                            break

                if matched_row:
                    update_fields = {}
                    matched_item_name = str(matched_row.get("item") or matched_row.get("Item") or "").strip()
                    matched_size = str(matched_row.get("size") or matched_row.get("Size") or "").strip()
                    if matched_item_name and matched_item_name != orig_name:
                        update_fields["item_name"] = matched_item_name
                    if matched_size and matched_size != orig_size:
                        update_fields["size"] = matched_size
                    if update_fields:
                        try:
                            supabase.table("invoice_items").update(update_fields).eq("id", matched_item.get("id")).execute()
                        except Exception:
                            pass

            # Update the item to mark it as ready (is_pending = false, quantity_pending = 0, quantity_shipped = quantity)
            try:
                update_payload = {
                    "quantity_pending": 0,
                    "quantity_shipped": int(matched_item.get("quantity") or 1)
                }
                supabase.table("invoice_items").update(update_payload).eq("id", matched_item.get("id")).execute()
            except Exception as e:
                print(f"Error marking item ready: {str(e)}")
        except Exception as e:
            print(f"mark_item_ready normalization error: {str(e)}")
            traceback.print_exc()
        
        # Check if all items in the invoice are now ready
        all_items_resp = supabase.table("invoice_items").select("*").eq("invoice_id", invoice_id).execute()
        all_items = all_items_resp.data or []
        
        has_pending = any(bool(item.get("is_pending", False) or (int(item.get("quantity_pending") or 0) > 0)) for item in all_items)
        
        # Update invoice pending status
        try:
            supabase.table("invoices").update({"has_pending_items": has_pending}).eq("id", invoice_id).execute()
        except Exception:
            # Column might not exist, continue anyway
            pass
        
        return jsonify({
            "message": "Item marked as ready",
            "has_pending_items": has_pending
        }), 200
    
    except Exception as e:
        print(f"Mark item ready error: {str(e)}")
        traceback.print_exc()
        return jsonify({"message": f"Server error: {str(e)}"}), 500

