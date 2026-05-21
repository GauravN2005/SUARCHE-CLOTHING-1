import os
import sys
import importlib

# Ensure repo root is on sys.path so we can import the package `backend.app`.
CURRENT_DIR = os.path.dirname(__file__)
BACKEND_DIR = os.path.dirname(CURRENT_DIR)
REPO_ROOT = os.path.dirname(BACKEND_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

# Expose placeholders so Vercel can detect the expected names at module level.
app = None
application = None
handler = None

# Try to import the packaged backend app first, then fall back to top-level
# `app.py`. If both fail, raise ImportError with details for build logs.
try:
    backend_app_mod = importlib.import_module("backend.app")
    app = getattr(backend_app_mod, "app")
    application = app
    handler = app
except Exception:
    try:
        if BACKEND_DIR not in sys.path:
            sys.path.insert(0, BACKEND_DIR)
        from app import app as top_app  # noqa: E402
        app = top_app
        application = top_app
        handler = top_app
    except Exception as e:
        raise ImportError(
            "Failed to import WSGI application in backend/api/index.py: tried 'backend.app' and top-level 'app.py'. "
            f"Original error: {e}"
        )
