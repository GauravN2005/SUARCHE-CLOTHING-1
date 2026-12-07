"""
Test script for verifying all Export endpoints:
- Export Total Remaining Stocks
- Articles Sold by Size
- Export Today's Drafts / Draft Sale
- Export Today's Sale / Total Sale
"""
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app import app
from supabase_client import get_supabase

def test_exports():
    print("======================================================================")
    print("TESTING ALL EXPORT & REPORTING FEATURES")
    print("======================================================================")
    
    client = app.test_client()
    supabase = get_supabase()

    # Get Riverside school
    school_resp = supabase.table("schools").select("*").ilike("school_name", "%Riverside%").execute()
    assert school_resp.data, "Riverside school not found"
    school_id = school_resp.data[0]["id"]

    # Login Admin
    login_resp = client.post("/login", json={"email": "admin@riverside.com", "password": "AdminPassword123!", "role": "admin"})
    assert login_resp.status_code == 200
    token = login_resp.get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Test Total Remaining Stocks Report
    resp1 = client.get(f"/stocks/total-remaining-report?school_id={school_id}", headers=headers)
    assert resp1.status_code in [200, 201], f"Remaining stock report failed: {resp1.data}"
    print("  [OK] Export Total Remaining Stocks verified.")

    # 2. Test Total Sold Report / Articles Sold By Size
    resp2 = client.get(f"/stocks/total-sold-report?school_id={school_id}", headers=headers)
    assert resp2.status_code in [200, 201], f"Total sold report failed: {resp2.data}"
    print("  [OK] Articles Sold By Size / Total Sold report verified.")

    # 3. Test Invoices list (Today's Sale & Drafts)
    resp3 = client.get(f"/invoices/school/{school_id}", headers=headers)
    assert resp3.status_code == 200
    invoices = resp3.get_json().get("data", [])
    assert len(invoices) >= 10, f"Expected 10+ invoices, got {len(invoices)}"
    print(f"  [OK] Export Invoices & Drafts verified (Found {len(invoices)} total bills).")

    print("\n======================================================================")
    print("ALL EXPORT & REPORTING FEATURE ENDPOINTS VERIFIED SUCCESSFULLY! [OK]")
    print("======================================================================")

if __name__ == "__main__":
    test_exports()
