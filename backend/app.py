# Main Flask Application
from flask import Flask, jsonify
from flask_cors import CORS
import traceback

# Support both local package imports (`backend.app`) and Vercel's flattened
# module layout where these files may be loaded as top-level modules.
try:
    from . import config as config_module
    from .config import DEBUG, CORS_ORIGINS, PERMANENT_SESSION_LIFETIME
    from .routes.auth import auth_bp
    from .routes.schools import schools_bp
    from .routes.students import students_bp
    from .routes.invoices import invoices_bp
except ImportError:
    import config as config_module
    from config import DEBUG, CORS_ORIGINS, PERMANENT_SESSION_LIFETIME
    from routes.auth import auth_bp
    from routes.schools import schools_bp
    from routes.students import students_bp
    from routes.invoices import invoices_bp

# Create Flask app instance
app = Flask(__name__)

# Load configuration
app.config.from_object(config_module)
app.config["PERMANENT_SESSION_LIFETIME"] = PERMANENT_SESSION_LIFETIME

# CORS is handled by Flask-CORS so preflight responses include the headers
# expected by the browser and Vercel edge runtime.
CORS(
    app,
    origins=CORS_ORIGINS,
    supports_credentials=True,
    methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-User-Role", "X-User-School-Id", "X-User-Id"],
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
    """Another health check endpoint"""
    return jsonify({"status": "ok"}), 200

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
