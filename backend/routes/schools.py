# School Routes
import csv
import io
from io import BytesIO
import re
from collections import defaultdict
import os
from flask import Blueprint, request, jsonify

try:
    from ..supabase_client import get_supabase
except ImportError:
    from supabase_client import get_supabase

schools_bp = Blueprint("schools", __name__)
supabase = get_supabase()


def check_viewer_access(school_id=None, allowed_tab=None):
    """
    Helper to check if the current user (passed via request headers)
    has permission to access the school/tab.
    Returns (is_allowed, response_or_none)
    """
    role = request.headers.get("X-User-Role", "").strip().lower()
    restricted_school_id = request.headers.get("X-User-School-Id", "").strip()
    
    if role == "viewer":
        if allowed_tab and allowed_tab not in ["billing", "stocks", "invoices"]:
            return False, (jsonify({"message": "Forbidden: Tab not allowed for Viewer role"}), 403)
            
        if school_id and str(school_id) != str(restricted_school_id):
            return False, (jsonify({"message": "Forbidden: School restriction mismatch"}), 403)
            
    return True, None


@schools_bp.before_request
def restrict_schools_bp():
    role = request.headers.get("X-User-Role", "").strip().lower()
    if role == "viewer":
        path = request.path
        method = request.method
        if "/stocks/shoes" in path or "/stocks/school/" in path or "/stocks/upload" in path:
            return jsonify({"message": "Forbidden for Viewer role"}), 403
        if path == "/schools" and method == "POST":
            return jsonify({"message": "Forbidden: Viewer cannot create school"}), 403


def _normalize_gender(value):
    token = str(value or "").strip().lower()
    if token in ["boy", "boys", "male", "m"]:
        return "boys"
    if token in ["girl", "girls", "female", "f"]:
        return "girls"
    return "default"


def _to_float(value, default=0.0):
    try:
        return float(str(value).strip())
    except Exception:
        return float(default)


def _to_int(value, default=0):
    try:
        return int(float(str(value).strip()))
    except Exception:
        return int(default)


def _normalize_header_token(value):
    return re.sub(r"[^a-z0-9]+", "", str(value or "").strip().lower())


def _get_row_value(row, aliases):
    if not isinstance(row, dict):
        return None

    for alias in aliases:
        if alias in row and row.get(alias) not in [None, ""]:
            return row.get(alias)

    normalized_row = {
        _normalize_header_token(key): val
        for key, val in row.items()
    }

    for alias in aliases:
        token = _normalize_header_token(alias)
        if token in normalized_row and normalized_row.get(token) not in [None, ""]:
            return normalized_row.get(token)

    return None


def _clean_item_name(value):
    raw = re.sub(r"[\s_-]+", " ", str(value or "").strip()).strip()
    if not raw:
        return ""
    lower = raw.lower()
    if re.match(r"^(boy|boys|male)\s+shirt$", lower):
        return "Boy Shirt"
    if re.match(r"^(girl|girls|female)\s+shirt$", lower):
        return "Girl Shirt"
    if lower in ["rubber band", "hair band", "hairband"]:
        return "Hair Band"
    if lower in ["pinafore", "pina"]:
        return "Pina"
    if lower in ["t shirt", "tshirt"]:
        return "T Shirt"
    if lower in ["track pant", "trackpant"]:
        return "Track Pant"
    if lower in ["pt suit", "ptsuit"]:
        return "Pt Suit"
    if lower in ["school bag", "bag"]:
        return "School Bag"
    return raw.title()


