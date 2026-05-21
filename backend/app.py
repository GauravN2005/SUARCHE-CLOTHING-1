# Main Flask Application
from flask import Flask, jsonify, request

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

# CORS is handled in before_request and after_request handlers below


@app.before_request
def handle_preflight():
    """Handle CORS preflight requests"""
    if request.method == "OPTIONS":
        response = jsonify({"status": "ok"})
        origin = request.headers.get("Origin")
        # If origin is in allowed list, echo it; otherwise fall back to wildcard
        if origin and ("*" in CORS_ORIGINS or origin in CORS_ORIGINS):
            response.headers["Access-Control-Allow-Origin"] = origin
        else:
            response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type,Authorization"
        response.headers["Access-Control-Allow-Methods"] = "GET,POST,PUT,DELETE,OPTIONS"
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Vary"] = "Origin"
        return response, 200


@app.after_request
def apply_cors_headers(response):
    """Apply CORS headers to all responses"""
    origin = request.headers.get("Origin")
    if origin and ("*" in CORS_ORIGINS or origin in CORS_ORIGINS):
        response.headers["Access-Control-Allow-Origin"] = origin
    else:
        response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type,Authorization"
    response.headers["Access-Control-Allow-Methods"] = "GET,POST,PUT,DELETE,OPTIONS"
    response.headers["Access-Control-Allow-Credentials"] = "true"
    response.headers["Vary"] = "Origin"
    return response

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

@app.errorhandler(500)
def server_error(e):
    """Handle 500 errors"""
    return jsonify({"message": "Internal server error"}), 500

if __name__ == "__main__":
    # Run the development server
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=DEBUG,
        threaded=True
    )
