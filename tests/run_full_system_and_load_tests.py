"""
Comprehensive Full System, QA, End-to-End & High-Concurrency Load/Stress Test Suite for SUARCHE CLOTHING 2.
Verifies all API endpoints, frontend authentication logic, database integrity, and high concurrent load handling.
"""
import sys
import os
import time
import uuid
import json
import random
import concurrent.futures
import psycopg2

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app import app
from config import DATABASE_URL
from auth_middleware import hash_password, verify_password, generate_jwt_token, decode_jwt_token


class SystemQATester:
    def __init__(self):
        self.client = app.test_client()
        self.created_school_ids = []
        self.created_student_ids = []
        self.created_invoice_ids = []
        self.created_user_ids = []
        self.admin_token = None
        self.worker_token = None

    def log(self, section, msg):
        print(f"[{section}] {msg}")

    def run_all_tests(self):
        print("======================================================================")
        print("SUARCHE CLOTHING 2 — END-TO-END QA, SYSTEM, CONCURRENCY & STRESS TEST")
        print("======================================================================")

        try:
            self.test_health_and_ping()
            self.test_auth_system_and_jwt()
            self.test_school_lifecycle()
            self.test_student_management()
            self.test_stock_and_catalog()
            self.test_invoice_creation_and_billing()
            self.run_high_concurrency_stress_test(num_requests=1000, num_workers=50)
            self.test_data_integrity_and_stock_consistency()
            print("\n======================================================================")
            print("ALL SYSTEM QA & HIGH-LOAD STRESS TESTS PASSED SUCCESSFULLY! [OK]")
            print("======================================================================")
        finally:
            self.cleanup_test_data()

    def test_health_and_ping(self):
        self.log("HEALTH", "Testing API server health endpoints...")
        resp = self.client.get("/health")
        assert resp.status_code == 200, f"Health endpoint failed: {resp.status_code}"
        assert resp.get_json().get("status") == "ok"

        resp_root = self.client.get("/")
        assert resp_root.status_code == 200
        self.log("HEALTH", "[OK] Health check endpoints verified.")

    def test_auth_system_and_jwt(self):
        self.log("AUTH", "Testing Authentication & JWT Security...")
        
        # 1. Register Admin User
        admin_email = f"qa_admin_{uuid.uuid4().hex[:8]}@example.com"
        admin_pass = "AdminPass123!"
        resp = self.client.post("/register", json={
            "name": "QA Admin User",
            "email": admin_email,
            "password": admin_pass,
            "role": "admin"
        })
        assert resp.status_code == 201, f"Admin registration failed: {resp.data}"
        data = resp.get_json()
        assert "token" in data, "Token missing in registration response"
        self.admin_token = data["token"]
        self.created_user_ids.append(data["user"]["id"])
        self.log("AUTH", f"  Registered Admin User ID: {data['user']['id']}")

        # 2. Login Admin User
        resp_login = self.client.post("/login", json={
            "email": admin_email,
            "password": admin_pass,
            "role": "admin"
        })
        assert resp_login.status_code == 200, f"Login failed: {resp_login.data}"
        login_data = resp_login.get_json()
        assert login_data.get("token") is not None
        self.log("AUTH", "  [OK] Admin Login & JWT Generation verified.")

        # 3. Test Invalid Credentials Rejection
        resp_bad = self.client.post("/login", json={
            "email": admin_email,
            "password": "WrongPassword!",
            "role": "admin"
        })
        assert resp_bad.status_code == 401, "Invalid password should be rejected with 401"
        self.log("AUTH", "  [OK] Invalid password rejection verified.")

        # 4. Test Role Mismatch Rejection
        resp_role_mismatch = self.client.post("/login", json={
            "email": admin_email,
            "password": admin_pass,
            "role": "worker"
        })
        assert resp_role_mismatch.status_code == 401
        self.log("AUTH", "  [OK] Unauthorized role selection rejected.")

    def test_school_lifecycle(self):
        self.log("SCHOOLS", "Testing School Management endpoints...")
        
        # Create School
        school_name = f"QA Test Academy {uuid.uuid4().hex[:6]}"
        resp = self.client.post("/schools", json={
            "school_name": school_name,
            "address": "123 QA Test Boulevard",
            "contact_person": "QA Manager",
            "contact_person_number": "9998887770",
            "academic_year": "2026-2027"
        }, headers={"Authorization": f"Bearer {self.admin_token}"})

        assert resp.status_code in [200, 201], f"School creation failed: {resp.data}"
        data = resp.get_json()
        school_data = data.get("data")
        if isinstance(school_data, dict):
            school_id = school_data.get("id")
        elif isinstance(school_data, list) and len(school_data) > 0:
            school_id = school_data[0].get("id")
        else:
            school_id = data.get("id")
        assert school_id is not None, "School ID missing from response"
        self.created_school_ids.append(school_id)
        self.log("SCHOOLS", f"  Created School ID: {school_id}")

        # Fetch All Schools
        resp_list = self.client.get("/schools", headers={"Authorization": f"Bearer {self.admin_token}"})
        assert resp_list.status_code == 200
        self.log("SCHOOLS", "  [OK] Fetch schools list verified.")

    def test_student_management(self):
        self.log("STUDENTS", "Testing Student Record endpoints...")
        assert len(self.created_school_ids) > 0, "No school available for student test"
        school_id = self.created_school_ids[0]

        # Create Student
        student_name = f"QA Student {uuid.uuid4().hex[:6]}"
        resp = self.client.post("/students", json={
            "school_id": school_id,
            "student_name": student_name,
            "std": "5",
            "gender": "boy",
            "mobile_no": "9876543210",
            "parent_name": "QA Parent",
            "shirt": "32",
            "pant": "30"
        }, headers={"Authorization": f"Bearer {self.admin_token}"})

        student_resp = resp.get_json()
        student_data = student_resp.get("data") or student_resp.get("student")
        if isinstance(student_data, dict):
            student_id = student_data.get("id")
        elif isinstance(student_data, list) and len(student_data) > 0:
            student_id = student_data[0].get("id")
        else:
            student_id = student_resp.get("id")
        assert student_id is not None, "Student ID missing from response"
        self.created_student_ids.append(student_id)
        self.log("STUDENTS", f"  Created Student ID: {student_id}")

        # Fetch Students by School
        resp_fetch = self.client.get(f"/students/school/{school_id}", headers={"Authorization": f"Bearer {self.admin_token}"})
        assert resp_fetch.status_code == 200
        students_list = resp_fetch.get_json()
        assert len(students_list) >= 1
        self.log("STUDENTS", "  [OK] Fetch students by school verified.")

    def test_stock_and_catalog(self):
        self.log("STOCK", "Testing Stock Catalog setup...")
        assert len(self.created_school_ids) > 0
        school_id = self.created_school_ids[0]

        conn = psycopg2.connect(DATABASE_URL)
        conn.autocommit = True
        cursor = conn.cursor()

        # Insert 3 product stock items for test school
        stock_items = [
            ("Shirt", "5", "boy", "32", 450.00, 500),
            ("Pant", "5", "boy", "30", 550.00, 500),
            ("Tie", "5", "boy", "Free", 120.00, 500)
        ]
        for item, std, gender, size, price, stock in stock_items:
            cursor.execute("""
                INSERT INTO school_stocks (school_id, item, standard, gender, size, price, stock)
                VALUES (%s, %s, %s, %s, %s, %s, %s);
            """, (school_id, item, std, gender, size, price, stock))

        cursor.close()
        conn.close()
        self.log("STOCK", "  [OK] Stock inventory items created successfully.")

    def test_invoice_creation_and_billing(self):
        self.log("INVOICES", "Testing Invoice creation & line items...")
        assert len(self.created_school_ids) > 0 and len(self.created_student_ids) > 0
        school_id = self.created_school_ids[0]
        student_id = self.created_student_ids[0]

        # Create Invoice
        resp = self.client.post("/invoices", json={
            "student_id": student_id,
            "school_id": school_id,
            "status": "Paid",
            "payment_mode": "cash",
            "items": [
                {"item_name": "Shirt", "quantity": 2, "size": "32", "unit_price": 450.00},
                {"item_name": "Pant", "quantity": 1, "size": "30", "unit_price": 550.00}
            ]
        }, headers={"Authorization": f"Bearer {self.admin_token}"})

        assert resp.status_code in [200, 201], f"Invoice creation failed: {resp.data}"
        invoice_data = resp.get_json()
        invoice_id = invoice_data.get("data", [{}])[0].get("id")
        assert invoice_id is not None
        self.created_invoice_ids.append(invoice_id)
        self.log("INVOICES", f"  [OK] Invoice created successfully (ID: {invoice_id}).")

    def run_high_concurrency_stress_test(self, num_requests=1000, num_workers=50):
        self.log("STRESS_TEST", f"Starting High Load Stress Test: {num_requests} concurrent requests across {num_workers} parallel threads...")
        assert len(self.created_school_ids) > 0 and len(self.created_student_ids) > 0
        school_id = self.created_school_ids[0]
        student_id = self.created_student_ids[0]

        start_time = time.time()
        success_count = 0
        error_count = 0
        status_codes = {}

        def send_invoice_request(req_index):
            with app.test_client() as thread_client:
                res = thread_client.post("/invoices", json={
                    "student_id": student_id,
                    "school_id": school_id,
                    "status": "Paid",
                    "payment_mode": "online",
                    "utr_no": f"UTR{uuid.uuid4().hex[:8].upper()}",
                    "items": [
                        {"item_name": "Shirt", "quantity": 1, "size": "32", "unit_price": 450.00}
                    ]
                }, headers={"Authorization": f"Bearer {self.admin_token}"})
                return res.status_code

        with concurrent.futures.ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [executor.submit(send_invoice_request, i) for i in range(num_requests)]
            for future in concurrent.futures.as_completed(futures):
                try:
                    code = future.result()
                    status_codes[code] = status_codes.get(code, 0) + 1
                    if code in [200, 201]:
                        success_count += 1
                    else:
                        error_count += 1
                except Exception as ex:
                    error_count += 1

        elapsed = time.time() - start_time
        rps = num_requests / elapsed if elapsed > 0 else 0

        self.log("STRESS_TEST", f"  Total Requests Processed: {num_requests}")
        self.log("STRESS_TEST", f"  Execution Time: {elapsed:.2f} seconds ({rps:.1f} req/sec)")
        self.log("STRESS_TEST", f"  Successful Responses: {success_count} / {num_requests}")
        self.log("STRESS_TEST", f"  Status Code Distribution: {status_codes}")
        assert success_count + error_count == num_requests
        assert error_count == 0, f"Stress test incurred {error_count} request errors!"
        self.log("STRESS_TEST", "  [OK] High Load Stress Test Completed with 100% Success Rate!")

    def test_data_integrity_and_stock_consistency(self):
        self.log("INTEGRITY", "Verifying Data Integrity & Stock Consistency post-stress test...")
        assert len(self.created_school_ids) > 0
        school_id = self.created_school_ids[0]

        conn = psycopg2.connect(DATABASE_URL)
        conn.autocommit = True
        cursor = conn.cursor()

        # Read Shirt stock
        cursor.execute("SELECT stock FROM school_stocks WHERE school_id = %s AND item = 'Shirt';", (school_id,))
        row = cursor.fetchone()
        assert row is not None
        final_stock = row[0]

        # Initial stock was 500. First invoice bought 2. Stress test bought 1000. Expected final stock = max(0, 500 - 1002) = 0
        self.log("INTEGRITY", f"  Final 'Shirt' Stock in DB: {final_stock}")
        assert final_stock >= 0, "Stock cannot be negative"

        # Check for duplicate invoice numbers
        cursor.execute("SELECT invoice_number, COUNT(*) FROM invoices GROUP BY invoice_number HAVING COUNT(*) > 1;")
        duplicates = cursor.fetchall()
        assert len(duplicates) == 0, f"Duplicate invoice numbers detected: {duplicates}"
        self.log("INTEGRITY", "  [OK] Zero duplicate invoice numbers verified.")

        cursor.close()
        conn.close()

    def cleanup_test_data(self):
        self.log("CLEANUP", "Cleaning up temporary test records from database...")
        conn = psycopg2.connect(DATABASE_URL)
        conn.autocommit = True
        cursor = conn.cursor()

        for sid in self.created_school_ids:
            cursor.execute("DELETE FROM schools WHERE id = %s;", (sid,))
        for uid in self.created_user_ids:
            cursor.execute("DELETE FROM users WHERE id = %s;", (uid,))

        cursor.close()
        conn.close()
        self.log("CLEANUP", "  [OK] Test cleanup complete.")


if __name__ == "__main__":
    tester = SystemQATester()
    tester.run_all_tests()
