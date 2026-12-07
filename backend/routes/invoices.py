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
    "shirt": ["shirt", "boy shirt", "girl shirt", "boys shirt", "girls shirt", "full shirt"],
    "boyshirt": ["shirt", "boy shirt", "girl shirt", "boys shirt", "girls shirt", "full shirt"],
    "girlshirt": ["shirt", "boy shirt", "girl shirt", "boys shirt", "girls shirt", "full shirt"],
    "fullshirt": ["shirt", "boy shirt", "girl shirt", "boys shirt", "girls shirt", "full shirt"],
    
    "skirt": ["skirt", "divider skirt"],
    "dividerskirt": ["skirt", "divider skirt"],
    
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


_CACHED_STUDENTS_TABLE = None
_CACHED_STOCK_TABLE = None

def _resolve_students_table():
    global _CACHED_STUDENTS_TABLE
    if _CACHED_STUDENTS_TABLE:
        return _CACHED_STUDENTS_TABLE

    candidates = ["students", "student", "samata_students", "samata_school_students"]
    for table_name in candidates:
        try:
            supabase.table(table_name).select("*").limit(1).execute()
            _CACHED_STUDENTS_TABLE = table_name
            return table_name
        except Exception:
            continue

    _CACHED_STUDENTS_TABLE = "students"
    return _CACHED_STUDENTS_TABLE


def _resolve_stock_table():
    global _CACHED_STOCK_TABLE
    if _CACHED_STOCK_TABLE:
        return _CACHED_STOCK_TABLE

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
            _CACHED_STOCK_TABLE = table_name
            return table_name
        except Exception:
            continue

    _CACHED_STOCK_TABLE = "school_stocks"
    return _CACHED_STOCK_TABLE


def _update_stock_value(stock_table, stock_id, target_stock):
    """Update stock for a single row by its ID. Matches on item+size only (no
    standard/gender/school syncing)."""
    supabase.table(stock_table).update({"stock": target_stock}).eq("id", stock_id).execute()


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
    s = re.sub(r"\s+", " ", str(value or "").strip().lower())
    if s in ["-", "none", "null", "nan"]:
        return ""
    return s


def _chunked(values, size=200):
    for i in range(0, len(values), size):
        yield values[i:i + size]


def _load_stock_rows_for_school(stock_table, school_id):
    if not stock_table or not school_id:
        return []
    try:
        return supabase.table(stock_table).select("*").eq("school_id", school_id).execute().data or []
    except Exception:
        return []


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


def _resolve_stock_item_name(item_name, student_std, school_id):
    if str(school_id).strip() == "d8fe903c-bf21-4fa6-8967-36a886e74dd7":
        clean_std = str(student_std or "").strip().lower()
        std_num_str = "".join([c for c in clean_std if c.isdigit()])
        std_num = int(std_num_str) if std_num_str else 0
        if 5 <= std_num <= 10:
            normalized = _normalize_item_token(item_name)
            if normalized == "shirt":
                return "Full Shirt"
            if normalized == "skirt":
                return "Divider Skirt"
    return item_name


def _find_best_stock_row_id(stock_rows, item_name, student_std, student_gender, item_size, school_id=None):
    match = _find_best_stock_row(stock_rows, item_name, student_std, student_gender, item_size, school_id=school_id)
    if match:
        return match.get("id")
    return None


def _find_stock_row_id_by_item_and_size(stock_rows, item_name, item_size, school_id=None):
    mapped_item_name = _resolve_stock_item_name(item_name, None, school_id)
    aliases = [_normalize_item_token(v) for v in ITEM_TO_STOCK_NAMES.get(_normalize_item_token(mapped_item_name), [mapped_item_name])]
    size_token = _normalize_size(item_size)

    for row in stock_rows:
        row_item = _normalize_item_token(row.get("item") or row.get("Item") or "")
        row_size = _normalize_size(row.get("size") or row.get("Size") or "")
        if row_item in aliases and row_size == size_token:
            return row.get("id")

    return None


def _find_stock_row_by_item_and_size(stock_rows, item_name, item_size, school_id=None):
    mapped_item_name = _resolve_stock_item_name(item_name, None, school_id)
    aliases = [_normalize_item_token(v) for v in ITEM_TO_STOCK_NAMES.get(_normalize_item_token(mapped_item_name), [mapped_item_name])]
    size_token = _normalize_size(item_size)

    for row in stock_rows:
        row_item = _normalize_item_token(row.get("item") or row.get("Item") or "")
        row_size = _normalize_size(row.get("size") or row.get("Size") or "")
        if row_item in aliases and row_size == size_token:
            return row

    return None


