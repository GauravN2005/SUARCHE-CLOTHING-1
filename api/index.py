import os
import sys
import importlib

# Ensure repo root is on sys.path so we can import the package `backend.app`.
CURRENT_DIR = os.path.dirname(__file__)
REPO_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, os.pardir))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

# Prefer importing as package `backend.app` so package-relative imports inside
# `backend/app.py` (like `from .config import ...`) work when Vercel loads
# this file as a function entrypoint. Fall back to importing a top-level
# `app` module for local/dev setups.
try:
    backend_app_mod = importlib.import_module("backend.app")
    app = getattr(backend_app_mod, "app")
    # Provide common WSGI/ASGI callable names Vercel looks for
    application = app
    handler = app
except Exception:
    # Last-resort fallback for older local setups that expose `app.py` at repo root
    if os.path.abspath(REPO_ROOT) not in sys.path:
        sys.path.insert(0, REPO_ROOT)
    try:
        from app import app  # noqa: E402
        application = app
        handler = app
    except Exception as e:
        # Make failures explicit so build logs show the underlying exception
        raise ImportError(f"Failed to import application from backend or top-level app.py: {e}")
