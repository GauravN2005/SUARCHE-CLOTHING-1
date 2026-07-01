# Authentication Routes
from flask import Blueprint, request, jsonify
import hashlib

try:
    from ..supabase_client import get_supabase
except ImportError:
    from supabase_client import get_supabase

auth_bp = Blueprint("auth", __name__)
supabase = get_supabase()

# Mock users for demo/testing when Supabase is unavailable
MOCK_USERS = {
    "nimbalkargaurav100@gmail.com": {
        "id": "31c5a2cb-4031-4508-9c69-eca7d20a75c4",
        "username": "Gaurav Nimbalkar",
        "email": "nimbalkargaurav100@gmail.com",
        "password_hash": hashlib.sha256("Gaurav123@@".encode()).hexdigest(),
        "role": "admin",
        "is_active": True
    },
    "test@example.com": {
        "id": "00000000-0000-0000-0000-000000000002",
        "username": "test_worker",
        "email": "test@example.com",
        "password_hash": hashlib.sha256("Test123@@".encode()).hexdigest(),
        "role": "worker",
        "is_active": True
    }
}


def hash_password(password):
    """Hash password using SHA256 (simple version - use bcrypt in production)"""
    return hashlib.sha256(password.encode()).hexdigest()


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
        print(f"[DEBUG] /login payload: {data}")
        email = str(data.get("email") or "").strip()
        password = str(data.get("password") or "").strip()
        selected_role = str(data.get("role") or "").strip().lower()
        
        if not email or not password or not selected_role:
            return jsonify({"message": "Email, password, and role are required"}), 400

        if selected_role not in ["admin", "worker", "viewer"]:
            return jsonify({"message": "Invalid role selected"}), 400
        
        # Try to authenticate with mock users first (for demo/testing)
        if email in MOCK_USERS:
            user = MOCK_USERS[email]
            password_hash = hash_password(password)
            if user.get("password_hash") == password_hash and user.get("is_active"):
                role_val = str(user.get("role", "worker")).strip().lower()
                if role_val != selected_role:
                    return jsonify({"message": "You are not authorized to log in with this role"}), 401
                return jsonify({
                    "message": "Login successful",
                    "user": {
                        "id": user.get("id"),
                        "name": user.get("username"),
                        "username": user.get("username"),
                        "email": user.get("email"),
                        "role": user.get("role", "worker")
                    }
                }), 200
            else:
                return jsonify({"message": "Invalid email or password"}), 401
        
        # Try to query users table from Supabase
        try:
            response = supabase.table("users").select("*").eq("email", email).execute()
            
            if not response.data or len(response.data) == 0:
                return jsonify({"message": "Invalid email or password"}), 401
            
            user = response.data[0]
            
            # Verify password
            password_hash = hash_password(password)
            if user.get("password_hash") != password_hash:
                return jsonify({"message": "Invalid email or password"}), 401
            
            # Check if user is active
            if not user.get("is_active", True):
                return jsonify({"message": "User account is inactive"}), 403

            # Use role from DB as source of truth
            stored_role = str(user.get("role", "worker") or "worker").strip().lower()
            if stored_role != selected_role:
                return jsonify({"message": "You are not authorized to log in with this role"}), 401
            
            return jsonify({
                "message": "Login successful",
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
            # Fall back to rejecting - user not found in Supabase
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
        
        # Validate email format (basic)
        if "@" not in email:
            return jsonify({"message": "Invalid email format"}), 400
        
        # Check if email already exists
        response = supabase.table("users").select("id").eq("email", email).execute()
        
        if response.data and len(response.data) > 0:
            return jsonify({"message": "Email already registered"}), 409
        
        # Hash password
        password_hash = hash_password(password)
        
        user_payload = {
            "email": email,
            "username": name,
            "password_hash": password_hash,
            "role": role,
            "is_active": True
        }
        if role == "viewer" and school_id:
            user_payload["school_id"] = school_id

        # Insert new user
        insert_response = supabase.table("users").insert(user_payload).execute()
        
        if not insert_response.data:
            return jsonify({"message": "Failed to create user"}), 500
        
        return jsonify({
            "message": "Registration successfully completed",
            "user": {
                "id": insert_response.data[0].get("id"),
                "name": insert_response.data[0].get("username"),
                "email": insert_response.data[0].get("email"),
                "role": insert_response.data[0].get("role"),
                "school_id": insert_response.data[0].get("school_id")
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
        data = request.get_json() or {}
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

        if user.get("password_hash") != hash_password(current_password):
            return jsonify({"message": "Current password is incorrect"}), 401

        update_response = supabase.table("users").update({
            "password_hash": hash_password(new_password)
        }).eq("id", user.get("id")).execute()

        if not update_response.data:
            return jsonify({"message": "Failed to update password"}), 500

        return jsonify({"message": "Password updated successfully"}), 200

    except Exception as e:
        print(f"Change password error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500
