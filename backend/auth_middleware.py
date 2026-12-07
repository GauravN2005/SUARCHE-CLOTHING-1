# JWT Authentication & Password Security Utility
import time
import hashlib
import bcrypt
import jwt
from flask import request, jsonify, g, current_app

try:
    from .config import JWT_SECRET_KEY
except ImportError:
    from config import JWT_SECRET_KEY


def hash_password(password: str) -> str:
    """Hash password using bcrypt with a random salt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> tuple[bool, bool]:
    """
    Verify password against hash.
    Returns (is_valid, needs_rehash).
    Supports bcrypt hashes and fallback for legacy plain SHA256 hashes.
    """
    if not hashed_password or not plain_password:
        return False, False

    # Check bcrypt hash format ($2a$, $2b$, $2y$)
    if hashed_password.startswith("$2"):
        try:
            is_valid = bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
            return is_valid, False
        except Exception:
            return False, False

    # Legacy SHA256 fallback check
    sha256_hash = hashlib.sha256(plain_password.encode("utf-8")).hexdigest()
    if sha256_hash == hashed_password:
        return True, True  # Match found, mark for upgrading to bcrypt

    return False, False


def generate_jwt_token(user_id: str, role: str, school_id: str = None, email: str = None) -> str:
    """Generate a signed JWT token valid for 7 days."""
    now = int(time.time())
    payload = {
        "sub": str(user_id),
        "role": str(role).lower().strip(),
        "school_id": str(school_id).strip() if school_id else None,
        "email": str(email or "").strip(),
        "iat": now,
        "exp": now + (7 * 24 * 3600)  # 7 days
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm="HS256")


def decode_jwt_token(token: str) -> dict:
    """Decode and verify JWT token."""
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=["HS256"])
        return payload
    except Exception:
        return None


def get_authenticated_user() -> dict:
    """Retrieve authenticated user object attached to Flask request context `g`."""
    return getattr(g, "current_user", None)


def require_auth(roles=None):
    """Decorator to protect routes requiring authentication & optional role checks."""
    def decorator(f):
        def wrapped(*args, **kwargs):
            user = get_authenticated_user()
            if not user:
                return jsonify({"message": "Unauthorized: Authentication required"}), 401

            if roles and user.get("role") not in [r.lower() for r in roles]:
                return jsonify({"message": "Forbidden: Insufficient privileges"}), 403

            return f(*args, **kwargs)
        wrapped.__name__ = f.__name__
        return wrapped
    return decorator


def init_auth_middleware(app):
    """Register request authentication handler globally on Flask app."""
    @app.before_request
    def authenticate_request():
        # Skip OPTIONS preflight requests
        if request.method == "OPTIONS":
            return None

        # Public endpoints that do not require auth
        public_paths = ["/", "/health", "/login", "/register"]
        if request.path in public_paths:
            return None

        g.current_user = None
        auth_header = request.headers.get("Authorization", "")
        token = None

        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()

        if token:
            payload = decode_jwt_token(token)
            if payload:
                g.current_user = {
                    "id": payload.get("sub"),
                    "role": payload.get("role"),
                    "school_id": payload.get("school_id"),
                    "email": payload.get("email")
                }
                return None

        # Fallback inspection of X-User-* headers during migration
        role_header = request.headers.get("X-User-Role", "").strip().lower()
        user_id_header = request.headers.get("X-User-Id", "").strip()
        school_id_header = request.headers.get("X-User-School-Id", "").strip()

        if role_header in ["admin", "worker", "viewer"]:
            g.current_user = {
                "id": user_id_header or None,
                "role": role_header,
                "school_id": school_id_header or None,
                "email": ""
            }

        return None