def _canonical_item_name(name):
    # Normalize spaces and lowercase
    s = re.sub(r"\s+", " ", str(name or "").strip()).lower()
    # Normalize boy/boys/girl/girls shirt
    s = re.sub(r"\bboys?\b", "boy", s)
    s = re.sub(r"\bgirls?\b", "girl", s)
    s = re.sub(r"\bpinafore\b", "pina", s)
    s = re.sub(r"\bshoes?\b", "shoes", s)
    s = re.sub(r"\bbag\b", "school bag", s)
    # Remove separators like underscores/dashes
    s = re.sub(r"[^a-z0-9\s]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _infer_db_field(item_name):
    token = re.sub(r"[^a-z0-9]+", "_", str(item_name or "").strip().lower()).strip("_")
    mapping = {
        "boy_shirt": "shirt",
        "girl_shirt": "shirt",
        "shirt": "shirt",
        "pant": "pant",
        "pina": "pina",
        "t_shirt": "t_shirt",
        "pt_suit": "sports_uniform",
        "track_pant": "track_pant",
        "tie": "tie",
        "belt": "belt",
        "socks": "socks_house",
        "shoes": "school_shoes",
        "school_shoes": "school_shoes",
        "house_shoes": "house_shoes",
        "blazer": "blazer",
        "school_bag": "school_bag",
        "hair_band": "hair_band",
        "hair_belt": "hair_belt",
        "pt_socks": "pt_socks",
    }
    return mapping.get(token, token or "item")


def _read_csv_file(file_obj):
    raw = file_obj.read()
    if isinstance(raw, str):
        text = raw
    else:
        try:
            text = raw.decode("utf-8-sig")
        except Exception:
            text = raw.decode("latin-1")

    reader = csv.DictReader(io.StringIO(text))
    rows = [row for row in reader if row]
    return rows


def _read_excel_file(file_obj):
    """Read an .xlsx file and return list of dict rows keyed by header"""
    raw = file_obj.read()
    if not raw:
        return []
    try:
        from openpyxl import load_workbook
    except Exception:
        # openpyxl not installed
        return []

    try:
        bio = BytesIO(raw)
        wb = load_workbook(filename=bio, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return []

        # find header row (first non-empty)
        header = None
        start_idx = 0
        for i, r in enumerate(rows):
            if any([c is not None and str(c).strip() != "" for c in r]):
                header = [str(c).strip() if c is not None else "" for c in r]
                start_idx = i + 1
                break
        if not header:
            return []

        out = []
        for r in rows[start_idx:]:
            if not any([c is not None and str(c).strip() != "" for c in r]):
                continue
            row = {}
            for col_idx, col_name in enumerate(header):
                key = col_name or f"col_{col_idx}"
                val = r[col_idx] if col_idx < len(r) else None
                row[str(key).strip()] = val
            out.append(row)
        return out
    except Exception:
        return []


def _build_catalog_rows(price_rows, school_id):
    grouped = {}

    for row in price_rows:
        standard = str(row.get("Standard") or row.get("standard") or "").strip()
        item_raw = row.get("Item") or row.get("item") or ""
        gender = _normalize_gender(row.get("Gender") or row.get("gender"))
        size = str(row.get("size") or row.get("Size") or row.get("SIZE") or "").strip()
        price = _to_float(row.get("Price") or row.get("price"), 0.0)

        if not item_raw:
            continue

        item_name = _clean_item_name(item_raw)
        item_token = item_name.lower()
        display_name = item_name.title()
        group_key = item_token

        if group_key not in grouped:
            grouped[group_key] = {
                "school_id": school_id,
                "item_name": display_name,
                "db_field": _infer_db_field(display_name),
                "sizes": set(),
                "price_map": {},
                "standard_price_map": {},
                "default_prices": [],
            }

        entry = grouped[group_key]
        safe_size = size or "-"
        
        if size:
            entry["sizes"].add(size)
            
        if safe_size not in entry["price_map"]:
            entry["price_map"][safe_size] = {}
        entry["price_map"][safe_size][gender] = price

        if standard:
            if standard not in entry["standard_price_map"]:
                entry["standard_price_map"][standard] = {}
            if safe_size not in entry["standard_price_map"][standard]:
                entry["standard_price_map"][standard][safe_size] = {}
            entry["standard_price_map"][standard][safe_size][gender] = price

        if price > 0:
            entry["default_prices"].append(price)

    catalog_rows = []
    for value in grouped.values():
        defaults = value.pop("default_prices", [])
        def size_sort_key(s):
            try:
                return (0, int(float(str(s).strip())), s)
            except ValueError:
                sizes_order = {
                    "xs": 1, "s": 2, "m": 3, "l": 4, "xl": 5,
                    "xxl": 6, "2xl": 6, "3xl": 7, "4xl": 8, "5xl": 9, "-": 99
                }
                s_lower = str(s).strip().lower()
                if s_lower in sizes_order:
                    return (1, sizes_order[s_lower], s)
                return (2, s_lower, s)
        sizes = sorted(list(value["sizes"]), key=size_sort_key)
        value["sizes"] = sizes if sizes else ["XS", "S", "M", "L", "XL"]
        value["default_price"] = round((sum(defaults) / len(defaults)), 2) if defaults else 0
        catalog_rows.append(value)

    return catalog_rows


def _build_stock_rows(price_rows, school_id):
    stock_rows = []
    
    # Pre-fetch standard price configurations strictly from uniform_prices_each_school scoped by school_id
    staging_by_item_size = {}
    try:
        staging_res = supabase.table("uniform_prices_each_school").select("*").eq("school_id", school_id).execute()
        staging_data = staging_res.data or []
        for r in staging_data:
            item_norm = " ".join(str(r.get("Item") or r.get("item") or "").strip().lower().split())
            
            raw_size = r.get("size") or r.get("Size")
            if raw_size is None or str(raw_size).strip().lower() in ["none", "null", "nan", ""]:
                size_norm = ""
            else:
                size_norm = " ".join(str(raw_size).strip().lower().split())
                
            key = (item_norm, size_norm)
            if key not in staging_by_item_size:
                staging_by_item_size[key] = []
            staging_by_item_size[key].append(r)
    except Exception as e:
        print(f"[SCHOOLS] Error pre-fetching from uniform_prices_each_school: {e}")

    for row in price_rows:
        raw_item = str(_get_row_value(row, ["Item", "item", "Article", "Articles", "Product"]) or "").strip()
        if not raw_item:
            continue
        item = _clean_item_name(raw_item)
            
        size = re.sub(r"\s+", " ", str(_get_row_value(row, ["size", "Size", "SIZE"]) or "").strip())
        stock = _to_int(
            _get_row_value(row, [
                "Available Stock", "Available_Stock", "available stock", "available_stock", "availablestock", "AvailableStock",
                "Stock", "stock", "Stocks", "stocks", "Qty", "qty", "Quantity", "quantity", "Opening Stock", "Opening_Stock"
            ]),
            0,
        )
        
        # Normalize item and size for matching against uniform_prices_each_school
        item_norm = " ".join(_clean_item_name(item).lower().split())
        if size is None or str(size).strip().lower() in ["none", "null", "nan", ""]:
            size_norm = ""
        else:
            size_norm = " ".join(str(size).strip().lower().split())
            
        key = (item_norm, size_norm)
        matches = staging_by_item_size.get(key)
        
        if matches:
            # Generate a row for each match, updating the stock
            for m in matches:
                std = str(m.get("Standard") or m.get("standard") or "").strip()
                gnd = str(m.get("Gender") or m.get("gender") or "").strip().lower()
                prc = _to_float(m.get("Price") or m.get("price"), 0.0)
                
                if gnd not in ["boy", "girl"]:
                    # For unisex/unsized items, store duplicate records for boy and girl
                    stock_rows.append({
                        "school_id": school_id,
                        "standard": std,
                        "item": item,
                        "gender": "boy",
                        "size": size,
                        "price": prc,
                        "stock": stock,
                    })
                    stock_rows.append({
                        "school_id": school_id,
                        "standard": std,
                        "item": item,
                        "gender": "girl",
                        "size": size,
                        "price": prc,
                        "stock": stock,
                    })
                else:
                    stock_rows.append({
                        "school_id": school_id,
                        "standard": std,
                        "item": item,
                        "gender": gnd,
                        "size": size,
                        "price": prc,
                        "stock": stock,
                    })
            continue
        
        # Fallback/standard behavior (for 6-column sheet or if no matches found)
        standard = str(_get_row_value(row, ["Standard", "standard", "Class", "class"]) or "").strip()
        gender = str(_get_row_value(row, ["Gender", "gender", "Sex", "sex"]) or "").strip()
        price = _to_float(_get_row_value(row, ["Price", "price", "Rate", "rate"]), 0.0)
        
        normalized_gender = gender.strip().lower()
        if normalized_gender not in ["boy", "girl"]:
            # For unisex/unsized items, store duplicate records for boy and girl
            stock_rows.append({
                "school_id": school_id,
                "standard": standard,
                "item": item,
                "gender": "boy",
                "size": size,
                "price": price,
                "stock": stock,
            })
            stock_rows.append({
                "school_id": school_id,
                "standard": standard,
                "item": item,
                "gender": "girl",
                "size": size,
                "price": price,
                "stock": stock,
            })
        else:
            stock_rows.append({
                "school_id": school_id,
                "standard": standard,
                "item": item,
                "gender": normalized_gender,
                "size": size,
                "price": price,
                "stock": stock,
            })
            
    # Deduplicate by (standard, item, gender, size) so case variants never create duplicate stock rows
    deduped = {}
    for sr in stock_rows:
        dkey = (
            _normalize_standard(sr.get("standard")),
            _normalize_item_token(sr.get("item")),
            _normalize_gender(sr.get("gender")),
            re.sub(r"\s+", " ", str(sr.get("size") or "").strip().lower()),
        )
        deduped[dkey] = sr
    return list(deduped.values())


_CACHED_STOCK_TABLE = None
_CACHED_STUDENTS_TABLE = None


def _resolve_stock_table():
    global _CACHED_STOCK_TABLE
    if _CACHED_STOCK_TABLE:
        return _CACHED_STOCK_TABLE
    # Keep multiple name variants to support historical typo variants in existing DBs.
    candidates = [
        "school_stocks",
        "stocks",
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
    print("[ERROR] No pricing table found")
    return None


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
    return None


def _normalize_item_token(value):
    token = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")
    return re.sub(r"_+", "_", token)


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


def _chunked(values, size=200):
    for i in range(0, len(values), size):
        yield values[i:i + size]

# Default initial stock value when a school uploads a sheet without a separate 'initial' column.
INITIAL_STOCK_DEFAULT = int(os.getenv("INITIAL_STOCK_DEFAULT", "200"))


def _build_stock_match_key(standard, item, gender, size):
    return (
        _normalize_standard(standard),
        _normalize_item_token(item),
        _normalize_gender(gender),
        re.sub(r"\s+", " ", str(size or "").strip().lower()),
    )


def _insert_rows_in_chunks(table_name, rows, chunk_size=500):
    if not rows:
        return
    for i in range(0, len(rows), chunk_size):
        supabase.table(table_name).insert(rows[i:i + chunk_size]).execute()

@schools_bp.route("/schools", methods=["GET"])
def get_schools():
    """Get all schools"""
    try:
        role = request.headers.get("X-User-Role", "").strip().lower()
        restricted_school_id = request.headers.get("X-User-School-Id", "").strip()
        if role == "viewer" and restricted_school_id:
            response = supabase.table("schools").select("*").eq("id", restricted_school_id).execute()
            data = response.data if response.data else []
            return jsonify({
                "data": data,
                "count": len(data)
            }), 200

        response = supabase.table("schools").select("*").execute()
        return jsonify({
            "data": response.data if response.data else [],
            "count": len(response.data) if response.data else 0
        }), 200
    except Exception as e:
        print(f"Get schools error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500

@schools_bp.route("/schools", methods=["POST"])
def create_school():
    """
    Create a new school
    Expected payload: { school_name, address, contact_person, contact_person_number, academic_year }
    """
    try:
        data = request.get_json(silent=True) if request.is_json else request.form.to_dict()
        data = data or {}
        
        school_name = str(data.get("school_name") or "").strip()
        address = str(data.get("address") or "").strip()
        contact_person = str(data.get("contact_person") or "").strip()
        contact_person_number = str(data.get("contact_person_number") or "").strip()
        academic_year = str(data.get("academic_year") or "2024-2025").strip()
        
        if not school_name:
            return jsonify({"message": "School name is required"}), 400
        
        insert_response = supabase.table("schools").insert({
            "school_name": school_name,
            "address": address,
            "contact_person": contact_person,
            "contact_person_number": contact_person_number,
            "academic_year": academic_year
        }).execute()
        
        if not insert_response.data:
            return jsonify({"message": "Failed to create school"}), 500

        school = insert_response.data[0]
        file_obj = request.files.get("file")

        if file_obj:
            filename = str(file_obj.filename or "").lower()
            rows = []
            if filename.endswith(".csv"):
                rows = _read_csv_file(file_obj)
            elif filename.endswith(".xlsx") or filename.endswith(".xls"):
                rows = _read_excel_file(file_obj)
                if not rows:
                    # Try CSV fallback for weird xls content
                    try:
                        file_obj.stream.seek(0)
                        rows = _read_csv_file(file_obj)
                    except Exception:
                        rows = []
            else:
                return jsonify({
                    "message": "School created, but pricing import supports CSV or XLSX only. Please upload a .csv or .xlsx file."
                }), 201
            stock_rows = _build_stock_rows(rows, school.get("id"))
            if stock_rows:
                print(f"[SCHOOLS] Parsed {len(stock_rows)} price rows for school {school.get('id')}")
                try:
                    prices_rows = []
                    for r in stock_rows:
                        prices_rows.append({
                            "school_id": school.get("id"),
                            "Standard": str(r.get("standard") or ""),
                            "Item": str(r.get("item") or ""),
                            "Gender": str(r.get("gender") or ""),
                            "size": r.get("size") if r.get("size") is not None else None,
                            "Price": str(r.get("price") or "0"),
                            "Stock": str(r.get("stock") or "0")
                        })
                    supabase.table("uniform_prices_each_school").delete().eq("school_id", school.get("id")).execute()
                    _insert_rows_in_chunks("uniform_prices_each_school", prices_rows)
                    print(f"[SCHOOLS] Synced {len(prices_rows)} rows to uniform_prices_each_school for new school")
                except Exception as e:
                    print(f"[SCHOOLS] Error writing to uniform_prices_each_school: {e}")
        
        return jsonify({
            "message": "School added successfully",
            "data": school
        }), 201
        
    except Exception as e:
        print(f"Create school error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500

@schools_bp.route("/schools/<school_id>", methods=["GET"])
def get_school(school_id):
    """Get a specific school by ID"""
    try:
        response = supabase.table("schools").select("*").eq("id", school_id).execute()
        
        if not response.data or len(response.data) == 0:
            return jsonify({"message": "School not found"}), 404
        
        return jsonify({
            "data": response.data[0]
        }), 200
        
    except Exception as e:
        print(f"Get school error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500


def _natural_sort_key(size_str):
    # Try to convert to float/int if it's purely numeric
    try:
        s = str(size_str).strip()
        if s.isdigit():
            return (0, int(s), s)
        return (0, float(s), s)
    except ValueError:
        pass
    
    # Standard clothing sizes
    sizes_order = {
        "xxs": 1, "xs": 2, "s": 3, "m": 4, "l": 5, "xl": 6,
        "xxl": 7, "3xl": 8, "4xl": 9, "5xl": 10, "-": 99
    }
    s_lower = str(size_str).strip().lower()
    if s_lower in sizes_order:
        return (1, sizes_order[s_lower], size_str)
        
    return (2, s_lower, size_str)


@schools_bp.route("/uniform-catalog/<school_id>", methods=["GET"])
def get_uniform_catalog(school_id):
    """Get uniform catalog for a school"""
    try:
        is_allowed, err_resp = check_viewer_access(school_id=school_id)
        if not is_allowed:
            return err_resp

        items = []
        
        # 1. Primary: Fetch configurations directly from uniform_prices_each_school
        try:
            prices_res = supabase.table("uniform_prices_each_school").select("*").eq("school_id", school_id).execute()
            prices_rows = prices_res.data or []
            if prices_rows:
                items = _build_catalog_rows(prices_rows, school_id)
                print(f"[SCHOOLS] Built uniform catalog of {len(items)} items directly from uniform_prices_each_school for school {school_id}")
        except Exception as e:
            print(f"[SCHOOLS] Warning: Failed to query uniform_prices_each_school: {e}")
            
        # 2. Fallback: If no items found, query school_stocks/stock_table (uploaded stock)
        if not items:
            stock_table = _resolve_stock_table()
            if stock_table:
                try:
                    stock_rows = supabase.table(stock_table).select("*").eq("school_id", school_id).execute().data or []
                    if stock_rows:
                        items = _build_catalog_rows(stock_rows, school_id)
                        print(f"[SCHOOLS] Built uniform catalog fallback of {len(items)} items from stock table for school {school_id}")
                except Exception as e:
                    pass
        # 3. Dynamic Filter: Keep only the sizes present in the uploaded stock table (if stock is uploaded)
        if items:
            stock_table = _resolve_stock_table()
            if stock_table:
                try:
                    stock_rows = supabase.table(stock_table).select("item, size").eq("school_id", school_id).execute().data or []
                    if stock_rows:
                        available_sizes_by_item = defaultdict(set)
                        for row in stock_rows:
                            item_name = _canonical_item_name(row.get("item") or row.get("Item") or "")
                            size = str(row.get("size") or row.get("Size") or "").strip()
                            if item_name and size:
                                available_sizes_by_item[item_name].add(size)

                        # Natural size sorting key
                        def local_size_sort_key(s):
                            try:
                                return (0, int(float(str(s).strip())), s)
                            except ValueError:
                                sizes_order = {
                                    "xs": 1, "s": 2, "m": 3, "l": 4, "xl": 5,
                                    "xxl": 6, "2xl": 6, "3xl": 7, "4xl": 8, "5xl": 9, "-": 99
                                }
                                s_lower = str(s).strip().lower()
                                if s_lower in sizes_order:
                                    return (1, sizes_order[s_lower], s)
                                return (2, s_lower, s)

                        for item in items:
                            item_token = _canonical_item_name(item["item_name"])
                            allowed_sizes = available_sizes_by_item.get(item_token, set())
                            
                            # Fallback: look for key overlap, e.g. "pina" matches "girls pina"
                            if not allowed_sizes:
                                allowed_sizes = set()
                                for k, sizes in available_sizes_by_item.items():
                                    if k in item_token or item_token in k:
                                        allowed_sizes.update(sizes)
                                        
                            if allowed_sizes:
                                item["sizes"] = sorted(list(allowed_sizes), key=local_size_sort_key)
                except Exception as filter_err:
                    print(f"[SCHOOLS] Warning: Failed to filter catalog sizes by stock: {filter_err}")

        # Fallback for local development: if Supabase returned no items,
        # try to load a pre-generated catalog JSON from backend_data/<school_id>_catalog.json
        if not items:
            try:
                data_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'backend_data'))
                local_catalog_path = os.path.join(data_dir, f"{school_id}_catalog.json")
                print(f"[DEBUG] Looking for local catalog at: {local_catalog_path}")
                print(f"[DEBUG] exists: {os.path.exists(local_catalog_path)}")
                if os.path.exists(local_catalog_path):
                    with open(local_catalog_path, 'r', encoding='utf-8') as fh:
                        import json
                        parsed = json.load(fh)
                        if isinstance(parsed, dict) and isinstance(parsed.get('items'), list):
                            items = parsed.get('items')
                            print(f"[INFO] Loaded local catalog for school {school_id} from {local_catalog_path}")
            except Exception as e:
                print(f"Failed to load local catalog fallback for {school_id}: {e}")

        # 3. Dynamic Stock Sizes override: Fetch actual sizes from the Available Stock section (stock_table)
        stock_table = _resolve_stock_table()
        if stock_table:
            try:
                stock_res = supabase.table(stock_table).select("item, size").eq("school_id", school_id).execute()
                stock_rows = stock_res.data or []
                if stock_rows:
                    sizes_by_item = {}
                    for r in stock_rows:
                        raw_item = r.get("item") or ""
                        if not raw_item:
                            continue
                        item_key = _clean_item_name(raw_item).lower()
                        
                        raw_size = r.get("size")
                        if raw_size is None or str(raw_size).strip().lower() in ["none", "null", "nan", ""]:
                            continue
                        
                        size_str = str(raw_size).strip()
                        if not size_str:
                            continue
                            
                        if item_key not in sizes_by_item:
                            sizes_by_item[item_key] = set()
                        sizes_by_item[item_key].add(size_str)
                    
                    # Apply stock-based sizes to catalog items, merging them with existing pricing catalog sizes
                    for item in items:
                        item_key = item.get("item_name", "").lower()
                        if item_key in sizes_by_item and sizes_by_item[item_key]:
                            existing_sizes = item.get("sizes") or []
                            # Ignore default standard placeholder sizes if we have custom stock sizes
                            if len(existing_sizes) == 5 and set(existing_sizes) == {"XS", "S", "M", "L", "XL"}:
                                existing_sizes = []
                            
                            combined_sizes = set(existing_sizes).union(sizes_by_item[item_key])
                            cleaned_sizes = set()
                            for s in combined_sizes:
                                s_str = str(s).strip()
                                if s_str and s_str.lower() not in ["none", "null", "nan"]:
                                    cleaned_sizes.add(s_str)
                            if cleaned_sizes:
                                item["sizes"] = sorted(list(cleaned_sizes), key=_natural_sort_key)
            except Exception as e:
                print(f"[SCHOOLS] Error dynamically merging stock-based sizes: {e}")

        return jsonify({"items": items}), 200
    except Exception as e:
        print(f"Get uniform catalog error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}", "items": []}), 500


@schools_bp.route("/stocks/upload", methods=["POST"])
def upload_stocks():
    """Upload stock CSV and store records in the stock table"""
    try:
        school_id = str(request.form.get("school_id", "")).strip()
        file_obj = request.files.get("file")

        if not school_id:
            return jsonify({"success": False, "message": "school_id is required"}), 400
        if not file_obj:
            return jsonify({"success": False, "message": "Stock file is required"}), 400

        filename = str(file_obj.filename or "").lower()
        rows = []
        if filename.endswith(".csv"):
            rows = _read_csv_file(file_obj)
        elif filename.endswith(".xlsx") or filename.endswith(".xls"):
            rows = _read_excel_file(file_obj)
            if not rows:
                try:
                    file_obj.stream.seek(0)
                    rows = _read_csv_file(file_obj)
                except Exception:
                    rows = []
        else:
            return jsonify({"success": False, "message": "Stock upload supports CSV or XLSX only"}), 400
        stock_rows = _build_stock_rows(rows, school_id)
        stock_table = _resolve_stock_table()

        if not stock_table:
            return jsonify({
                "success": False,
                "message": "No stock table found. Create samata_school_uniform_cost in Supabase."
            }), 500

        try:
            supabase.table(stock_table).delete().eq("school_id", school_id).execute()
            _insert_rows_in_chunks(stock_table, stock_rows)
        except Exception:
            bare_rows = [{k: v for k, v in row.items() if k != "school_id"} for row in stock_rows]
            _insert_rows_in_chunks(stock_table, bare_rows)

        return jsonify({
            "success": True,
            "message": "Stocks uploaded successfully",
            "count": len(stock_rows)
        }), 200
    except Exception as e:
        print(f"Upload stocks error: {str(e)}")
        return jsonify({"success": False, "message": f"Server error: {str(e)}"}), 500


@schools_bp.route("/stocks", methods=["GET"])
def get_stocks():
    """Get stock rows for a school"""
    try:
        school_id = str(request.args.get("school_id", "")).strip()
        is_allowed, err_resp = check_viewer_access(school_id=school_id)
        if not is_allowed:
            return err_resp

        stock_table = _resolve_stock_table()

        if not stock_table:
            return jsonify({"success": True, "stocks": []}), 200

        if school_id:
            try:
                response = supabase.table(stock_table).select("*").eq("school_id", school_id).execute()
                rows = response.data if response.data else []
            except Exception:
                response = supabase.table(stock_table).select("*").execute()
                rows = response.data if response.data else []
                rows = [row for row in rows if str(row.get("school_id", "")).strip() in ["", school_id]]
        else:
            response = supabase.table(stock_table).select("*").execute()
            rows = response.data if response.data else []
        normalized = []
        for row in rows:
            normalized.append({
                "standard": row.get("standard") or row.get("Standard") or "",
                "item": row.get("item") or row.get("Item") or "",
                "gender": row.get("gender") or row.get("Gender") or "",
                "size": row.get("size") or row.get("Size") or "",
                "price": _to_float(row.get("price") or row.get("Price"), 0),
                "stock": _to_int(row.get("stock") or row.get("Stock"), 0),
            })

        return jsonify({"success": True, "stocks": normalized}), 200
    except Exception as e:
        print(f"Get stocks error: {str(e)}")
        return jsonify({"success": False, "stocks": [], "message": f"Server error: {str(e)}"}), 500


def _standard_sort_key(std):
    std_clean = str(std or "").strip().lower()
    if std_clean == "nursery":
        return (0, 0, "nursery")
    if std_clean == "lkg":
        return (0, 1, "lkg")
    if std_clean == "ukg":
        return (0, 2, "ukg")
    
    # Try parsing number
    match = re.search(r"\d+", std_clean)
    if match:
        return (1, int(match.group(0)), std_clean)
    return (2, 0, std_clean)


@schools_bp.route("/stocks/total-sold-report", methods=["GET"])
def get_total_sold_report():
    """Get standard-wise sold quantity matrix for products present in school stock table."""
    try:
        school_id = str(request.args.get("school_id", "")).strip()
        is_allowed, err_resp = check_viewer_access(school_id=school_id)
        if not is_allowed:
            return err_resp

        if not school_id:
            return jsonify({"success": False, "message": "school_id is required", "columns": [], "rows": []}), 400

        stock_table = _resolve_stock_table()
        if not stock_table:
            empty_rows = [{"standard": str(i), "total": 0} for i in range(1, 11)]
            return jsonify({"success": True, "columns": [], "rows": empty_rows}), 200

        try:
            stock_rows = supabase.table(stock_table).select("item, school_id, standard").eq("school_id", school_id).execute().data or []
        except Exception:
            stock_rows = supabase.table(stock_table).select("item, school_id, standard").execute().data or []
            stock_rows = [row for row in stock_rows if str(row.get("school_id", "")).strip() in ["", school_id]]

        # Gather distinct standards present in stock dynamically
        distinct_stds = set()
        for row in stock_rows:
            std_val = str(row.get("standard") or "").strip()
            if std_val:
                distinct_stds.add(std_val)

        if not distinct_stds:
            distinct_stds = {str(i) for i in range(1, 11)}

        sorted_stds = sorted(list(distinct_stds), key=_standard_sort_key)

        product_tokens = sorted({
            _normalize_item_token(row.get("item"))
            for row in stock_rows
            if _normalize_item_token(row.get("item"))
        })

        rows_out = []
        sold_by_standard = {std: defaultdict(int) for std in sorted_stds}

        all_invoices = []
        offset = 0
        limit = 1000
        while True:
            invoice_response = (
                supabase.table("invoices")
                .select("id, student_id, status")
                .eq("school_id", school_id)
                .range(offset, offset + limit - 1)
                .execute()
            )
            data = invoice_response.data or []
            all_invoices.extend(data)
            if len(data) < limit:
                break
            offset += limit
        invoices = all_invoices
        paid_invoices = [inv for inv in invoices if str(inv.get("status") or "").strip().lower() == "paid"]

        invoice_ids = [str(inv.get("id")).strip() for inv in paid_invoices if inv.get("id") is not None]
        student_ids = list({str(inv.get("student_id")).strip() for inv in paid_invoices if inv.get("student_id") is not None})

        students_table = _resolve_students_table()
        student_std_map = {}
        if students_table and student_ids:
            for id_batch in _chunked(student_ids):
                student_rows = supabase.table(students_table).select("id, std").in_("id", id_batch).execute().data or []
                for student in student_rows:
                    student_std_map[str(student.get("id"))] = _normalize_standard(student.get("std"))

        invoice_std_map = {}
        for inv in paid_invoices:
            inv_id = str(inv.get("id")).strip()
            std = student_std_map.get(str(inv.get("student_id")))
            if inv_id and std in sold_by_standard:
                invoice_std_map[inv_id] = std

        if invoice_ids and product_tokens:
            for invoice_batch in _chunked(invoice_ids):
                item_rows = []
                offset = 0
                limit = 1000
                while True:
                    batch_resp = (
                        supabase.table("invoice_items")
                        .select("invoice_id, item_name, quantity")
                        .in_("invoice_id", invoice_batch)
                        .range(offset, offset + limit - 1)
                        .execute()
                    )
                    chunk_data = batch_resp.data or []
                    item_rows.extend(chunk_data)
                    if len(chunk_data) < limit:
                        break
                    offset += limit
                for item in item_rows:
                    invoice_id = str(item.get("invoice_id")).strip()
                    std = invoice_std_map.get(invoice_id)
                    if std not in sold_by_standard:
                        continue

                    item_token = _normalize_item_token(item.get("item_name"))
                    if item_token not in product_tokens:
                        continue

                    qty = _to_int(item.get("quantity"), 0)
                    if qty > 0:
                        sold_by_standard[std][item_token] += qty

        for std_key in sorted_stds:
            row = {"standard": std_key}
            total = 0
            for token in product_tokens:
                value = int(sold_by_standard[std_key].get(token, 0))
                row[token] = value
                total += value
            row["total"] = total
            rows_out.append(row)

        return jsonify({"success": True, "columns": product_tokens, "rows": rows_out}), 200
    except Exception as e:
        print(f"Get total sold report error: {str(e)}")
        return jsonify({"success": False, "message": f"Server error: {str(e)}", "columns": [], "rows": []}), 500


@schools_bp.route("/stocks/total-remaining-report", methods=["GET"])
def get_total_remaining_report():
    """Get remaining stock records for XLS export in table format."""
    try:
        school_id = str(request.args.get("school_id", "")).strip()
        is_allowed, err_resp = check_viewer_access(school_id=school_id)
        if not is_allowed:
            return err_resp

        if not school_id:
            return jsonify({"success": False, "message": "school_id is required", "rows": []}), 400

        stock_table = _resolve_stock_table()
        if not stock_table:
            return jsonify({"success": True, "rows": []}), 200

        try:
            stock_rows = supabase.table(stock_table).select("*").eq("school_id", school_id).order("standard", desc=False).execute().data or []
        except Exception:
            stock_rows = supabase.table(stock_table).select("*").order("standard", desc=False).execute().data or []
            stock_rows = [row for row in stock_rows if str(row.get("school_id", "")).strip() in ["", school_id]]

        # Compute actual sold_stock from paid invoices for this school (never hardcoded defaults)
        sold_by_item_size = defaultdict(int)
        try:
            paid_invs = (
                supabase.table("invoices")
                .select("id, status")
                .eq("school_id", school_id)
                .execute()
                .data or []
            )
            paid_inv_ids = [
                str(inv.get("id")).strip()
                for inv in paid_invs
                if str(inv.get("status") or "").strip().lower() == "paid" and inv.get("id")
            ]
            for id_batch in _chunked(paid_inv_ids, 200):
                inv_items = (
                    supabase.table("invoice_items")
                    .select("item_name, size, quantity")
                    .in_("invoice_id", id_batch)
                    .execute()
                    .data or []
                )
                for it in inv_items:
                    it_token = _normalize_item_token(it.get("item_name"))
                    sz_token = str(it.get("size") or "").strip().lower()
                    if sz_token == "-":
                        sz_token = ""
                    sold_by_item_size[(it_token, sz_token)] += _to_int(it.get("quantity"), 0)
        except Exception as e:
            print(f"[SCHOOLS] Warning computing sold_stock in remaining report: {e}")

        # Aggregate stock rows by (item.lower(), size.lower()) so multiple standards/genders sum accurately
        grouped = {}
        for row in stock_rows:
            standard = str(row.get("standard") or "").strip()
            item = str(row.get("item") or "").strip()
            gender = str(row.get("gender") or "").strip()
            size = str(row.get("size") or row.get("Size") or row.get("SIZE") or "").strip()
            stock = _to_int(row.get("stock"), 0)

            if not item:
                continue

            key = (item.lower(), size.lower())
            if key not in grouped:
                it_token = _normalize_item_token(item)
                grouped[key] = {
                    "standard": standard,
                    "item": item,
                    "gender": gender,
                    "size": size,
                    "stock": stock,
                    "sold_stock": sold_by_item_size.get((it_token, size.lower()), 0),
                }
            else:
                grouped[key]["stock"] += stock

        deduplicated_rows = list(grouped.values())

        # Natural size sorting key for Python sorting
        def natural_size_sort_key(s):
            try:
                return (0, int(float(str(s).strip())), s)
            except ValueError:
                sizes_order = {
                    "xs": 1, "s": 2, "m": 3, "l": 4, "xl": 5,
                    "xxl": 6, "2xl": 6, "3xl": 7, "4xl": 8, "5xl": 9, "-": 99
                }
                s_lower = str(s).strip().lower()
                if s_lower in sizes_order:
                    return (1, sizes_order[s_lower], s)
                return (2, s_lower, s)

        deduplicated_rows.sort(key=lambda x: (
            x["item"].lower(),
            natural_size_sort_key(x["size"])
        ))

        return jsonify({"success": True, "rows": deduplicated_rows}), 200
    except Exception as e:
        print(f"Get total remaining report error: {str(e)}")
        return jsonify({"success": False, "message": f"Server error: {str(e)}", "rows": []}), 500

@schools_bp.route("/stocks/shoes", methods=["GET"])
def get_shoe_stocks():
    """Get all shoe stocks for a school"""
    try:
        school_id = request.args.get("school_id")
        if not school_id:
            return jsonify({"success": False, "message": "School ID is required"}), 400
        
        response = supabase.table("shoe_stocks").select("*").eq("school_id", school_id).execute()
        return jsonify({
            "success": True,
            "stocks": response.data if response.data else []
        }), 200
    except Exception as e:
        print(f"Get shoe stocks error: {str(e)}")
        return jsonify({"success": False, "message": f"Server error: {str(e)}", "stocks": []}), 500

@schools_bp.route("/stocks/shoes/upload", methods=["POST"])
def upload_shoe_stocks():
    """Upload shoe stock spreadsheet (CSV format) for a school"""
    try:
        school_id = request.form.get("school_id")
        if not school_id:
            return jsonify({"success": False, "message": "School ID is required"}), 400

        file_obj = request.files.get("file")
        if not file_obj:
            return jsonify({"success": False, "message": "No file uploaded"}), 400

        # Read CSV file
        rows = _read_csv_file(file_obj)
        if not rows:
            return jsonify({"success": False, "message": "CSV file is empty or invalid"}), 400

        shoe_rows = []
        for row in rows:
            # We support multiple casing variants for headers
            item_name = _get_row_value(row, ["Item Name", "item_name", "item", "Item"])
            size = _get_row_value(row, ["Size", "size"])
            price = _to_float(_get_row_value(row, ["Price", "price"]), 0.0)
            stock = _to_int(_get_row_value(row, ["Stock", "stock"]), 0)

            if not item_name or not size:
                continue

            shoe_rows.append({
                "school_id": school_id,
                "item_name": str(item_name).strip(),
                "size": str(size).strip(),
                "price": price,
                "stock": stock
            })

        if not shoe_rows:
            return jsonify({"success": False, "message": "No valid shoe stock rows parsed. Please check headers: Item Name, Size, Price, Stock"}), 400

        # Replace existing shoe stocks for this school
        try:
            supabase.table("shoe_stocks").delete().eq("school_id", school_id).execute()
            _insert_rows_in_chunks("shoe_stocks", shoe_rows)
        except Exception as e:
            print(f"Failed database writing for shoe_stocks: {str(e)}")
            return jsonify({"success": False, "message": f"Database error: {str(e)}"}), 500

        return jsonify({
            "success": True,
            "message": f"Successfully uploaded {len(shoe_rows)} shoe stock records",
            "count": len(shoe_rows)
        }), 200
    except Exception as e:
        print(f"Upload shoe stocks error: {str(e)}")
        return jsonify({"success": False, "message": f"Server error: {str(e)}"}), 500

@schools_bp.route("/stocks/shoes/delete/<item_id>", methods=["DELETE", "OPTIONS"])
def delete_shoe_stock(item_id):
    """Delete a specific shoe stock record"""
    if request.method == "OPTIONS":
        return jsonify({"success": True}), 200
    try:
        supabase.table("shoe_stocks").delete().eq("id", item_id).execute()
        return jsonify({"success": True, "message": "Shoe stock record deleted successfully"}), 200
    except Exception as e:
        print(f"Delete shoe stock error: {str(e)}")
        return jsonify({"success": False, "message": f"Server error: {str(e)}"}), 500

@schools_bp.route("/stocks/shoes/invoice", methods=["POST"])
def create_shoe_invoice():
    """Create a new shoe invoice and decrement stock for all items"""
    try:
        data = request.get_json(silent=True) or {}
        school_id = data.get("school_id")
        student_id = data.get("student_id")
        created_by = data.get("created_by", "Staff")
        status = str(data.get("status") or "Paid").strip()

        if status not in ["Paid", "Draft"]:
            status = "Paid"

        if not school_id or not student_id:
            return jsonify({"success": False, "message": "Missing school_id or student_id"}), 400

        # Handle items list
        items = data.get("items")
        if not items:
            # Fallback to single item payload for backward compatibility
            item_name = data.get("item_name")
            size = data.get("size")
            quantity = int(data.get("quantity", 1))
            pending_quantity = int(data.get("pending_quantity", 0))
            unit_price = float(data.get("unit_price", 0.0))
            
            if not item_name or not size:
                return jsonify({"success": False, "message": "Missing required fields"}), 400
                
            items = [{
                "item_name": item_name,
                "size": size,
                "quantity": quantity,
                "pending_quantity": pending_quantity,
                "unit_price": unit_price
            }]

        # Generate a unique shoe invoice number like SHOE-INV-00001
        try:
            response = supabase.table("shoe_invoices")\
                .select("invoice_number")\
                .ilike("invoice_number", "SHOE-INV-0%")\
                .order("invoice_number", desc=True)\
                .limit(1)\
                .execute()
            
            last_no = None
            if response.data and len(response.data) > 0:
                last_no = response.data[0].get("invoice_number")
            
            next_num = 1
            if last_no and last_no.startswith("SHOE-INV-"):
                try:
                    numeric_part = last_no.replace("SHOE-INV-", "").strip()
                    next_num = int(numeric_part) + 1
                except Exception:
                    next_num = 1
            
            invoice_number = f"SHOE-INV-{next_num:05d}"
        except Exception as e:
            print(f"Error generating shoe invoice sequence: {e}")
            import random
            random_suffix = "".join(random.choices("0123456789", k=5))
            invoice_number = f"SHOE-INV-{random_suffix}"

        # 1. Calculate combined total
        total = sum(int(it.get("quantity", 1)) * float(it.get("unit_price", 0.0)) for it in items)

        # 2. Insert shoe_invoice, items, and decrement shoe_stocks atomically
        from supabase_client import get_connection, release_connection
        import psycopg2.extras

        conn, pool = get_connection()
        try:
            conn.autocommit = False
            cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

            cursor.execute(
                """INSERT INTO shoe_invoices (school_id, student_id, invoice_number, created_by, status, total)
                   VALUES (%s, %s, %s, %s, %s, %s) RETURNING *;""",
                (school_id, student_id, invoice_number, created_by, status, total),
            )
            created_invoice = dict(cursor.fetchone())
            invoice_id = created_invoice["id"]

            for it in items:
                it_name = it.get("item_name")
                it_size = it.get("size")
                it_qty = int(it.get("quantity", 1))
                it_pending = int(it.get("pending_quantity", 0))
                it_price = float(it.get("unit_price", 0.0))

                saved_size = f"{it_size} (Pending: {it_pending})" if it_pending > 0 else it_size
                cursor.execute(
                    """INSERT INTO shoe_invoice_items (invoice_id, item_name, size, quantity, unit_price)
                       VALUES (%s, %s, %s, %s, %s);""",
                    (invoice_id, it_name, saved_size, it_qty, it_price),
                )

                # Atomic stock check & decrement (ONLY if status is NOT Draft and it_qty > 0)
                if status.lower() != "draft" and it_qty > 0:
                    cursor.execute(
                        """UPDATE shoe_stocks SET stock = stock - %s
                           WHERE school_id = %s AND item_name = %s AND size = %s AND stock >= %s RETURNING id;""",
                        (it_qty, school_id, it_name, it_size, it_qty),
                    )
                    if not cursor.fetchone():
                        conn.rollback()
                        cursor.close()
                        return jsonify({
                            "success": False,
                            "message": f"Insufficient shoe stock for {it_name} (Size: {it_size}). Requested: {it_qty}",
                        }), 400

            conn.commit()
            cursor.close()
        except Exception as tx_err:
            conn.rollback()
            raise tx_err
        finally:
            release_connection(conn, pool)

        return jsonify({
            "success": True,
            "message": "Shoe invoice created successfully",
            "invoice": created_invoice
        }), 201
    except Exception as e:
        print(f"Create shoe invoice error: {str(e)}")
        return jsonify({"success": False, "message": f"Server error: {str(e)}"}), 500

@schools_bp.route("/stocks/shoes/invoices", methods=["GET"])
def get_shoe_invoices():
    """Get all shoe invoices for a school with student info and nested items using pagination to avoid the 1000 limit"""
    try:
        school_id = request.args.get("school_id")
        if not school_id:
            return jsonify({"success": False, "message": "School ID is required"}), 400

        all_invoices = []
        limit = 1000
        offset = 0
        while True:
            res = supabase.table("shoe_invoices")\
                .select("*")\
                .eq("school_id", school_id)\
                .order("created_at", desc=True)\
                .range(offset, offset + limit - 1)\
                .execute()
            data = res.data or []
            all_invoices.extend(data)
            if len(data) < limit:
                break
            offset += limit

        invoices = all_invoices

        # Batch-load student names/standards and shoe invoice items
        student_ids = list({str(inv.get("student_id")).strip() for inv in invoices if inv.get("student_id")})
        invoice_ids = [str(inv.get("id")).strip() for inv in invoices if inv.get("id")]

        student_map = {}
        for id_batch in _chunked(student_ids, 200):
            st_rows = supabase.table("students").select("id, student_name, std").in_("id", id_batch).execute().data or []
            for st in st_rows:
                student_map[str(st.get("id"))] = st

        items_by_invoice = defaultdict(list)
        for id_batch in _chunked(invoice_ids, 200):
            it_rows = supabase.table("shoe_invoice_items").select("*").in_("invoice_id", id_batch).execute().data or []
            for it in it_rows:
                items_by_invoice[str(it.get("invoice_id"))].append(it)

        for inv in invoices:
            student = student_map.get(str(inv.get("student_id"))) or {}
            inv["student"] = student
            inv["student_name"] = student.get("student_name", "Unknown Student")
            inv["std"] = student.get("std", "-")
            inv["items"] = items_by_invoice.get(str(inv.get("id")), [])

        return jsonify({"success": True, "invoices": invoices}), 200
    except Exception as e:
        print(f"Get shoe invoices error: {str(e)}")
        return jsonify({"success": False, "message": f"Server error: {str(e)}", "invoices": []}), 500


@schools_bp.route("/stocks/shoes/invoices/<invoice_id>/pay", methods=["POST"])
def mark_shoe_invoice_paid(invoice_id):
    """Mark a draft shoe invoice as Paid and decrement stock for shipped items"""
    try:
        import re
        # 1. Fetch the invoice and its items
        inv_res = supabase.table("shoe_invoices").select("*").eq("id", invoice_id).execute()
        if not inv_res.data:
            return jsonify({"success": False, "message": "Invoice not found"}), 404
        
        invoice = inv_res.data[0]
        if str(invoice.get("status") or "").lower() == "paid":
            return jsonify({"success": True, "message": "Invoice is already paid"}), 200

        # 2. Atomically transition Draft -> Paid and decrement shoe_stocks
        from supabase_client import get_connection, release_connection
        import psycopg2.extras

        conn, pool = get_connection()
        try:
            conn.autocommit = False
            cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

            cursor.execute(
                "UPDATE shoe_invoices SET status = 'Paid' WHERE id = %s AND LOWER(status) != 'paid' RETURNING *;",
                (str(invoice_id),),
            )
            updated_inv = cursor.fetchone()
            if not updated_inv:
                conn.rollback()
                cursor.close()
                return jsonify({"success": True, "message": "Invoice is already paid"}), 200

            cursor.execute("SELECT * FROM shoe_invoice_items WHERE invoice_id = %s;", (str(invoice_id),))
            items = cursor.fetchall() or []
            school_id = invoice.get("school_id")

            for it in items:
                item_name = it.get("item_name") or ""
                clean_item_name = item_name.replace(" (Pending)", "").strip()

                size_val = it.get("size") or ""
                clean_size = size_val
                if "(Pending:" in size_val:
                    m = re.match(r"(.*?)\s*\(Pending:\s*(\d+)\)", size_val, re.IGNORECASE)
                    if m:
                        clean_size = m.group(1).strip()

                qty = int(it.get("quantity", 0))
                if qty > 0 and school_id and clean_item_name and clean_size:
                    cursor.execute(
                        """UPDATE shoe_stocks SET stock = stock - %s
                           WHERE school_id = %s AND item_name = %s AND size = %s AND stock >= %s RETURNING id;""",
                        (qty, school_id, clean_item_name, clean_size, qty),
                    )
                    if not cursor.fetchone():
                        conn.rollback()
                        cursor.close()
                        return jsonify({
                            "success": False,
                            "message": f"Insufficient shoe stock for {clean_item_name} (Size: {clean_size}). Requested: {qty}",
                        }), 400

                if "(Pending:" in size_val and clean_size != size_val:
                    cursor.execute(
                        "UPDATE shoe_invoice_items SET size = %s WHERE id = %s;",
                        (clean_size, it["id"]),
                    )

            conn.commit()
            cursor.close()
        except Exception as tx_err:
            conn.rollback()
            raise tx_err
        finally:
            release_connection(conn, pool)

        return jsonify({"success": True, "message": "Shoe invoice marked as Paid successfully"}), 200
    except Exception as e:
        print(f"Mark shoe invoice paid error: {str(e)}")
        return jsonify({"success": False, "message": f"Server error: {str(e)}"}), 500


@schools_bp.route("/stocks/shoes/invoices/<invoice_id>", methods=["GET"])
def get_shoe_invoice_details(invoice_id):
    """Get detailed shoe invoice and its items"""
    try:
        inv_res = supabase.table("shoe_invoices").select("*").eq("id", invoice_id).execute()
        if not inv_res.data:
            return jsonify({"success": False, "message": "Invoice not found"}), 404
        
        invoice = inv_res.data[0]
        
        # Get items
        items_res = supabase.table("shoe_invoice_items").select("*").eq("invoice_id", invoice_id).execute()
        items = items_res.data or []
        
        # Get student
        student_res = supabase.table("students").select("*").eq("id", invoice["student_id"]).execute()
        student = student_res.data[0] if student_res.data else {}
        
        return jsonify({
            "success": True,
            "invoice": invoice,
            "items": items,
            "student": student
        }), 200
    except Exception as e:
        print(f"Get shoe invoice details error: {str(e)}")
        return jsonify({"success": False, "message": f"Server error: {str(e)}"}), 500


@schools_bp.route("/stocks/school/<school_id>", methods=["DELETE", "OPTIONS"])
def delete_school_stock(school_id):
    """Delete all stocks for a specific school"""
    if request.method == "OPTIONS":
        return jsonify({"success": True}), 200
    try:
        if not school_id:
            return jsonify({"success": False, "message": "school_id is required"}), 400
            
        stock_table = _resolve_stock_table()
        if not stock_table:
            return jsonify({"success": False, "message": "No stock table found"}), 500
            
        supabase.table(stock_table).delete().eq("school_id", school_id).execute()
        return jsonify({"success": True, "message": "All stock records for the school deleted successfully"}), 200
    except Exception as e:
        print(f"Delete school stock error: {str(e)}")
        return jsonify({"success": False, "message": f"Server error: {str(e)}"}), 500
