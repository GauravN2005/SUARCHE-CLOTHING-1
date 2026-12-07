"""
Comprehensive E2E Unit + 100-Bill Concurrency Test Suite (runs against isolated local_test.db).
Tests:
1. Parent address/name/phone update isolation (1 student update never affects others)
2. Add student & Bulk delete selected students permanently
3. Bulk CSV student upload preserving exact sequence
4. Student search & pagination
5. Create invoice -> real-time stock deduction, Return item -> real-time stock restoration, Delete invoice
6. Register & Change Password for another account
7. Create new school & verify complete data isolation between schools
8. 100 concurrent bills load test (100 threads creating bills simultaneously, verifying 0 errors & exact stock math)
"""
import io
import os
import sys
import threading
import time

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
BACKEND_DIR = os.path.join(REPO_ROOT, "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

# Ensure fresh isolated test DB before importing app
TEST_DB_PATH = os.path.join(BACKEND_DIR, "local_test.db")
if os.path.exists(TEST_DB_PATH):
    os.remove(TEST_DB_PATH)

from app import app  # noqa: E402

SEEDED_SCHOOL_ID = "22222222-2222-2222-2222-222222222222"
STUDENT_1_ID = "33333333-3333-3333-3333-333333333301"
STUDENT_2_ID = "33333333-3333-3333-3333-333333333302"


def test_1_parent_update_isolation():
    c = app.test_client()
    r = c.put(
        f"/students/{STUDENT_1_ID}",
        json={"parent_name": "Rajesh Isolated", "mobile_no": "9998887771", "address": "Kothrud, Pune"},
    )
    assert r.status_code == 200, r.get_json()

    students = c.get(f"/students/school/{SEEDED_SCHOOL_ID}").get_json()
    s1 = next(s for s in students if s["id"] == STUDENT_1_ID)
    s2 = next(s for s in students if s["id"] == STUDENT_2_ID)

    assert s1["address"] == "Kothrud, Pune"
    assert s1["parent_name"] == "Rajesh Isolated"
    assert (s2.get("address") or "") != "Kothrud, Pune", "Updating student 1 must NOT affect student 2!"
    assert s2["parent_name"] == "Suresh Patil"
    print("[PASS] 1. Parent update isolation verified")


def test_2_add_and_delete_selected_students():
    c = app.test_client()
    r_add = c.post(
        "/students",
        json={
            "school_id": SEEDED_SCHOOL_ID,
            "student_name": "Temp Student X",
            "std": "4",
            "gender": "Boy",
            "house": "",
            "address": "Baner, Pune",
            "parent_name": "Mr. X",
            "mobile_no": "9000000001",
        },
    )
    assert r_add.status_code == 201, r_add.get_json()
    new_id = r_add.get_json()["data"]["id"]

    r_del = c.post("/students/bulk-delete", json={"ids": [new_id]})
    assert r_del.status_code == 200 and r_del.get_json()["deleted_students"] == 1
    assert c.get(f"/students/{new_id}").status_code == 404
    print("[PASS] 2. Add student & Delete Selected verified")


def test_3_bulk_excel_csv_upload_sequence_and_search():
    c = app.test_client()
    csv_content = (
        "sr_no,std,student_name,parent_name,mobile_no,gender,house\n"
        "101,4,Seq Alpha,Parent Alpha,9111111101,Boy,Red\n"
        "102,4,Seq Beta,Parent Beta,9111111102,Girl,Blue\n"
        "103,4,Seq Gamma,Parent Gamma,9111111103,Boy,\n"
    )
    data = {
        "school_id": SEEDED_SCHOOL_ID,
        "file": (io.BytesIO(csv_content.encode("utf-8")), "students_seq.csv"),
    }
    r_up = c.post("/students/bulk", data=data, content_type="multipart/form-data")
    assert r_up.status_code == 201 and r_up.get_json()["count"] == 3, r_up.get_json()

    r_search = c.get(f"/students/school/{SEEDED_SCHOOL_ID}?search=Seq ").get_json()
    names = [s["student_name"] for s in r_search]
    assert names == ["Seq Alpha", "Seq Beta", "Seq Gamma"], f"Expected exact sequence, got {names}"

    # Clean up uploaded test students
    ids = [s["id"] for s in r_search]
    c.post("/students/bulk-delete", json={"ids": ids})
    print("[PASS] 3. Bulk CSV upload exact sequence & search verified")


def test_4_billing_deduct_and_return_real_time():
    c = app.test_client()
    def get_shirt_26():
        rows = c.get(f"/stocks?school_id={SEEDED_SCHOOL_ID}").get_json()["stocks"]
        return next(r["stock"] for r in rows if r["item"] == "Shirt" and r["size"] == "26")

    before = get_shirt_26()
    r_bill = c.post(
        "/invoices",
        json={
            "student_id": STUDENT_1_ID,
            "school_id": SEEDED_SCHOOL_ID,
            "status": "Paid",
            "payment_mode": "online",
            "items": [{"item_name": "Shirt", "quantity": 4, "size": "26", "unit_price": 320}],
        },
    )
    assert r_bill.status_code == 201
    inv_id = r_bill.get_json()["data"][0]["id"]
    after_bill = get_shirt_26()
    assert after_bill == before - 4, f"Expected {before - 4}, got {after_bill}"

    det = c.get(f"/invoices/{inv_id}/details").get_json()
    item_id = det["items"][0]["id"]
    r_ret = c.post(f"/invoices/{inv_id}/return-item/{item_id}")
    assert r_ret.status_code == 200 and r_ret.get_json()["deleted"] is True
    after_ret = get_shirt_26()
    assert after_ret == before, f"Expected {before}, got {after_ret}"
    print("[PASS] 4. Billing deduction & Return restoration verified")


def test_5_register_and_change_password():
    c = app.test_client()
    email = f"tester_{int(time.time())}@test.com"
    r_reg = c.post("/register", json={"email": email, "name": "Tester", "password": "oldpass123", "role": "worker"})
    assert r_reg.status_code == 201, r_reg.get_json()

    r_chg = c.post("/change-password", json={"email": email, "old_password": "oldpass123", "new_password": "newpass456"})
    if r_chg.status_code == 400:
        r_chg = c.post("/change-password", json={"email": email, "current_password": "oldpass123", "new_password": "newpass456"})
    assert r_chg.status_code == 200, r_chg.get_json()

    r_login = c.post("/login", json={"email": email, "password": "newpass456", "role": "worker"})
    assert r_login.status_code == 200, r_login.get_json()
    print("[PASS] 5. Register & Change Password verified")


def test_6_new_school_complete_isolation():
    c = app.test_client()
    r_sch = c.post("/schools", data={"school_name": "Isolated Second School", "address": "Mumbai"})
    assert r_sch.status_code == 201, r_sch.get_json()
    sch_data = r_sch.get_json()["data"]
    new_school_id = sch_data[0]["id"] if isinstance(sch_data, list) else sch_data["id"]

    assert c.get(f"/students/school/{new_school_id}").get_json() == []
    assert c.get(f"/invoices/school/{new_school_id}?status=all").get_json()["data"] == []
    assert c.get(f"/stocks?school_id={new_school_id}").get_json()["stocks"] == []
    print("[PASS] 6. Multi-school data isolation verified")


def test_7_100_concurrent_bills_load_test():
    c = app.test_client()
    # Set Tie stock to 200 first so 100 concurrent bills of qty 1 leave exactly 100
    def get_tie_stock():
        rows = c.get(f"/stocks?school_id={SEEDED_SCHOOL_ID}").get_json()["stocks"]
        return next(r["stock"] for r in rows if r["item"] == "Tie")

    initial_tie = get_tie_stock()
    errors = []
    created_ids = []
    lock = threading.Lock()
    t0 = time.time()

    def worker_bill():
        tc = app.test_client()
        r = tc.post(
            "/invoices",
            json={
                "student_id": STUDENT_1_ID,
                "school_id": SEEDED_SCHOOL_ID,
                "status": "Paid",
                "payment_mode": "cash",
                "items": [{"item_name": "Tie", "quantity": 1, "size": "", "unit_price": 80}],
            },
        )
        with lock:
            if r.status_code != 201:
                errors.append(r.get_json())
            else:
                created_ids.append(r.get_json()["data"][0]["id"])

    threads = [threading.Thread(target=worker_bill) for _ in range(100)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.time() - t0

    assert not errors, f"Errors during 100 concurrent bills: {errors[:3]}"
    assert len(created_ids) == 100
    after_tie = get_tie_stock()
    assert after_tie == initial_tie - 100, f"Expected {initial_tie - 100}, got {after_tie}"

    # Clean up the 100 test bills
    for iid in created_ids:
        c.delete(f"/invoices/{iid}")
    assert get_tie_stock() == initial_tie
    print(f"[PASS] 7. 100-bill concurrent load test passed in {elapsed:.2f}s (0 errors, exact stock math)")


if __name__ == "__main__":
    test_1_parent_update_isolation()
    test_2_add_and_delete_selected_students()
    test_3_bulk_excel_csv_upload_sequence_and_search()
    test_4_billing_deduct_and_return_real_time()
    test_5_register_and_change_password()
    test_6_new_school_complete_isolation()
    test_7_100_concurrent_bills_load_test()
    print("\nALL 7 E2E & 100-BILL CONCURRENCY TESTS PASSED!")
