# Student Routes
import csv
import io
import re
from flask import Blueprint, request, jsonify

try:
    from ..supabase_client import get_supabase
except ImportError:
    from supabase_client import get_supabase

students_bp = Blueprint("students", __name__)
supabase = get_supabase()


def check_viewer_access(school_id=None):
    role = request.headers.get("X-User-Role", "").strip().lower()
    restricted_school_id = request.headers.get("X-User-School-Id", "").strip()
    if role == "viewer":
        if school_id and str(school_id) != str(restricted_school_id):
            return False, (jsonify({"message": "Forbidden: School restriction mismatch"}), 403)
    return True, None


@students_bp.before_request
def restrict_students_bp():
    role = request.headers.get("X-User-Role", "").strip().lower()
    if role == "viewer":
        method = request.method
        if method != "GET":
            return jsonify({"message": "Forbidden for Viewer role"}), 403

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

CSV_ITEM_ALIASES = {
    "shirt": ["shirt", "boy shirt", "girl shirt"],
    "skirt": ["skirt"],
    "pant": ["pant"],
    "pina": ["pina"],
    "tie": ["tie"],
    "belt": ["belt"],
    "socks_house": ["socks_house", "socks"],
    "socks_school": ["socks_school"],
    "t_shirt": ["t_shirt", "tshirt", "t-shirt"],
    "track_pant": ["track_pant", "track pant"],
    "blazer": ["blazer"],
    "hair_band": ["hair_band", "hair band"],
    "house_shoes": ["house_shoes", "house shoes"],
    "school_shoes": ["school_shoes", "school shoes", "shoes"],
    "pt_suit": ["pt_suit", "pt suit"],
    "sports_uniform": ["sports_uniform", "sports uniform"],
    "school_bag": ["school_bag", "school bag", "bag"],
}


def _first_present_value(row, keys):
    if not isinstance(row, dict):
        return ""
    norm_row = {
        re.sub(r"[^a-z0-9]+", "", str(k or "").strip().lower()): v
        for k, v in row.items()
    }
    for key in keys:
        if key in row and str(row.get(key) or "").strip() != "":
            return str(row.get(key)).strip()
        norm_key = re.sub(r"[^a-z0-9]+", "", str(key or "").strip().lower())
        if norm_key in norm_row and str(norm_row.get(norm_key) or "").strip() != "":
            return str(norm_row.get(norm_key)).strip()
    return ""


_CACHED_STUDENTS_TABLE = None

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


def _table_exists(table_name):
    try:
        supabase.table(table_name).select("*").limit(1).execute()
        return True
    except Exception:
        return False


def _chunked(values, size=200):
    for i in range(0, len(values), size):
        yield values[i:i + size]


def _read_csv_file(file_obj):
    raw = file_obj.read()
    if isinstance(raw, str):
        text = raw
    else:
        try:
            text = raw.decode("utf-8-sig")
        except Exception:
            text = raw.decode("latin-1")
    return [row for row in csv.DictReader(io.StringIO(text)) if row]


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
        bio = io.BytesIO(raw)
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