def _find_best_stock_row(stock_rows, item_name, student_std, student_gender, item_size, school_id=None, require_exact=False):
    mapped_item_name = _resolve_stock_item_name(item_name, student_std, school_id)
    aliases = [_normalize_item_token(v) for v in ITEM_TO_STOCK_NAMES.get(_normalize_item_token(mapped_item_name), [mapped_item_name])]
    size_token = _normalize_size(item_size)
    std_token = _normalize_standard(student_std)
    gender_token = _normalize_gender(student_gender)

    best_match = None
    best_score = -1
    for row in stock_rows:
        row_item = _normalize_item_token(row.get("item") or row.get("Item") or "")
        row_size = _normalize_size(row.get("size") or row.get("Size") or "")
        if row_item not in aliases or row_size != size_token:
            continue

        row_std = _normalize_standard(row.get("standard") or row.get("Standard") or "")
        row_gender = _normalize_gender(row.get("gender") or row.get("Gender") or "")

        if require_exact:
            if row_std != std_token or row_gender != gender_token:
                continue
            return row

        score = 100
        if std_token and row_std == std_token:
            score += 20
        elif not std_token and not row_std:
            score += 10

        if gender_token and row_gender == gender_token:
            score += 10
        elif not gender_token and not row_gender:
            score += 5

        if score > best_score:
            best_score = score
            best_match = row

    return best_match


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
    """Get invoices for a specific school with fast SQL ?page=&limit=&status=&search=&date_to= pagination."""
    try:
        status_filter = str(request.args.get("status") or "all").strip()
        search_filter = str(request.args.get("search") or "").strip().lower()
        date_to = str(request.args.get("date_to") or "").strip()
        page_arg = request.args.get("page")
        limit_arg = request.args.get("limit")
        total_count = None

        if page_arg is not None or limit_arg is not None:
            page = max(1, int(page_arg or 1))
            page_limit = min(500, max(1, int(limit_arg or 12)))
            offset_val = (page - 1) * page_limit

            from supabase_client import get_connection, release_connection
            import psycopg2.extras

            students_table = _resolve_students_table() or "students"
            conn, pool = get_connection()
            try:
                cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
                where_parts = ["i.school_id = %s"]
                params = [str(school_id)]

                if status_filter.lower() in ["paid", "draft"]:
                    where_parts.append("LOWER(i.status) = %s")
                    params.append(status_filter.lower())
                if date_to:
                    where_parts.append("SUBSTR(CAST(i.created_at AS TEXT), 1, 10) <= %s")
                    params.append(date_to[:10])
                if search_filter:
                    like_pat = f"%{search_filter}%"
                    where_parts.append(
                        "(LOWER(COALESCE(i.invoice_number, '')) LIKE %s "
                        "OR LOWER(COALESCE(i.payment_mode, '')) LIKE %s "
                        "OR LOWER(COALESCE(i.status, '')) LIKE %s "
                        "OR LOWER(COALESCE(s.student_name, '')) LIKE %s "
                        "OR LOWER(COALESCE(s.std, '')) LIKE %s)"
                    )
                    params.extend([like_pat, like_pat, like_pat, like_pat, like_pat])

                where_sql = " WHERE " + " AND ".join(where_parts)
                cursor.execute(
                    f"SELECT COUNT(*) AS cnt FROM invoices i LEFT JOIN {students_table} s ON s.id = i.student_id{where_sql};",
                    tuple(params),
                )
                total_count = int((cursor.fetchone() or {}).get("cnt") or 0)

                cursor.execute(
                    f"""SELECT i.* FROM invoices i
                        LEFT JOIN {students_table} s ON s.id = i.student_id
                        {where_sql}
                        ORDER BY i.created_at DESC
                        LIMIT %s OFFSET %s;""",
                    tuple(params + [page_limit, offset_val]),
                )
                invoices = [dict(r) for r in (cursor.fetchall() or [])]
                cursor.close()
            finally:
                release_connection(conn, pool)
        else:
            try:
                all_invoices = []
                limit = 1000
                offset = 0
                while True:
                    q = supabase.table("invoices").select("*").eq("school_id", school_id)
                    if status_filter.lower() in ["paid", "draft"]:
                        q = q.ilike("status", status_filter)
                    response = (
                        q.order("created_at", desc=True)
                        .range(offset, offset + limit - 1)
                        .execute()
                    )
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
                students_response = supabase.table(students_table).select("id, student_name, std, parent_name, mobile_no").in_("id", student_chunk).execute()
                student_rows.extend(students_response.data or [])

            student_map = {
                str(row.get("id") or ""): {
                    "student_name": row.get("student_name"),
                    "std": row.get("std"),
                    "parent_name": row.get("parent_name"),
                    "mobile_no": row.get("mobile_no"),
                }
                for row in student_rows
            }

        if creator_user_ids or creator_texts:
            try:
                unique_creator_ids = list(dict.fromkeys([str(uid).strip() for uid in creator_user_ids if uid]))
                user_rows = []
                if unique_creator_ids and not creator_texts:
                    for uid_chunk in _chunked(unique_creator_ids, 200):
                        user_rows.extend(supabase.table("users").select("id, username, email").in_("id", uid_chunk).execute().data or [])
                else:
                    users_response = supabase.table("users").select("id, username, email").execute()
                    user_rows = users_response.data or []

                for row in user_rows:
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
            item["student_parent"] = student_info.get("parent_name")
            item["student_mobile"] = student_info.get("mobile_no")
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

        if total_count is not None:
            import math
            page = max(1, int(page_arg or 1))
            page_limit = min(500, max(1, int(limit_arg or 12)))
            total_pages = max(1, math.ceil(total_count / page_limit))
            return jsonify({
                "data": enriched,
                "page": page,
                "limit": page_limit,
                "total": total_count,
                "total_pages": total_pages,
                "has_more": page < total_pages,
            }), 200

        return jsonify({
            "data": enriched
        }), 200
    except Exception as e:
        print(f"Get invoices error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500
        
def _generate_sequential_invoice_no(school_id=None):
    """Generates a collision-proof sequential invoice number using PostgreSQL sequence."""
    try:
        from config import DATABASE_URL

        school_id_str = str(school_id).strip() if school_id else ""
        is_unique_school = (school_id_str == "b83340e5-e2ba-46e8-ab63-19f343fd3db3")
        is_sanjivani_school = (school_id_str == "d8fe903c-bf21-4fa6-8967-36a886e74dd7")

        if is_sanjivani_school:
            prefix = "INVSAV-"
            seq_name = "invsav_seq"
        elif is_unique_school:
            prefix = "INV-UNIQUE-"
            seq_name = "invunique_seq"
        else:
            prefix = "INV-"
            seq_name = "invoice_number_seq"

        from supabase_client import get_connection, release_connection
        conn, pool = get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(f"CREATE SEQUENCE IF NOT EXISTS {seq_name} START WITH 100 INCREMENT BY 1;")
            cursor.execute(f"SELECT nextval('{seq_name}');")
            seq_val = cursor.fetchone()[0]
            cursor.close()
        finally:
            release_connection(conn, pool)

        return f"{prefix}{seq_val:05d}"
    except Exception as e:
        print(f"[INVOICE_NO] Sequence generator fallback: {e}")
        import random
        from datetime import datetime
        school_id_str = str(school_id).strip() if school_id else ""
        if school_id_str == "d8fe903c-bf21-4fa6-8967-36a886e74dd7":
            prefix = "INVSAV-"
        elif school_id_str == "b83340e5-e2ba-46e8-ab63-19f343fd3db3":
            prefix = "INV-UNIQUE-"
        else:
            prefix = "INV-"
        return f"{prefix}{datetime.now().strftime('%Y%m%d%H%M%S')}{random.randint(100, 999)}"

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

        student_resp = supabase.table(students_table).select("*").eq("id", student_id).limit(1).execute()
        if not student_resp.data:
            return jsonify({"message": "Student not found"}), 404
        student = student_resp.data[0]

        if not school_id:
            school_id = student.get("school_id")

        if not school_id:
            return jsonify({"message": "School ID is required"}), 400

        if status not in ["Draft", "Paid"]:
            status = "Draft"

        stock_table = _resolve_stock_table()
        stock_rows = []
        baseline_stock_by_id = {}

        if stock_table:
            try:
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

        is_draft = status.lower() == "draft"
        normalized_items = []
        total = 0.0
        unavailable_items = []

        # Helper to format size cleanly for user-facing messages
        def _fmt_size(sz):
            s = str(sz or "").strip()
            return s if s and s != "-" else "Standard/Default"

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
                    school_id=school_id,
                )
                if best_match_id is not None:
                    matched_row = next((row for row in stock_rows if row.get("id") == best_match_id), None)
                    matched_size = str((matched_row or {}).get("size") or (matched_row or {}).get("Size") or "").strip()
                    matched_item_name = str((matched_row or {}).get("item") or (matched_row or {}).get("Item") or "").strip()
                    if matched_item_name:
                        item_name = matched_item_name
                    if matched_size:
                        resolved_size = matched_size
                else:
                    # Relaxed item-name fallback ONLY when size also matches exactly
                    norm_token = _normalize_item_token(item_name)
                    req_size_norm = _normalize_size(size)
                    for row in stock_rows:
                        row_item_token = _normalize_item_token(row.get("item") or row.get("Item") or "")
                        row_size_norm = _normalize_size(row.get("size") or row.get("Size") or "")
                        if not row_item_token or row_size_norm != req_size_norm:
                            continue
                        if norm_token and (norm_token in row_item_token or row_item_token in norm_token):
                            matched_row = row
                            matched_size = str((matched_row or {}).get("size") or (matched_row or {}).get("Size") or "").strip()
                            matched_item_name = str((matched_row or {}).get("item") or (matched_row or {}).get("Item") or "").strip()
                            if matched_item_name:
                                item_name = matched_item_name
                            if matched_size:
                                resolved_size = matched_size
                            best_match_id = matched_row.get("id")
                            break

            if not is_draft and best_match_id is None:
                unavailable_items.append({
                    "item": item_name,
                    "size": _fmt_size(size),
                    "available": 0,
                    "requested": quantity,
                    "reason": "not_in_stock",
                })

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
                "stock_id": best_match_id,
            })
            total += (quantity * unit_price)

        # For Paid bills, validate stock quantity for every article + size (aggregating duplicate lines)
        if not is_draft:
            if not normalized_items:
                return jsonify({"message": "At least one item is required to generate an invoice."}), 400

            requested_by_stock_id = {}
            stock_row_by_id = {row.get("id"): row for row in stock_rows if row.get("id") is not None}
            for line in normalized_items:
                sid = line.get("stock_id")
                if sid:
                    requested_by_stock_id[sid] = requested_by_stock_id.get(sid, 0) + int(line["quantity"])

            for sid, req_qty in requested_by_stock_id.items():
                srow = stock_row_by_id.get(sid) or {}
                avail_qty = int(srow.get("stock") or 0)
                if avail_qty < req_qty:
                    it_label = str(srow.get("item") or srow.get("Item") or "Item").strip()
                    sz_label = _fmt_size(srow.get("size") or srow.get("Size"))
                    unavailable_items.append({
                        "item": it_label,
                        "size": sz_label,
                        "available": avail_qty,
                        "requested": req_qty,
                        "reason": "insufficient_stock",
                    })

            if unavailable_items:
                details_parts = []
                for u in unavailable_items:
                    if u["reason"] == "not_in_stock":
                        details_parts.append(f"{u['item']} (Size: {u['size']}) - not in stock (Available: 0, Requested: {u['requested']})")
                    else:
                        details_parts.append(f"{u['item']} (Size: {u['size']}) - Available: {u['available']}, Requested: {u['requested']}")
                err_code = "NO_STOCK_INVENTORY" if not stock_rows else "INSUFFICIENT_STOCK"
                return jsonify({
                    "message": (
                        f"Cannot generate Paid bill. Stock unavailable for: {'; '.join(details_parts)}. "
                        "You can save this bill as a Draft instead without affecting inventory."
                    ),
                    "code": err_code,
                    "suggest_draft": True,
                    "unavailable_items": unavailable_items,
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
            "total": grand_total,
        }
        if created_by_user_id:
            invoice_payload["created_by_user_id"] = created_by_user_id

        # Prepare line items and decrement map ONLY for Paid bills (Draft bills do not affect inventory)
        decrement_by_stock_id = {}
        if not is_draft and stock_table and normalized_items:
            for line in normalized_items:
                matched_id = line.get("stock_id")
                if not matched_id and stock_rows:
                    matched_id = _find_stock_row_id_by_item_and_size(
                        stock_rows=stock_rows,
                        item_name=line["item_name"],
                        item_size=line.get("size"),
                        school_id=school_id,
                    )
                if matched_id:
                    qty_to_decrement = int(line["quantity"])
                    decrement_by_stock_id[matched_id] = decrement_by_stock_id.get(matched_id, 0) + qty_to_decrement

        invoice_items_payload = []
        has_pending_items = False
        for line in normalized_items:
            is_pending = bool(line.get("is_pending", False))
            if is_pending:
                has_pending_items = True
            invoice_items_payload.append({
                "item_name": line["item_name"],
                "quantity": line["quantity"],
                "size": line["size"],
                "unit_price": line["unit_price"],
                "quantity_shipped": line.get("quantity_shipped", 0),
                "quantity_pending": line.get("quantity_pending", 0),
            })

        if has_pending_items:
            invoice_payload["has_pending_items"] = True

        # Check if student has previously purchased any of these items (for alert/warning)
        duplicate_warnings = []
        try:
            prev_invs = supabase.table("invoices").select("id, invoice_number, status").eq("student_id", student_id).execute().data or []
            paid_prev_ids = [str(i.get("id")) for i in prev_invs if str(i.get("status") or "").lower() == "paid" and i.get("id")]
            if paid_prev_ids:
                prev_items = []
                for id_chunk in _chunked(paid_prev_ids, 200):
                    prev_items.extend(supabase.table("invoice_items").select("item_name").in_("invoice_id", id_chunk).execute().data or [])
                prev_tokens = {_normalize_item_token(pi.get("item_name")) for pi in prev_items if pi.get("item_name")}
                for line in normalized_items:
                    if _normalize_item_token(line["item_name"]) in prev_tokens:
                        duplicate_warnings.append(f"Student has already purchased {line['item_name']} in a previous paid bill.")
        except Exception:
            pass

        # Perform atomic database transaction for invoice, items, and stock
        conn, pool = None, None
        try:
            from supabase_client import get_connection, release_connection
            import psycopg2.extras

            conn, pool = get_connection()
            conn.autocommit = False
            cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

            # 1. Atomic Stock Check & Decrement FIRST (prevents overselling / zero-stock bills)
            if stock_table and decrement_by_stock_id:
                allowed_stock_tables = {
                    "school_stocks", "stocks", "stock", "school_stock",
                    "school_stock_items", "uniform_stocks", "school_uniform_stocks",
                    "samata_school_unifrom_cost", "samata_schools_unifrom_cost",
                    "samata_school_uniform_cost", "samata_schools_uniform_cost",
                }
                safe_table = stock_table if stock_table in allowed_stock_tables else "school_stocks"
                for stock_id, qty in decrement_by_stock_id.items():
                    cursor.execute(
                        f"UPDATE {safe_table} SET stock = stock - %s WHERE id = %s AND stock >= %s RETURNING id, item, size, stock;",
                        (int(qty), str(stock_id), int(qty)),
                    )
                    updated_stock = cursor.fetchone()
                    if not updated_stock:
                        cursor.execute(f"SELECT item, size, stock FROM {safe_table} WHERE id = %s;", (str(stock_id),))
                        curr = cursor.fetchone() or {}
                        avail = int(curr.get("stock") or 0)
                        it_label = curr.get("item") or "Item"
                        sz_label = curr.get("size") or "-"
                        conn.rollback()
                        cursor.close()
                        return jsonify({
                            "message": (
                                f"Cannot generate Paid bill. Stock unavailable for: {it_label} (Size: {sz_label}) - "
                                f"Available: {avail}, Requested: {qty}. You can save this bill as a Draft instead without affecting inventory."
                            ),
                            "code": "INSUFFICIENT_STOCK",
                            "suggest_draft": True,
                        }), 400

            # 2. Insert Invoice
            cols = list(invoice_payload.keys())
            cols_str = ", ".join(cols)
            vals_str = ", ".join(["%s"] * len(cols))
            cursor.execute(f"INSERT INTO invoices ({cols_str}) VALUES ({vals_str}) RETURNING *;", tuple(invoice_payload[c] for c in cols))
            invoice = dict(cursor.fetchone())
            inv_id = invoice["id"]

            # 3. Insert Invoice Items
            if invoice_items_payload:
                item_cols = list(invoice_items_payload[0].keys())
                if "invoice_id" not in item_cols:
                    item_cols.insert(0, "invoice_id")
                
                icols_str = ", ".join(item_cols)
                ivals_str = ", ".join(["%s"] * len(item_cols))
                
                for item_dict in invoice_items_payload:
                    item_dict["invoice_id"] = inv_id
                    cursor.execute(f"INSERT INTO invoice_items ({icols_str}) VALUES ({ivals_str});", tuple(item_dict[c] for c in item_cols))

            conn.commit()
            cursor.close()

        except Exception as tx_err:
            if conn:
                try:
                    conn.rollback()
                except Exception:
                    pass
            print(f"[INVOICE_TX] Atomic invoice transaction failed: {tx_err}")
            traceback.print_exc()
            return jsonify({"message": f"Server error creating invoice: {str(tx_err)}"}), 500
        finally:
            if conn:
                release_connection(conn, pool)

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
            "invoice": {"items": response_items},
            "warnings": duplicate_warnings,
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
        return jsonify({"items": [], "message": f"Server error: {str(e)}"}), 500

@invoices_bp.route("/invoices/school/<school_id>/analytics", methods=["GET"])
def get_school_invoice_analytics(school_id):
    """Fast SQL aggregation for dashboard KPIs, standard-wise breakdown, and top articles (scales to 100k+ bills)."""
    conn, pool = None, None
    try:
        from supabase_client import get_connection, release_connection
        import psycopg2.extras

        students_table = _resolve_students_table() or "students"
        conn, pool = get_connection()
        cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

        today_prefix = datetime.now().strftime("%Y-%m-%d")

        cursor.execute(
            """SELECT
                   COUNT(*) AS total_bills,
                   SUM(CASE WHEN LOWER(status) = 'paid' THEN 1 ELSE 0 END) AS paid_bills,
                   COALESCE(SUM(CASE WHEN LOWER(status) = 'paid' THEN total ELSE 0 END), 0) AS overall_revenue,
                   SUM(CASE WHEN LOWER(status) = 'paid' AND CAST(created_at AS TEXT) LIKE %s THEN 1 ELSE 0 END) AS today_paid_bills,
                   COALESCE(SUM(CASE WHEN LOWER(status) = 'paid' AND CAST(created_at AS TEXT) LIKE %s THEN total ELSE 0 END), 0) AS today_revenue
               FROM invoices WHERE school_id = %s;""",
            (f"{today_prefix}%", f"{today_prefix}%", str(school_id)),
        )
        kpi = dict(cursor.fetchone() or {})

        cursor.execute(
            f"""SELECT COALESCE(NULLIF(TRIM(s.std), ''), 'Other') AS std,
                       COUNT(i.id) AS bills,
                       COALESCE(SUM(CASE WHEN LOWER(i.status) = 'paid' THEN i.total ELSE 0 END), 0) AS revenue
                FROM invoices i
                LEFT JOIN {students_table} s ON s.id = i.student_id
                WHERE i.school_id = %s
                GROUP BY COALESCE(NULLIF(TRIM(s.std), ''), 'Other');""",
            (str(school_id),),
        )
        by_std = [dict(r) for r in (cursor.fetchall() or [])]

        cursor.execute(
            """SELECT ii.item_name AS name,
                      SUM(ii.quantity) AS qty,
                      COALESCE(SUM(ii.quantity * ii.unit_price), 0) AS revenue
               FROM invoice_items ii
               JOIN invoices i ON i.id = ii.invoice_id
               WHERE i.school_id = %s AND LOWER(i.status) = 'paid'
               GROUP BY ii.item_name
               ORDER BY qty DESC
               LIMIT 10;""",
            (str(school_id),),
        )
        top_articles = [dict(r) for r in (cursor.fetchall() or [])]
        cursor.close()

        return jsonify({
            "success": True,
            "kpi": kpi,
            "by_standard": by_std,
            "top_articles": top_articles,
        }), 200
    except Exception as e:
        print(f"Analytics error: {e}")
        return jsonify({"success": False, "message": f"Server error: {str(e)}"}), 500
    finally:
        if conn:
            release_connection(conn, pool)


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
    """Update an invoice, enforcing atomic stock check & deduction when transitioning Draft -> Paid."""
    conn, pool = None, None
    try:
        data = request.get_json(silent=True) or {}

        update_payload = {}
        if "status" in data:
            status_val = str(data.get("status") or "").strip()
            if status_val in ["Draft", "Paid"]:
                update_payload["status"] = status_val
        if "total" in data:
            update_payload["total"] = data.get("total")
        if "payment_mode" in data:
            update_payload["payment_mode"] = str(data.get("payment_mode") or "cash").lower().strip()
        if "utr_no" in data:
            update_payload["utr_no"] = str(data.get("utr_no") or "").strip() or None

        if not update_payload:
            return jsonify({"message": "No fields to update"}), 400

        from supabase_client import get_connection, release_connection
        import psycopg2.extras

        conn, pool = get_connection()
        conn.autocommit = False
        cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

        cursor.execute("SELECT * FROM invoices WHERE id = %s FOR UPDATE;", (str(invoice_id),))
        inv_row = cursor.fetchone()
        if not inv_row:
            conn.rollback()
            cursor.close()
            return jsonify({"message": "Invoice not found"}), 404

        prev_status = str(inv_row.get("status") or "").strip().lower()
        target_status = str(update_payload.get("status") or inv_row.get("status") or "").strip().lower()

        # When converting a Draft invoice to Paid, verify and atomically deduct stock for every item + size
        if prev_status == "draft" and target_status == "paid":
            school_id = inv_row.get("school_id")
            student_id = inv_row.get("student_id")

            students_table = _resolve_students_table() or "students"
            student = {}
            if student_id:
                cursor.execute(f"SELECT * FROM {students_table} WHERE id = %s;", (str(student_id),))
                student = dict(cursor.fetchone() or {})

            stock_table = _resolve_stock_table() or "school_stocks"
            allowed_stock_tables = {
                "school_stocks", "stocks", "stock", "school_stock",
                "school_stock_items", "uniform_stocks", "school_uniform_stocks",
                "samata_school_unifrom_cost", "samata_schools_unifrom_cost",
                "samata_school_uniform_cost", "samata_schools_uniform_cost",
            }
            safe_table = stock_table if stock_table in allowed_stock_tables else "school_stocks"

            cursor.execute("SELECT * FROM invoice_items WHERE invoice_id = %s;", (str(invoice_id),))
            invoice_items = [dict(r) for r in (cursor.fetchall() or [])]

            cursor.execute(f"SELECT * FROM {safe_table} WHERE school_id = %s;", (str(school_id),))
            stock_rows = [dict(r) for r in (cursor.fetchall() or [])]

            def _fmt_sz(sz):
                s = str(sz or "").strip()
                return s if s and s != "-" else "Standard/Default"

            unavailable_items = []
            decrement_by_stock_id = {}
            normalized_updates = []

            for it in invoice_items:
                orig_name = str(it.get("item_name") or "").strip()
                orig_size = str(it.get("size") or "").strip()
                qty = int(it.get("quantity") or 0)
                if not orig_name or qty <= 0:
                    continue

                matched_row = _find_best_stock_row(
                    stock_rows=stock_rows,
                    item_name=orig_name,
                    student_std=student.get("std"),
                    student_gender=student.get("gender"),
                    item_size=orig_size,
                    school_id=school_id,
                )
                if not matched_row:
                    norm_token = _normalize_item_token(orig_name)
                    req_size_norm = _normalize_size(orig_size)
                    for row in stock_rows:
                        row_item_token = _normalize_item_token(row.get("item") or row.get("Item") or "")
                        row_size_norm = _normalize_size(row.get("size") or row.get("Size") or "")
                        if row_item_token and row_size_norm == req_size_norm and norm_token and (
                            norm_token in row_item_token or row_item_token in norm_token
                        ):
                            matched_row = row
                            break

                if not matched_row:
                    unavailable_items.append({
                        "item": orig_name,
                        "size": _fmt_sz(orig_size),
                        "available": 0,
                        "requested": qty,
                        "reason": "not_in_stock",
                    })
                else:
                    sid = matched_row.get("id")
                    decrement_by_stock_id[sid] = decrement_by_stock_id.get(sid, 0) + qty
                    matched_item_name = str(matched_row.get("item") or matched_row.get("Item") or "").strip()
                    matched_size = str(matched_row.get("size") or matched_row.get("Size") or "").strip()
                    upd_cols = {}
                    if matched_item_name and matched_item_name != orig_name:
                        upd_cols["item_name"] = matched_item_name
                    if matched_size and matched_size != orig_size:
                        upd_cols["size"] = matched_size
                    if upd_cols:
                        normalized_updates.append((it.get("id"), upd_cols))

            stock_by_id = {r.get("id"): r for r in stock_rows}
            for sid, req_qty in decrement_by_stock_id.items():
                srow = stock_by_id.get(sid) or {}
                avail_qty = int(srow.get("stock") or 0)
                if avail_qty < req_qty:
                    unavailable_items.append({
                        "item": str(srow.get("item") or srow.get("Item") or "Item").strip(),
                        "size": _fmt_sz(srow.get("size") or srow.get("Size")),
                        "available": avail_qty,
                        "requested": req_qty,
                        "reason": "insufficient_stock",
                    })

            if unavailable_items:
                conn.rollback()
                cursor.close()
                details_parts = [
                    f"{u['item']} (Size: {u['size']}) - not in stock (Available: 0, Requested: {u['requested']})"
                    if u["reason"] == "not_in_stock"
                    else f"{u['item']} (Size: {u['size']}) - Available: {u['available']}, Requested: {u['requested']}"
                    for u in unavailable_items
                ]
                return jsonify({
                    "message": (
                        f"Cannot mark bill as Paid. Stock unavailable for: {'; '.join(details_parts)}. "
                        "Keep it as a Draft until stock is added."
                    ),
                    "code": "NO_STOCK_INVENTORY" if not stock_rows else "INSUFFICIENT_STOCK",
                    "suggest_draft": True,
                    "unavailable_items": unavailable_items,
                }), 400

            for sid, qty_to_deduct in decrement_by_stock_id.items():
                cursor.execute(
                    f"UPDATE {safe_table} SET stock = stock - %s WHERE id = %s AND stock >= %s RETURNING id;",
                    (int(qty_to_deduct), str(sid), int(qty_to_deduct)),
                )
                if not cursor.fetchone():
                    cursor.execute(f"SELECT item, size, stock FROM {safe_table} WHERE id = %s;", (str(sid),))
                    curr = cursor.fetchone() or {}
                    conn.rollback()
                    cursor.close()
                    return jsonify({
                        "message": (
                            f"Cannot mark bill as Paid. Stock unavailable for: {curr.get('item') or 'Item'} "
                            f"(Size: {_fmt_sz(curr.get('size'))}) - Available: {int(curr.get('stock') or 0)}, Requested: {qty_to_deduct}. "
                            "Keep it as a Draft until stock is added."
                        ),
                        "code": "INSUFFICIENT_STOCK",
                        "suggest_draft": True,
                    }), 400

            for item_row_id, upd_cols in normalized_updates:
                set_sql = ", ".join(f"{k} = %s" for k in upd_cols.keys())
                cursor.execute(
                    f"UPDATE invoice_items SET {set_sql} WHERE id = %s;",
                    tuple(list(upd_cols.values()) + [str(item_row_id)]),
                )

        set_clauses = [f"{col} = %s" for col in update_payload.keys()]
        params = list(update_payload.values()) + [str(invoice_id)]
        cursor.execute(
            f"UPDATE invoices SET {', '.join(set_clauses)} WHERE id = %s RETURNING *;",
            tuple(params),
        )
        updated_row = dict(cursor.fetchone())
        conn.commit()
        cursor.close()

        return jsonify({
            "message": "Invoice updated successfully",
            "data": updated_row,
        }), 200

    except Exception as e:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
        print(f"Update invoice error: {str(e)}")
        traceback.print_exc()
        return jsonify({"message": f"Server error: {str(e)}"}), 500
    finally:
        if conn:
            release_connection(conn, pool)

@invoices_bp.route("/invoices/<invoice_id>", methods=["DELETE"])
def delete_invoice(invoice_id):
    """Delete an invoice and atomically restore stock quantities for all its items."""
    conn, pool = None, None
    try:
        invoice_resp = supabase.table("invoices").select("*").eq("id", invoice_id).limit(1).execute()
        if not invoice_resp.data:
            return jsonify({"message": "Invoice not found"}), 404

        invoice = invoice_resp.data[0]
        is_paid_invoice = str(invoice.get("status") or "").strip().lower() == "paid"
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
        increment_by_stock_id = {}

        # Only Paid invoices deducted stock on creation, so only Paid invoices restore stock on delete
        if is_paid_invoice and stock_table and school_id and invoice_items:
            stock_rows = _load_stock_rows_for_school(stock_table, school_id)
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
                    school_id=school_id,
                )
                if not matched_stock_id:
                    matched_stock_id = _find_stock_row_id_by_item_and_size(
                        stock_rows=stock_rows,
                        item_name=line.get("item_name"),
                        item_size=line.get("size"),
                        school_id=school_id,
                    )

                if matched_stock_id:
                    increment_by_stock_id[matched_stock_id] = increment_by_stock_id.get(matched_stock_id, 0) + qty_to_return

        from supabase_client import get_connection, release_connection
        import psycopg2.extras

        conn, pool = get_connection()
        conn.autocommit = False
        cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

        # Delete invoice items and invoice atomically; only restore stock if invoice was actually deleted
        cursor.execute("DELETE FROM invoice_items WHERE invoice_id = %s;", (str(invoice_id),))
        cursor.execute("DELETE FROM invoices WHERE id = %s RETURNING id;", (str(invoice_id),))
        deleted_inv = cursor.fetchone()

        if deleted_inv and stock_table and increment_by_stock_id:
            allowed_stock_tables = {
                "school_stocks", "stocks", "stock", "school_stock",
                "school_stock_items", "uniform_stocks", "school_uniform_stocks",
                "samata_school_unifrom_cost", "samata_schools_unifrom_cost",
                "samata_school_uniform_cost", "samata_schools_uniform_cost",
            }
            safe_table = stock_table if stock_table in allowed_stock_tables else "school_stocks"
            for stock_id, qty_to_add in increment_by_stock_id.items():
                cursor.execute(f"UPDATE {safe_table} SET stock = stock + %s WHERE id = %s;", (int(qty_to_add), str(stock_id)))

        conn.commit()
        cursor.close()

        return jsonify({
            "message": "Invoice deleted successfully and stock restored",
            "invoice_id": invoice_id,
            "restored_items": len(invoice_items),
        }), 200

    except Exception as e:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
        print(f"Delete invoice error: {str(e)}")
        traceback.print_exc()
        return jsonify({"message": f"Server error: {str(e)}"}), 500
    finally:
        if conn:
            release_connection(conn, pool)

