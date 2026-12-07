# Main Flask Application
from flask import Flask, jsonify
from flask_cors import CORS
import traceback

# Support both local package imports (`backend.app`) and Vercel's flattened
# module layout where these files may be loaded as top-level modules.
try:
    from . import config as config_module
    from .config import DEBUG, CORS_ORIGINS, PERMANENT_SESSION_LIFETIME
    from .auth_middleware import init_auth_middleware
    from .routes.auth import auth_bp
    from .routes.schools import schools_bp
    from .routes.students import students_bp
    from .routes.invoices import invoices_bp
except ImportError:
    import config as config_module
    from config import DEBUG, CORS_ORIGINS, PERMANENT_SESSION_LIFETIME
    from auth_middleware import init_auth_middleware
    from routes.auth import auth_bp
    from routes.schools import schools_bp
    from routes.students import students_bp
    from routes.invoices import invoices_bp

# Create Flask app instance
app = Flask(__name__)

# Load configuration
app.config.from_object(config_module)
app.config["PERMANENT_SESSION_LIFETIME"] = PERMANENT_SESSION_LIFETIME

# Initialize JWT Authentication Middleware
init_auth_middleware(app)

# CORS configuration
CORS(
    app,
    origins=CORS_ORIGINS,
    supports_credentials=True,
    methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-User-Role", "X-User-School-Id", "X-User-Id", "X-Idempotency-Key"],
)

# Register blueprints (route modules)
app.register_blueprint(auth_bp)
app.register_blueprint(schools_bp)
app.register_blueprint(students_bp)
app.register_blueprint(invoices_bp)

# Health check endpoint
@app.route("/", methods=["GET"])
def health_check():
    """Health check endpoint"""
    return jsonify({
        "status": "API Server is running",
        "environment": "development" if DEBUG else "production"
    }), 200

@app.route("/health", methods=["GET"])
def health():
    """Health check endpoint verifying Supabase PostgreSQL connectivity"""
    try:
        try:
            from .supabase_client import get_connection, release_connection
        except ImportError:
            from supabase_client import get_connection, release_connection
        conn, pool = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
                cur.fetchone()
        finally:
            release_connection(conn, pool)
        return jsonify({"status": "ok", "database": "supabase"}), 200
    except Exception as e:
        return jsonify({"status": "error", "database": "disconnected", "message": str(e)}), 503

# Error handlers
@app.errorhandler(404)
def not_found(e):
    """Handle 404 errors"""
    return jsonify({"message": "Endpoint not found"}), 404

@app.errorhandler(Exception)
def handle_exception(e):
    """Handle all unhandled exceptions and print traceback"""
    print("!!! UNHANDLED EXCEPTION !!!")
    traceback.print_exc()
    response_data = {"message": f"Server error: {str(e)}"}
    if app.config.get("DEBUG", False):
        response_data["traceback"] = traceback.format_exc()
    return jsonify(response_data), 500

if __name__ == "__main__":
    # Run the development server
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=DEBUG,
        threaded=True
    )