@students_bp.route("/students/school/<school_id>", methods=["GET"])
def get_students_by_school(school_id):
    """Get students for a specific school, supporting optional ?page=&limit=&search= pagination."""
    try:
        is_allowed, err_resp = check_viewer_access(school_id=school_id)
        if not is_allowed:
            return err_resp

        students_table = _resolve_students_table()
        if not students_table:
            return jsonify({"message": "Students table not found in database"}), 500

        search = str(request.args.get("search") or "").strip()
        page_arg = request.args.get("page")
        limit_arg = request.args.get("limit")

        # If caller requests paginated/filtered results, return a single bounded page + total count
        if page_arg is not None or limit_arg is not None:
            import math
            from supabase_client import get_connection, release_connection
            import psycopg2.extras

            page = max(1, int(page_arg or 1))
            page_limit = min(1000, max(1, int(limit_arg or 12)))
            offset_val = (page - 1) * page_limit

            conn, pool = get_connection()
            try:
                cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
                where_parts = ["school_id = %s"]
                params = [str(school_id)]
                if search:
                    like_pat = f"%{search.lower()}%"
                    where_parts.append("(LOWER(COALESCE(student_name, '')) LIKE %s OR LOWER(COALESCE(std, '')) LIKE %s OR LOWER(COALESCE(parent_name, '')) LIKE %s)")
                    params.extend([like_pat, like_pat, like_pat])
                where_sql = " WHERE " + " AND ".join(where_parts)

                cursor.execute(f"SELECT COUNT(*) AS cnt FROM {students_table}{where_sql};", tuple(params))
                total_count = int((cursor.fetchone() or {}).get("cnt") or 0)

                cursor.execute(
                    f"SELECT * FROM {students_table}{where_sql} ORDER BY sr_no ASC LIMIT %s OFFSET %s;",
                    tuple(params + [page_limit, offset_val]),
                )
                rows = [dict(r) for r in (cursor.fetchall() or [])]
                cursor.close()
            finally:
                release_connection(conn, pool)

            total_pages = max(1, math.ceil(total_count / page_limit))
            return jsonify({
                "data": rows,
                "page": page,
                "limit": page_limit,
                "total": total_count,
                "total_pages": total_pages,
                "has_more": page < total_pages,
            }), 200

        if search:
            rows = (
                supabase.table(students_table)
                .select("*")
                .eq("school_id", school_id)
                .ilike("student_name", f"%{search}%")
                .order("sr_no", desc=False)
                .execute()
                .data or []
            )
            return jsonify(rows), 200

        all_students = []
        limit = 1000
        offset = 0
        while True:
            response = supabase.table(students_table)\
                .select("*")\
                .eq("school_id", school_id)\
                .order("sr_no", desc=False)\
                .range(offset, offset + limit - 1)\
                .execute()
            data = response.data or []
            all_students.extend(data)
            if len(data) < limit:
                break
            offset += limit

        return jsonify(all_students), 200
    except Exception as e:
        print(f"Get students error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500

@students_bp.route("/students", methods=["POST"])
def create_student():
    """
    Create a new student
    Expected payload: { school_id, student_name, std, gender, parent_name, mobile_no, ... }
    """
    try:
        data = request.get_json(silent=True) or {}
        students_table = _resolve_students_table()
        if not students_table:
            return jsonify({"message": "Students table not found in database"}), 500
        
        school_id = data.get("school_id")
        student_name = str(data.get("student_name") or "").strip()
        std = str(data.get("std") or "").strip()
        gender = str(data.get("gender") or "").strip()
        house = str(data.get("house") or "").strip()
        address = str(data.get("address") or "").strip()
        parent_name = str(data.get("parent_name") or "").strip()
        mobile_no = str(data.get("mobile_no") or "").strip()
        
        if not all([school_id, student_name]):
            return jsonify({"message": "School ID and student name are required"}), 400
        
        insert_payload = {
            "school_id": school_id,
            "student_name": student_name,
            "std": std,
            "gender": gender,
            "house": house,
            "address": address,
            "parent_name": parent_name,
            "mobile_no": mobile_no,
        }

        for col in ITEM_COLUMNS:
            if col in data:
                value = data.get(col)
                insert_payload[col] = None if value is None else str(value).strip()

        insert_response = supabase.table(students_table).insert(insert_payload).execute()
        
        if not insert_response.data:
            return jsonify({"message": "Failed to create student"}), 500
        
        return jsonify({
            "message": "Student added successfully",
            "data": insert_response.data[0]
        }), 201
        
    except Exception as e:
        print(f"Create student error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500

@students_bp.route("/students/<student_id>", methods=["GET"])
def get_student(student_id):
    """Get a specific student by ID"""
    try:
        students_table = _resolve_students_table()
        if not students_table:
            return jsonify({"message": "Students table not found in database"}), 500

        # Check Viewer school restriction
        role = request.headers.get("X-User-Role", "").strip().lower()
        restricted_school_id = request.headers.get("X-User-School-Id", "").strip()
        if role == "viewer":
            student_response = supabase.table(students_table).select("school_id").eq("id", student_id).limit(1).execute()
            if not student_response.data or str(student_response.data[0].get("school_id")) != str(restricted_school_id):
                return jsonify({"message": "Forbidden: Student restriction mismatch"}), 403

        response = supabase.table(students_table).select("*").eq("id", student_id).execute()
        
        if not response.data or len(response.data) == 0:
            return jsonify({"message": "Student not found"}), 404
        
        return jsonify(response.data[0]), 200
        
    except Exception as e:
        print(f"Get student error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500

@students_bp.route("/students/<student_id>", methods=["PUT"])
def update_student(student_id):
    """Update a student's information"""
    try:
        data = request.get_json(silent=True) or {}
        students_table = _resolve_students_table()
        if not students_table:
            return jsonify({"message": "Students table not found in database"}), 500
        
        # Build update payload with only provided fields
        update_payload = {}
        for key in ["student_name", "std", "gender", "house", "address", "parent_name", "mobile_no"]:
            if key in data:
                update_payload[key] = str(data.get(key) or "").strip()

        for col in ITEM_COLUMNS:
            if col in data:
                value = data.get(col)
                update_payload[col] = None if value is None else str(value).strip()
        
        if not update_payload:
            return jsonify({"message": "No fields to update"}), 400
        
        update_response = supabase.table(students_table).update(update_payload).eq("id", student_id).execute()
        
        if not update_response.data:
            return jsonify({"message": "Student not found or update failed"}), 404
        
        return jsonify({
            "message": "Student updated successfully",
            "data": update_response.data[0]
        }), 200
        
    except Exception as e:
        print(f"Update student error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500

@students_bp.route("/students/bulk", methods=["POST"])
def bulk_import_students():
    """Bulk import students from CSV file"""
    try:
        students_table = _resolve_students_table()
        if not students_table:
            return jsonify({
                "message": "Students table not found. Create table 'students' (or 'student') in Supabase first."
            }), 500

        school_id = str(request.form.get("school_id", "")).strip()
        file_obj = request.files.get("file")

        if not school_id:
            return jsonify({"message": "school_id is required"}), 400
        if not file_obj:
            return jsonify({"message": "Students file is required"}), 400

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
            return jsonify({"message": "Bulk import supports CSV or XLSX/XLS only"}), 400
        payload = []
        for row in rows:
            student_name = str(row.get("student_name") or row.get("name") or row.get("Student Name") or "").strip()
            if not student_name:
                continue

            sr_no_raw = row.get("sr_no") or row.get("Sr No") or row.get("S.No") or None
            try:
                sr_no = int(float(str(sr_no_raw))) if str(sr_no_raw).strip() else None
            except Exception:
                sr_no = None

            student_row = {
                "school_id": school_id,
                "sr_no": sr_no,
                "std": str(row.get("std") or row.get("class") or row.get("Standard") or "").strip(),
                "student_name": student_name,
                "mobile_no": str(row.get("mobile_no") or row.get("phone") or row.get("Mobile") or "").strip(),
                "parent_name": str(row.get("parent_name") or row.get("Parent Name") or "").strip(),
                "gender": str(row.get("gender") or row.get("Gender") or "").strip(),
                "house": str(row.get("house") or row.get("House") or "").strip(),
            }

            for col in ITEM_COLUMNS:
                value = _first_present_value(row, CSV_ITEM_ALIASES.get(col, [col]))
                if value != "":
                    student_row[col] = value

            payload.append(student_row)

        if not payload:
            return jsonify({"message": "No valid student rows found in file"}), 400

        # Smart upsert: match existing students in this school by sr_no or (student_name, std)
        # so re-uploading the same Excel updates changed rows without creating duplicates.
        existing_rows = []
        offset = 0
        while True:
            ex_resp = (
                supabase.table(students_table)
                .select("id, sr_no, student_name, std")
                .eq("school_id", school_id)
                .range(offset, offset + 999)
                .execute()
            )
            batch_ex = ex_resp.data or []
            existing_rows.extend(batch_ex)
            if len(batch_ex) < 1000:
                break
            offset += 1000

        by_sr_no = {}
        by_name_std = {}
        for ex in existing_rows:
            if ex.get("sr_no") is not None:
                by_sr_no[int(ex["sr_no"])] = ex["id"]
            key = (str(ex.get("student_name") or "").strip().lower(), str(ex.get("std") or "").strip().lower())
            if key[0]:
                by_name_std[key] = ex["id"]

        to_insert = []
        updated_count = 0
        for row in payload:
            match_id = None
            if row.get("sr_no") is not None and int(row["sr_no"]) in by_sr_no:
                match_id = by_sr_no[int(row["sr_no"])]
            else:
                k = (row["student_name"].strip().lower(), row["std"].strip().lower())
                match_id = by_name_std.get(k)

            if match_id:
                update_fields = {k: v for k, v in row.items() if k != "school_id"}
                supabase.table(students_table).update(update_fields).eq("id", match_id).execute()
                updated_count += 1
            else:
                to_insert.append(row)

        inserted_count = 0
        chunk_size = 500
        for i in range(0, len(to_insert), chunk_size):
            batch = to_insert[i:i + chunk_size]
            response = supabase.table(students_table).insert(batch).execute()
            inserted_count += len(response.data or [])

        return jsonify({
            "message": f"Bulk import successfully completed. Added {inserted_count}, updated {updated_count} students.",
            "count": inserted_count + updated_count,
            "inserted": inserted_count,
            "updated": updated_count,
        }), 201
    except Exception as e:
        print(f"Bulk import error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500

@students_bp.route("/students/bulk-delete", methods=["POST"])
def bulk_delete_students():
    """Delete multiple students"""
    try:
        data = request.get_json(silent=True) or {}
        students_table = _resolve_students_table()
        if not students_table:
            return jsonify({"message": "Students table not found in database"}), 500

        ids = data.get("ids", [])
        
        if not ids or not isinstance(ids, list):
            return jsonify({"message": "Invalid request format"}), 400

        # Normalize ids and drop empty values.
        ids = [str(student_id).strip() for student_id in ids if str(student_id).strip()]
        if not ids:
            return jsonify({"message": "No valid student ids provided"}), 400

        deleted_invoice_items = 0
        deleted_invoices = 0

        # Cascade delete related invoice data first to satisfy FK constraints.
        if _table_exists("invoices"):
            invoice_rows = []
            for id_batch in _chunked(ids):
                response = supabase.table("invoices").select("id").in_("student_id", id_batch).execute()
                invoice_rows.extend(response.data or [])

            invoice_ids = [str(row.get("id")).strip() for row in invoice_rows if row.get("id")]

            if invoice_ids and _table_exists("invoice_items"):
                for invoice_batch in _chunked(invoice_ids):
                    del_items_resp = supabase.table("invoice_items").delete().in_("invoice_id", invoice_batch).execute()
                    deleted_invoice_items += len(del_items_resp.data or [])

            for id_batch in _chunked(ids):
                del_inv_resp = supabase.table("invoices").delete().in_("student_id", id_batch).execute()
                deleted_invoices += len(del_inv_resp.data or [])
        
        deleted_students = 0
        for id_batch in _chunked(ids):
            del_students_resp = supabase.table(students_table).delete().in_("id", id_batch).execute()
            deleted_students += len(del_students_resp.data or [])
        
        return jsonify({
            "message": f"Successfully deleted {deleted_students} students",
            "deleted_students": deleted_students,
            "deleted_invoices": deleted_invoices,
            "deleted_invoice_items": deleted_invoice_items,
        }), 200
        
    except Exception as e:
        print(f"Bulk delete error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500