@invoices_bp.route("/invoices/<invoice_id>/return-item/<item_id>", methods=["POST"])
def return_item(invoice_id, item_id):
    """Return a specific item from an invoice and atomically restore stock"""
    conn, pool = None, None
    try:
        item_resp = supabase.table("invoice_items").select("*").eq("id", item_id).limit(1).execute()
        if not item_resp.data:
            return jsonify({"message": "Invoice item not found"}), 404

        item = item_resp.data[0]
        if str(item.get("invoice_id") or "") != str(invoice_id):
            return jsonify({"message": "Invoice item does not belong to this invoice"}), 400

        invoice_resp = supabase.table("invoices").select("*").eq("id", invoice_id).limit(1).execute()
        if not invoice_resp.data:
            return jsonify({"message": "Invoice not found"}), 404

        invoice = invoice_resp.data[0]
        is_paid_invoice = str(invoice.get("status") or "").strip().lower() == "paid"
        student_id = invoice.get("student_id")
        school_id = invoice.get("school_id")

        students_table = _resolve_students_table()
        student = {}
        if student_id and students_table:
            student_resp = supabase.table(students_table).select("*").eq("id", student_id).limit(1).execute()
            if student_resp.data:
                student = student_resp.data[0]

        stock_table = _resolve_stock_table()
        matched_stock_id = None
        if is_paid_invoice and stock_table and school_id:
            stock_rows = _load_stock_rows_for_school(stock_table, school_id)
            matched_stock_id = _find_best_stock_row_id(
                stock_rows=stock_rows,
                item_name=item.get("item_name"),
                student_std=student.get("std"),
                student_gender=student.get("gender"),
                item_size=item.get("size"),
                school_id=school_id,
            )
            if not matched_stock_id:
                matched_stock_id = _find_stock_row_id_by_item_and_size(
                    stock_rows=stock_rows,
                    item_name=item.get("item_name"),
                    item_size=item.get("size"),
                    school_id=school_id,
                )

        from supabase_client import get_connection, release_connection
        import psycopg2.extras

        conn, pool = get_connection()
        conn.autocommit = False
        cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

        # Delete atomically with RETURNING so concurrent duplicate returns cannot double-credit stock
        cursor.execute("DELETE FROM invoice_items WHERE id = %s AND invoice_id = %s RETURNING *;", (str(item_id), str(invoice_id)))
        deleted_row = cursor.fetchone()
        if not deleted_row:
            conn.rollback()
            cursor.close()
            return jsonify({"message": "Invoice item not found or already returned"}), 404

        quantity_to_return = int(deleted_row.get("quantity") or 0)
        if stock_table and matched_stock_id and quantity_to_return > 0:
            allowed_stock_tables = {
                "school_stocks", "stocks", "stock", "school_stock",
                "school_stock_items", "uniform_stocks", "school_uniform_stocks",
                "samata_school_unifrom_cost", "samata_schools_unifrom_cost",
                "samata_school_uniform_cost", "samata_schools_uniform_cost",
            }
            safe_table = stock_table if stock_table in allowed_stock_tables else "school_stocks"
            cursor.execute(f"UPDATE {safe_table} SET stock = stock + %s WHERE id = %s;", (quantity_to_return, str(matched_stock_id)))

        # Recalculate remaining items and update/delete invoice atomically
        cursor.execute("SELECT * FROM invoice_items WHERE invoice_id = %s;", (str(invoice_id),))
        remaining_items = cursor.fetchall() or []

        if not remaining_items:
            cursor.execute("DELETE FROM invoices WHERE id = %s;", (str(invoice_id),))
            conn.commit()
            cursor.close()
            return jsonify({
                "message": "Item returned and invoice deleted successfully (no items remaining)",
                "deleted": True,
                "stock_restored": bool(matched_stock_id),
            }), 200

        new_subtotal = round(sum(float(it.get("unit_price") or 0) * int(it.get("quantity") or 0) for it in remaining_items), 2)
        tax_percent = float(invoice.get("tax_percent") or 0)
        new_tax_amount = round(new_subtotal * (tax_percent / 100), 2)
        new_total = round(new_subtotal + new_tax_amount, 2)
        has_pending = any(bool(it.get("is_pending", False) or (int(it.get("quantity_pending") or 0) > 0)) for it in remaining_items)

        cursor.execute(
            "UPDATE invoices SET subtotal = %s, tax_amount = %s, total = %s, has_pending_items = %s WHERE id = %s;",
            (new_subtotal, new_tax_amount, new_total, has_pending, str(invoice_id)),
        )
        conn.commit()
        cursor.close()

        return jsonify({
            "message": "Item returned and invoice updated successfully",
            "deleted": False,
            "stock_restored": bool(matched_stock_id),
        }), 200

    except Exception as e:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
        print(f"Return item error: {str(e)}")
        traceback.print_exc()
        return jsonify({"message": f"Server error: {str(e)}"}), 500
    finally:
        if conn:
            release_connection(conn, pool)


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
                    school_id=matched_item.get("school_id"),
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

