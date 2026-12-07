# Authentication Routes
from flask import Blueprint, request, jsonify

try:
    from ..supabase_client import get_supabase
    from ..auth_middleware import hash_password, verify_password, generate_jwt_token
except ImportError:
    from supabase_client import get_supabase
    from auth_middleware import hash_password, verify_password, generate_jwt_token

auth_bp = Blueprint("auth", __name__)
supabase = get_supabase()


def _find_user_by_identifier(user_id=None, email=None):
    if user_id:
        response = supabase.table("users").select("*").eq("id", user_id).limit(1).execute()
        if response.data:
            return response.data[0]

    if email:
        response = supabase.table("users").select("*").eq("email", email).limit(1).execute()
        if response.data:
            return response.data[0]

    return None


@auth_bp.route("/login", methods=["POST"])
def login():
    """
    User login endpoint
    Expected payload: { email, password, role }
    """
    try:
        data = request.get_json(silent=True) or {}
        email = str(data.get("email") or "").strip()
        password = str(data.get("password") or "").strip()
        selected_role = str(data.get("role") or "").strip().lower()

        if not email or not password or not selected_role:
            return jsonify({"message": "Email, password, and role are required"}), 400

        if selected_role not in ["admin", "worker", "viewer"]:
            return jsonify({"message": "Invalid role selected"}), 400

        # Query user from database
        try:
            response = supabase.table("users").select("*").eq("email", email).execute()

            if not response.data or len(response.data) == 0:
                return jsonify({"message": "Invalid email or password"}), 401

            user = response.data[0]
            stored_hash = user.get("password_hash") or ""

            # Verify password using bcrypt with fallback for legacy SHA256
            is_valid, needs_rehash = verify_password(password, stored_hash)
            if not is_valid:
                return jsonify({"message": "Invalid email or password"}), 401

            # Check if user is active
            if not user.get("is_active", True):
                return jsonify({"message": "User account is inactive"}), 403

            # Use role from DB as source of truth
            stored_role = str(user.get("role", "worker") or "worker").strip().lower()
            if stored_role != selected_role:
                return jsonify({"message": "You are not authorized to log in with this role"}), 401

            # Upgrade legacy SHA256 hash to bcrypt if needed
            if needs_rehash:
                try:
                    new_hash = hash_password(password)
                    supabase.table("users").update({"password_hash": new_hash}).eq("id", user.get("id")).execute()
                except Exception as upgrade_err:
                    print(f"[AUTH] Failed to upgrade password hash for user {user.get('id')}: {upgrade_err}")

            # Issue JWT Token
            token = generate_jwt_token(
                user_id=user.get("id"),
                role=stored_role,
                school_id=user.get("school_id"),
                email=user.get("email")
            )

            return jsonify({
                "message": "Login successful",
                "token": token,
                "user": {
                    "id": user.get("id"),
                    "name": user.get("username"),
                    "username": user.get("username"),
                    "email": user.get("email"),
                    "role": stored_role,
                    "school_id": user.get("school_id")
                }
            }), 200

        except Exception as db_error:
            print(f"Database error during login: {str(db_error)}")
            return jsonify({"message": "Invalid email or password"}), 401

    except Exception as e:
        print(f"Login error: {str(e)}")
        return jsonify({"message": "Server error during login"}), 500


@auth_bp.route("/register", methods=["POST"])
def register():
    """
    User registration endpoint
    Expected payload: { name, email, password, role }
    """
    try:
        data = request.get_json(silent=True) or {}
        name = str(data.get("name") or "").strip()
        email = str(data.get("email") or "").strip()
        password = str(data.get("password") or "").strip()
        role = str(data.get("role") or "").strip().lower()

        if not all([name, email, password, role]):
            return jsonify({"message": "Name, email, password, and role are required"}), 400

        if role not in ["admin", "worker", "viewer"]:
            return jsonify({"message": "Role must be admin, worker, or viewer"}), 400

        school_id = data.get("school_id")
        if role == "viewer" and not school_id:
            return jsonify({"message": "School selection is required for Viewer role"}), 400

        if "@" not in email:
            return jsonify({"message": "Invalid email format"}), 400

        # Check if email already exists
        response = supabase.table("users").select("id").eq("email", email).execute()

        if response.data and len(response.data) > 0:
            return jsonify({"message": "Email already registered"}), 409

        # Hash password securely using bcrypt
        password_hash_val = hash_password(password)

        user_payload = {
            "email": email,
            "username": name,
            "password_hash": password_hash_val,
            "role": role,
            "is_active": True
        }
        if role == "viewer" and school_id:
            user_payload["school_id"] = school_id

        # Insert new user
        insert_response = supabase.table("users").insert(user_payload).execute()

        if not insert_response.data:
            return jsonify({"message": "Failed to create user"}), 500

        created_user = insert_response.data[0]
        token = generate_jwt_token(
            user_id=created_user.get("id"),
            role=created_user.get("role"),
            school_id=created_user.get("school_id"),
            email=created_user.get("email")
        )

        return jsonify({
            "message": "Registration successfully completed",
            "token": token,
            "user": {
                "id": created_user.get("id"),
                "name": created_user.get("username"),
                "email": created_user.get("email"),
                "role": created_user.get("role"),
                "school_id": created_user.get("school_id")
            }
        }), 201

    except Exception as e:
        print(f"Register error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500


@auth_bp.route("/change-password", methods=["POST"])
def change_password():
    """
    Change password for a registered user.
    Expected payload: { user_id, email, current_password, new_password }
    """
    try:
        data = request.get_json(silent=True) or {}
        user_id = str(data.get("user_id") or "").strip()
        email = str(data.get("email") or "").strip()
        current_password = str(data.get("current_password") or "").strip()
        new_password = str(data.get("new_password") or "").strip()

        if not (user_id or email):
            return jsonify({"message": "User identification is required"}), 400

        if not current_password or not new_password:
            return jsonify({"message": "Current password and new password are required"}), 400

        if len(new_password) < 6:
            return jsonify({"message": "New password must be at least 6 characters long"}), 400

        user = _find_user_by_identifier(user_id=user_id, email=email)
        if not user:
            return jsonify({"message": "User not found"}), 404

        is_valid, _ = verify_password(current_password, user.get("password_hash") or "")
        if not is_valid:
            return jsonify({"message": "Current password is incorrect"}), 401

        new_hash = hash_password(new_password)
        update_response = supabase.table("users").update({
            "password_hash": new_hash
        }).eq("id", user.get("id")).execute()

        if not update_response.data:
            return jsonify({"message": "Failed to update password"}), 500

        return jsonify({"message": "Password updated successfully"}), 200

    except Exception as e:
        print(f"Change password error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500
