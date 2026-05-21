import os
import sys
import importlib

# Ensure repository root is on sys.path so `backend.app` can be imported.
CURRENT_DIR = os.path.dirname(__file__)
REPO_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, os.pardir))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

# Declare placeholders at module level so Vercel's static check can see these
# names even if imports fail during initialization.
app = None
application = None
handler = None


# Try to load the real application from the `backend` package first. If that
# fails, attempt a top-level `app.py` fallback (legacy). If both fail, raise a
# clear ImportError so the platform build logs show the underlying reason.
try:
    backend_app_mod = importlib.import_module("backend.app")
    app = getattr(backend_app_mod, "app")
    application = app
    handler = app
except Exception:
    # Last-resort fallback for older local setups that expose `app.py` at repo root
    try:
        if os.path.abspath(REPO_ROOT) not in sys.path:
            sys.path.insert(0, REPO_ROOT)
        from app import app as top_app  # noqa: E402
        app = top_app
        application = top_app
        handler = top_app
    except Exception as e:
        # Surface an explicit message in build logs for easier debugging.
        raise ImportError(
            "Failed to import WSGI application: attempted to import 'backend.app' and top-level 'app.py' failed. "
            f"Original error: {e}"
        )
