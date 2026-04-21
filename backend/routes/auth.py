# Authentication Routes
from flask import Blueprint, request, jsonify
from supabase_client import get_supabase
import hashlib

auth_bp = Blueprint("auth", __name__)
supabase = get_supabase()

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
        data = request.get_json()
        email = str(data.get("email") or "").strip()
        password = str(data.get("password") or "").strip()
        selected_role = str(data.get("role") or "").strip().lower()
        
        if not email or not password or not selected_role:
            return jsonify({"message": "Email, password, and role are required"}), 400

        if selected_role not in ["admin", "worker"]:
            return jsonify({"message": "Invalid role selected"}), 400
        
        # Query users table for matching email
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

        # Use role from DB as source of truth even if dropdown selection differs.
        stored_role = str(user.get("role", "worker") or "worker").strip().lower()
        
        return jsonify({
            "message": "Login successful",
            "user": {
                "id": user.get("id"),
                "name": user.get("username"),
                "username": user.get("username"),
                "email": user.get("email"),
                "role": stored_role
            }
        }), 200
        
    except Exception as e:
        print(f"Login error: {str(e)}")
        return jsonify({"message": f"Server error: {str(e)}"}), 500

@auth_bp.route("/register", methods=["POST"])
def register():
    """
    User registration endpoint
    Expected payload: { name, email, password, role }
    """
    try:
        data = request.get_json()
        name = str(data.get("name") or "").strip()
        email = str(data.get("email") or "").strip()
        password = str(data.get("password") or "").strip()
        role = str(data.get("role") or "").strip().lower()
        
        if not all([name, email, password, role]):
            return jsonify({"message": "Name, email, password, and role are required"}), 400

        if role not in ["admin", "worker"]:
            return jsonify({"message": "Role must be admin or worker"}), 400
        
        # Validate email format (basic)
        if "@" not in email:
            return jsonify({"message": "Invalid email format"}), 400
        
        # Check if email already exists
        response = supabase.table("users").select("id").eq("email", email).execute()
        
        if response.data and len(response.data) > 0:
            return jsonify({"message": "Email already registered"}), 409
        
        # Hash password
        password_hash = hash_password(password)
        
        # Insert new user
        insert_response = supabase.table("users").insert({
            "email": email,
            "username": name,
            "password_hash": password_hash,
            "role": role,
            "is_active": True
        }).execute()
        
        if not insert_response.data:
            return jsonify({"message": "Failed to create user"}), 500
        
        return jsonify({
            "message": "Registration successfully completed",
            "user": {
                "id": insert_response.data[0].get("id"),
                "name": insert_response.data[0].get("username"),
                "email": insert_response.data[0].get("email"),
                "role": insert_response.data[0].get("role")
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
