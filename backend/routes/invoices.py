# Invoice Routes
from flask import Blueprint, request, jsonify
from supabase_client import get_supabase
from datetime import datetime
import traceback
import os

invoices_bp = Blueprint("invoices", __name__)
supabase = get_supabase()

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
    "shirt": ["shirt", "boy shirt", "girl shirt"],
    "skirt": ["skirt"],
    "pant": ["pant"],
    "pina": ["pina", "pinafore"],
    "tie": ["tie"],
    "belt": ["belt"],
    "socks_house": ["socks", "house socks", "socks house"],
    "socks_school": ["socks", "school socks", "socks school"],
    "t_shirt": ["t shirt", "t-shirt", "t_shirt"],
    "track_pant": ["track pant", "track_pant"],
    "blazer": ["blazer"],
    "hair_band": ["hair band", "hair_band"],
    "house_shoes": ["house shoes", "house_shoes"],
    "school_shoes": ["school shoes", "school_shoes", "shoes"],
    "pt_suit": ["pt suit", "pt_suit", "sports uniform"],
    "sports_uniform": ["sports uniform", "pt suit", "pt_suit"],
    "school_bag": ["school bag", "school_bag", "bag"],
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


def _normalize_token(value):
    return str(value or "").strip().lower()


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


def _chunked(values, size=200):
    for i in range(0, len(values), size):
        yield values[i:i + size]


def _load_stock_rows_for_school(stock_table, school_id):
    try:
        return supabase.table(stock_table).select("*").eq("school_id", school_id).execute().data or []
    except Exception:
        return supabase.table(stock_table).select("*").execute().data or []


def _pick_price_for_item(stock_rows, item_col, student_std, student_gender, student_size):
    aliases = [_normalize_token(v) for v in ITEM_TO_STOCK_NAMES.get(item_col, [item_col])]
    std_token = _normalize_token(student_std)
    gender_token = _normalize_gender(student_gender)
    size_token = _normalize_token(student_size)

    def matches_alias(row_item):
        row_item_token = _normalize_token(row_item)
        return row_item_token in aliases

    candidates = []
    for row in stock_rows:
        row_item = row.get("item") or row.get("Item") or ""
        if not matches_alias(row_item):
            continue

        row_std = _normalize_token(row.get("standard") or row.get("Standard") or "")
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
        if size_token and row_size == size_token:
            score += 6

        candidates.append((score, row_price))

    if not candidates:
        return 0.0

    candidates.sort(key=lambda x: x[0], reverse=True)
    return float(candidates[0][1])


def _item_col_to_label(item_col):
    return item_col.replace("_", " ").title()


def _find_best_stock_row_id(stock_rows, item_name, student_std, student_gender, item_size):
    aliases = [_normalize_token(v) for v in ITEM_TO_STOCK_NAMES.get(_normalize_token(item_name), [item_name])]
    std_token = _normalize_token(student_std)
    gender_token = _normalize_gender(student_gender)
    size_token = _normalize_token(item_size)

    best_match_id = None
    max_score = -1

    for row in stock_rows:
        row_item = _normalize_token(row.get("item") or row.get("Item") or "")
        if row_item not in aliases:
            continue

        row_std = _normalize_token(row.get("standard") or row.get("Standard") or "")
        row_gender = _normalize_gender(row.get("gender") or row.get("Gender") or "")
        row_size = _normalize_token(row.get("size") or row.get("Size") or "")

        score = 0
        if std_token and row_std == std_token:
            score += 8
        if gender_token and row_gender == gender_token:
            score += 4
        if size_token and row_size == size_token:
            score += 6

        if score > max_score:
            max_score = score
            best_match_id = row.get("id")

    return best_match_id


