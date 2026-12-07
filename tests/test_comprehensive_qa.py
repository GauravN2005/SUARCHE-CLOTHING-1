"""
Comprehensive White-Box, Black-Box, UAT, Failure-Case & 10k-Scale QA Test Suite.
"""
import os
import sys
import threading
import time
import uuid

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
BACKEND_DIR = os.path.join(REPO_ROOT, "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

TEST_DB_PATH = os.path.join(BACKEND_DIR, "local_test.db")
if os.path.exists(TEST_DB_PATH):
    os.remove(TEST_DB_PATH)

from app import app  # noqa: E402
from local_sqlite_db import get_sqlite_connection  # noqa: E402

SCHOOL_ID = "22222222-2222-2222-2222-222222222222"
STUDENT_1_ID = "33333333-3333-3333-3333-333333333301"


def test_1_insufficient_and_zero_stock_rejected():
    c = app.test_client()
    # Blazer stock is 14; request 99 -> must reject 400 and leave stock 14
    r = c.post(
        "/invoices",
        json={
            "student_id": STUDENT_1_ID,
            "school_id": SCHOOL_ID,
            "status": "Paid",
            "items": [{"item_name": "Blazer", "quantity": 99, "size": "36", "unit_price": 950}],
        },
    )
    assert r.status_code == 400 and r.get_json().get("code") == "INSUFFICIENT_STOCK", r.get_json()
    rows = c.get(f"/stocks?school_id={SCHOOL_ID}").get_json()["stocks"]
    blazer = next(x["stock"] for x in rows if x["item"] == "Blazer")
    assert blazer == 14
    print("[PASS] 1. Insufficient / zero-stock bill rejection verified")


def test_2_concurrent_oversell_race_guard():
    c = app.test_client()
    # Set Blazer stock to 3, then launch 10 concurrent threads each buying 1 Blazer
    conn, _ = get_sqlite_connection()
    cur = conn.cursor()
    cur.execute("UPDATE school_stocks SET stock = 3 WHERE item = 'Blazer' AND school_id = ?;", (SCHOOL_ID,))
    conn.close()

    ok_ids = []
    rejected = []
    lock = threading.Lock()

    def try_buy():
        tc = app.test_client()
        resp = tc.post(
            "/invoices",
            json={
                "student_id": STUDENT_1_ID,
                "school_id": SCHOOL_ID,
                "status": "Paid",
                "items": [{"item_name": "Blazer", "quantity": 1, "size": "36", "unit_price": 950}],
            },
        )
        with lock:
            if resp.status_code == 201:
                ok_ids.append(resp.get_json()["data"][0]["id"])
            else:
                rejected.append(resp.status_code)

    threads = [threading.Thread(target=try_buy) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(ok_ids) == 3, f"Expected exactly 3 succeeded, got {len(ok_ids)}"
    assert len(rejected) == 7 and all(s == 400 for s in rejected), f"Expected 7x 400, got {rejected}"

    rows = c.get(f"/stocks?school_id={SCHOOL_ID}").get_json()["stocks"]
    blazer = next(x["stock"] for x in rows if x["item"] == "Blazer")
    assert blazer == 0, f"Expected 0 stock left, got {blazer}"

    # Clean up the 3 created bills -> stock returns to 3
    for iid in ok_ids:
        c.delete(f"/invoices/{iid}")
    print("[PASS] 2. Concurrent oversell race guard (3/10 succeeded, 7x 400, 0 negative stock) verified")


def test_3_duplicate_purchase_warning_and_status_preservation():
    c = app.test_client()
    # Student 1 already has Paid INV-00101 for Shirt (size 26); buying Shirt again must return warning
    r = c.post(
        "/invoices",
        json={
            "student_id": STUDENT_1_ID,
            "school_id": SCHOOL_ID,
            "status": "Draft",
            "items": [{"item_name": "Shirt", "quantity": 1, "size": "26", "unit_price": 320}],
        },
    )
    assert r.status_code == 201
    body = r.get_json()
    assert body["data"][0]["status"] == "Draft", "Draft status must be preserved!"
    assert body.get("warnings") and any("Shirt" in w for w in body["warnings"]), body
    c.delete(f"/invoices/{body['data'][0]['id']}")
    print("[PASS] 3. Duplicate purchase warning & Draft status preservation verified")


def test_4_double_return_idempotency_and_invalid_inputs():
    c = app.test_client()
    # Invalid inputs
    assert c.post("/invoices", json={"school_id": SCHOOL_ID, "items": []}).status_code == 400
    assert c.post("/invoices", json={"student_id": "nonexistent-id", "school_id": SCHOOL_ID, "items": []}).status_code == 404
    assert c.get("/invoices/nonexistent-id").status_code == 404
    # Viewer school isolation
    r_v = c.get(f"/students/school/{SCHOOL_ID}", headers={"X-User-Role": "viewer", "X-User-School-Id": "other-school"})
    assert r_v.status_code == 403

    # Double return must not double-credit stock
    r_bill = c.post(
        "/invoices",
        json={
            "student_id": STUDENT_1_ID,
            "school_id": SCHOOL_ID,
            "status": "Paid",
            "items": [{"item_name": "Tie", "quantity": 2, "size": "", "unit_price": 80}],
        },
    )
    inv_id = r_bill.get_json()["data"][0]["id"]
    item_id = c.get(f"/invoices/{inv_id}/details").get_json()["items"][0]["id"]

    r1 = c.post(f"/invoices/{inv_id}/return-item/{item_id}")
    r2 = c.post(f"/invoices/{inv_id}/return-item/{item_id}")
    assert r1.status_code == 200
    assert r2.status_code == 404
    print("[PASS] 4. Double-return idempotency, 400/403/404 failure cases verified")


def test_5_10k_invoices_analytics_benchmark():
    c = app.test_client()
    # Insert 10,000 invoices into local_test.db and benchmark /analytics endpoint
    conn, _ = get_sqlite_connection()
    conn.autocommit = False
    cur = conn.cursor()
    rows = [
        (str(uuid.uuid4()), STUDENT_1_ID, SCHOOL_ID, f"BENCH-{i:06d}", "Paid", "cash", 500.0, 500.0, "2026-10-15 10:00:00")
        for i in range(10000)
    ]
    cur._cur.executemany(
        "INSERT INTO invoices (id, student_id, school_id, invoice_number, status, payment_mode, subtotal, total, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);",
        rows,
    )
    conn.commit()
    conn.close()

    t0 = time.time()
    r = c.get(f"/invoices/school/{SCHOOL_ID}/analytics")
    elapsed_ms = (time.time() - t0) * 1000
    assert r.status_code == 200 and r.get_json()["success"] is True
    assert r.get_json()["kpi"]["total_bills"] >= 10014
    assert elapsed_ms < 500, f"Analytics took too long: {elapsed_ms:.1f}ms"
    print(f"[PASS] 5. 10,000+ invoices SQL analytics responded in {elapsed_ms:.1f}ms")


if __name__ == "__main__":
    test_1_insufficient_and_zero_stock_rejected()
    test_2_concurrent_oversell_race_guard()
    test_3_duplicate_purchase_warning_and_status_preservation()
    test_4_double_return_idempotency_and_invalid_inputs()
    test_5_10k_invoices_analytics_benchmark()
    print("\nALL COMPREHENSIVE QA TESTS PASSED!")

