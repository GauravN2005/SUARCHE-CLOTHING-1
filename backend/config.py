# Configuration for Supabase PostgreSQL and Flask
import os
from datetime import timedelta
from dotenv import load_dotenv

# Explicitly load environment variables from backend/.env and repo root .env
# regardless of the working directory the server is launched from.
_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_BACKEND_DIR)
load_dotenv(os.path.join(_BACKEND_DIR, ".env"))
load_dotenv(os.path.join(_REPO_ROOT, ".env"))

# Supabase / PostgreSQL Configuration (set via environment variables; never hardcode credentials)
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "").strip()
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

# Flask Configuration
FLASK_ENV = os.getenv("FLASK_ENV", "development")
DEBUG = FLASK_ENV == "development"
SECRET_KEY = os.getenv("SECRET_KEY", "your-secret-key-change-in-production")
JWT_SECRET_KEY = os.getenv("JWT_SECRET", SECRET_KEY)

# CORS Configuration - Explicit origins required when supports_credentials=True
FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "https://suarche-clothing-2-frontend.vercel.app")
DEFAULT_CORS_ORIGINS = [
    "http://localhost:8000",
    "http://localhost:8080",
    "http://localhost:3000",
    "http://127.0.0.1:8000",
    "http://127.0.0.1:8080",
    "http://127.0.0.1:3000",
    FRONTEND_ORIGIN,
    "https://suarche-clothing-app.vercel.app",
    "https://suarche-clothing-2-frontend.vercel.app",
    "https://shree-tshirt-bay.vercel.app",
    "https://suarche-backend.vercel.app",
    "https://suarche-clothing.vercel.app",
]

CORS_ORIGINS_ENV = os.getenv("CORS_ORIGINS", "")
CORS_ORIGINS = list(dict.fromkeys(
    [origin.strip() for origin in CORS_ORIGINS_ENV.split(",") if origin.strip()]
    + DEFAULT_CORS_ORIGINS
))

# Session Configuration
PERMANENT_SESSION_LIFETIME = timedelta(days=7)
SESSION_COOKIE_SECURE = not DEBUG  # Enforce HTTPS in production
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