def _build_lines_from_student_uniform(student_row):
    school_id = student_row.get("school_id")
    student_std = student_row.get("std")
    student_gender = student_row.get("gender")

    stock_table = _resolve_stock_table()
    stock_rows = _load_stock_rows_for_school(stock_table, school_id) if stock_table else []

    lines = []
    for item_col in ITEM_COLUMNS:
        qty, size = _parse_item_value(student_row.get(item_col))
        if qty <= 0:
            continue

        unit_price = _pick_price_for_item(
            stock_rows=stock_rows,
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
    """Get all invoices for a specific school"""
    try:
        try:
            response = supabase.table("invoices").select("*").eq("school_id", school_id).order("created_at", desc=True).execute()
            invoices = response.data if response.data else []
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
                    items_response = supabase.table("invoice_items").select("*").in_("invoice_id", invoice_chunk).execute()
                    item_rows.extend(items_response.data or [])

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
            enriched.append(item)

        return jsonify({
            "data": enriched
        }), 200
    except Exception as e:
        print(f"Get invoices error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500
        
def _generate_sequential_invoice_no():
    """Generates the next sequential invoice number like INV-00001"""
    try:
        # Search for invoices that start with the sequential pattern 'INV-0%'
        # This allows existing timestamped invoices (INV-202...) to be ignored
        response = supabase.table("invoices").select("invoice_number").ilike("invoice_number", "INV-0%").order("invoice_number", desc=True).limit(1).execute()
        
        last_no = None
        if response.data and len(response.data) > 0:
            last_no = response.data[0].get("invoice_number")
        
        next_num = 1
        if last_no and last_no.startswith("INV-"):
            try:
                # Extract numeric part (e.g., '00001' from 'INV-00001')
                numeric_part = last_no.replace("INV-", "").strip()
                next_num = int(numeric_part) + 1
            except Exception:
                next_num = 1
        
        # Format with leading zeros (e.g., INV-00001)
        return f"INV-{next_num:05d}"
    except Exception as e:
        print(f"Error generating sequence: {str(e)}")
        # Fallback to timestamp if something breaks to prevent duplicate errors
        return f"INV-{datetime.now().strftime('%Y%m%d%H%M%S')}"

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

        invoice_number = _generate_sequential_invoice_no()
        utr_no = str(data.get("utr_no") or "").strip() or None
        created_by_user_id = str(data.get("created_by_user_id") or data.get("user_id") or "").strip() or None

        normalized_items = []
        total = 0.0
        for raw in items:
            item_name = str(raw.get("item_name") or raw.get("dress") or "").strip()
            quantity = int(raw.get("quantity") or 0)
            size_val = raw.get("size")
            size = str(size_val).strip() if size_val is not None else None
            unit_price = float(raw.get("unit_price") or 0)
            is_pending = bool(raw.get("is_pending", False))

            if not item_name or quantity <= 0:
                continue

            normalized_items.append({
                "item_name": item_name,
                "quantity": quantity,
                "size": size,
                "unit_price": unit_price,
                "is_pending": is_pending,
            })
            total += (quantity * unit_price)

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

        if not insert_response.data:
            return jsonify({"message": "Failed to create invoice"}), 500

        invoice = insert_response.data[0]

        if normalized_items:
            # Prepare stock matching before insert so baseline reflects pre-sale stock.
            stock_table = _resolve_stock_table()
            stock_rows = []
            decrement_by_stock_id = {}
            baseline_stock_by_id = {}

            if stock_table:
                try:
                    student_resp = supabase.table(students_table).select("*").eq("id", student_id).limit(1).execute()
                    student = student_resp.data[0] if student_resp.data else {}

                    stock_rows = supabase.table(stock_table).select("*").eq("school_id", school_id).execute().data or []
                    baseline_stock_by_id = {
                        row.get("id"): int(row.get("stock") or 0)
                        for row in stock_rows
                        if row.get("id") is not None
                    }

                    for line in normalized_items:
                        best_match_id = _find_best_stock_row_id(
                            stock_rows=stock_rows,
                            item_name=line["item_name"],
                            student_std=student.get("std"),
                            student_gender=student.get("gender"),
                            item_size=line.get("size"),
                        )
                        if best_match_id:
                            decrement_by_stock_id[best_match_id] = decrement_by_stock_id.get(best_match_id, 0) + int(line["quantity"])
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
                }
                # Add is_pending field if the column exists in the database
                if is_pending:
                    item_payload["is_pending"] = True
                invoice_items_payload.append(item_payload)
            
            supabase.table("invoice_items").insert(invoice_items_payload).execute()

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
                            supabase.table(stock_table).update({"stock": target_stock}).eq("id", stock_id).execute()
                except Exception as e:
                    print(f"Stock decrement reconcile error: {str(e)}")
                    traceback.print_exc()

        response_items = [{
            "dress": line["item_name"],
            "quantity": line["quantity"],
            "size": line["size"] or "-",
            "unit_price": line["unit_price"],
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
        
        if not update_payload:
            return jsonify({"message": "No fields to update"}), 400
        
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
                        supabase.table(stock_table).update({"stock": target_stock}).eq("id", stock_id).execute()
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
                        supabase.table(stock_table).update({"stock": target_stock}).eq("id", matched_stock_id).execute()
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
        
        # Update the item to mark it as ready (is_pending = false)
        try:
            supabase.table("invoice_items").update({"is_pending": False}).eq("id", matched_item.get("id")).execute()
        except Exception:
            # Column might not exist, continue anyway
            pass
        
        # Check if all items in the invoice are now ready
        all_items_resp = supabase.table("invoice_items").select("*").eq("invoice_id", invoice_id).execute()
        all_items = all_items_resp.data or []
        
        has_pending = any(bool(item.get("is_pending", False)) for item in all_items)
        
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

