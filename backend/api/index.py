import os
import sys
import importlib

# Ensure repo root is on sys.path so we can import the package `backend.app`.
CURRENT_DIR = os.path.dirname(__file__)
BACKEND_DIR = os.path.dirname(CURRENT_DIR)
REPO_ROOT = os.path.dirname(BACKEND_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

# Prefer importing as package `backend.app` so package-relative imports inside
# `backend/app.py` (like `from .config import ...`) work when Vercel loads
# this file as a function entrypoint. Fall back to importing a top-level
# `app` module for local/dev setups.
try:
    backend_app_mod = importlib.import_module("backend.app")
    app = getattr(backend_app_mod, "app")
except Exception:
    if BACKEND_DIR not in sys.path:
        sys.path.insert(0, BACKEND_DIR)
    from app import app  # noqa: E402
