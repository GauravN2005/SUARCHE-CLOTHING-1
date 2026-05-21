# Supabase Client Utility
from supabase import create_client

# Support both `backend.supabase_client` and a flattened top-level deployment.
try:
    from .config import SUPABASE_URL, SUPABASE_ANON_KEY
except ImportError:
    from config import SUPABASE_URL, SUPABASE_ANON_KEY

# Initialize Supabase client
supabase = create_client(SUPABASE_URL, SUPABASE_ANON_KEY)

def get_supabase():
    """Return the Supabase client instance"""
    return supabase
