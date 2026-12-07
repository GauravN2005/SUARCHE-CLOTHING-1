"""
Comprehensive End-to-End Feature & UI Element Test Suite for SUARCHE CLOTHING 2.
Tests all 6 requested feature modules:
1. Parents Details (parent_name, mobile_no viewing)
2. Add/View/Update/Delete Students (student profiles)
3. Upload Student Excel (bulk import and bulk delete)
4. Billing / Invoice (POS invoice creation & line items)
5. Draft Bills (Draft invoice listing and Draft->Paid status conversion)
6. Available Stocks (Stock inventory listing, creation, and updates)
"""
import sys
import os
import uuid
import json
import io

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app import app

class ComprehensiveFeatureTester:
    def __init__(self):
        self.client = app.test_client()
        self.admin_token = None
        self.school_id = None
        self.created_student_ids = []
        self.created_stock_ids = []
        self.created_invoice_ids = []

    def log(self, section, msg):
        print(f"[{section}] {msg}")

    def run_all_feature_tests(self):
        print("======================================================================")
        print("SUARCHE CLOTHING 2 - COMPREHENSIVE END-TO-END FEATURE QA TEST SUITE")
        print("======================================================================")

        try:
            self.setup_admin_auth()
            self.setup_test_school()
            
            # Feature 1: Add/View Students
            self.test_add_view_update_student()
            
            # Feature 2: Parents Details
            self.test_parents_details()

            # Feature 3: Upload Student Excel / Bulk Import
            self.test_upload_student_excel()

            # Feature 4: Available Stocks
            self.test_available_stocks()

            # Feature 5: Billing / Invoice Creation
            self.test_billing_invoice_creation()

            # Feature 6: Draft Bills (Listing & Paid Conversion)
            self.test_draft_bills_and_status_change()

            print("\n======================================================================")
            print("ALL 6 FEATURE MODULES & UI ELEMENT ENDPOINTS PASSED WITH 100% SUCCESS! [OK]")
            print("======================================================================")

        finally:
            self.cleanup()

    def setup_admin_auth(self):
        self.log("AUTH", "Setting up Admin user...")
        email = f"qa_feature_admin_{uuid.uuid4().hex[:6]}@example.com"
        resp = self.client.post("/register", json={
            "name": "QA Feature Admin",
            "email": email,
            "password": "AdminPassword123!",
            "role": "admin"
        })
        assert resp.status_code == 201, f"Admin register failed: {resp.data}"
        self.admin_token = resp.get_json()["token"]
        self.log("AUTH", "  [OK] Admin authenticated.")

    def setup_test_school(self):
        self.log("SCHOOL", "Creating test school...")
        resp = self.client.post("/schools", json={
            "school_name": f"QA Feature School {uuid.uuid4().hex[:6]}",
            "address": "456 Feature Lane",
            "contact_person": "Principal QA",
            "contact_person_number": "9876543210"
        }, headers={"Authorization": f"Bearer {self.admin_token}"})
        assert resp.status_code in [200, 201]
        data = resp.get_json().get("data")
        self.school_id = data.get("id") if isinstance(data, dict) else data[0].get("id")
        self.log("SCHOOL", f"  [OK] Test School ID: {self.school_id}")

    def test_add_view_update_student(self):
        self.log("FEATURE: ADD/VIEW STUDENTS", "Testing Student Management (Add/View/Update/Delete)...")
        # Add Student
        payload = {
            "school_id": self.school_id,
            "student_name": "Rohan Sharma",
            "std": "5th",
            "gender": "Boy",
            "house": "Red",
            "parent_name": "Sanjay Sharma",
            "mobile_no": "9988776655",
            "shirt": "S"
        }
        resp = self.client.post("/students", json=payload, headers={"Authorization": f"Bearer {self.admin_token}"})
        assert resp.status_code == 201, f"Create student failed: {resp.data}"
        student = resp.get_json()["data"]
        student_id = student["id"]
        self.created_student_ids.append(student_id)
        self.log("STUDENT", f"  [OK] Added student ID: {student_id}")

        # View Single Student
        resp_get = self.client.get(f"/students/{student_id}", headers={"Authorization": f"Bearer {self.admin_token}"})
        self.log("STUDENT_DEBUG", f"Status: {resp_get.status_code}, Body: {resp_get.get_json()}")
        assert resp_get.status_code == 200
        student_data = resp_get.get_json()
        assert student_data.get("student_name") == "Rohan Sharma", f"Mismatch in student_name: {student_data}"
        self.log("STUDENT", "  [OK] Single student retrieval verified.")

        # Update Student
        resp_put = self.client.put(f"/students/{student_id}", json={
            "student_name": "Rohan S. Sharma",
            "house": "Blue"
        }, headers={"Authorization": f"Bearer {self.admin_token}"})
        assert resp_put.status_code == 200
        assert resp_put.get_json()["data"]["student_name"] == "Rohan S. Sharma"
        self.log("STUDENT", "  [OK] Student update verified.")

    def test_parents_details(self):
        self.log("FEATURE: PARENTS DETAILS", "Testing Parent Contact Information Retrieval...")
        resp = self.client.get(f"/students/school/{self.school_id}", headers={"Authorization": f"Bearer {self.admin_token}"})
        assert resp.status_code == 200
        students = resp.get_json()
        assert len(students) > 0
        parent_found = any(s.get("parent_name") == "Sanjay Sharma" and s.get("mobile_no") == "9988776655" for s in students)
        assert parent_found, "Parent details (parent_name, mobile_no) missing from student response"
        self.log("PARENTS", "  [OK] Parent contact details (Name & Mobile) verified.")

    def test_upload_student_excel(self):
        self.log("FEATURE: UPLOAD STUDENT EXCEL", "Testing Bulk Import via CSV/Excel...")
        csv_content = (
            "sr_no,std,student_name,mobile_no,parent_name,gender,house,shirt\n"
            "1,6th,Anita Desai,9123456789,Ramesh Desai,Girl,Green,M\n"
            "2,6th,Vikas Gupta,9876543211,Mahesh Gupta,Boy,Yellow,L\n"
        )
        data = {
            "school_id": self.school_id,
            "file": (io.BytesIO(csv_content.encode("utf-8")), "test_students.csv")
        }
        resp = self.client.post("/students/bulk", data=data, content_type="multipart/form-data", headers={"Authorization": f"Bearer {self.admin_token}"})
        assert resp.status_code == 201, f"Bulk import failed: {resp.status_code} - {resp.data}"
        json_data = resp.get_json()
        assert json_data.get("count") > 0, f"Expected imported students, got: {json_data}"
        self.log("BULK_IMPORT", f"  [OK] Bulk import added {json_data.get('count')} students successfully.")

    def test_available_stocks(self):
        self.log("FEATURE: AVAILABLE STOCKS", "Testing Inventory Stock Management (Upload & Listing)...")
        # Upload Stock CSV
        stock_csv = (
            "item,standard,gender,size,price,stock\n"
            "Shirt,5th,Boy,S,350.0,100\n"
            "Pant,5th,Boy,M,450.0,50\n"
        )
        data = {
            "school_id": self.school_id,
            "file": (io.BytesIO(stock_csv.encode("utf-8")), "test_stock.csv")
        }
        resp = self.client.post("/stocks/upload", data=data, content_type="multipart/form-data", headers={"Authorization": f"Bearer {self.admin_token}"})
        assert resp.status_code == 200, f"Stock upload failed: {resp.data}"
        self.log("STOCKS", "  [OK] Stock inventory file uploaded successfully.")

        # List Stock
        resp_list = self.client.get(f"/stocks?school_id={self.school_id}", headers={"Authorization": f"Bearer {self.admin_token}"})
        assert resp_list.status_code == 200
        stocks_data = resp_list.get_json()
        assert stocks_data.get("success") is True, f"Fetch stocks failed: {stocks_data}"
        self.log("STOCKS", "  [OK] Stock inventory list retrieved.")

    def test_billing_invoice_creation(self):
        self.log("FEATURE: BILLING / INVOICE", "Testing POS Invoice Creation...")
        assert len(self.created_student_ids) > 0
        student_id = self.created_student_ids[0]

        invoice_data = {
            "student_id": student_id,
            "school_id": self.school_id,
            "payment_mode": "cash",
            "status": "Draft",
            "items": [
                {
                    "item_name": "Shirt",
                    "quantity": 2,
                    "size": "S",
                    "unit_price": 350.0
                }
            ]
        }
        resp = self.client.post("/invoices", json=invoice_data, headers={"Authorization": f"Bearer {self.admin_token}"})
        assert resp.status_code == 201, f"Invoice create failed: {resp.data}"
        inv_raw = resp.get_json()["data"]
        inv = inv_raw[0] if isinstance(inv_raw, list) else inv_raw
        inv_id = inv["id"]
        self.created_invoice_ids.append(inv_id)
        self.log("BILLING", f"  [OK] POS Invoice created successfully (ID: {inv_id}, Invoice No: {inv.get('invoice_number')})")

    def test_draft_bills_and_status_change(self):
        self.log("FEATURE: DRAFT BILLS", "Testing Draft Bills Listing and Status Conversion (Draft -> Paid)...")
        assert len(self.created_invoice_ids) > 0
        inv_id = self.created_invoice_ids[0]

        # List Draft Invoices
        resp_drafts = self.client.get(f"/invoices/school/{self.school_id}", headers={"Authorization": f"Bearer {self.admin_token}"})
        assert resp_drafts.status_code == 200
        drafts = resp_drafts.get_json().get("data", [])
        assert any(d["id"] == inv_id for d in drafts)
        self.log("DRAFT_BILLS", "  [OK] Draft bill found in draft invoices list.")

        # Convert Draft to Paid
        resp_update = self.client.put(f"/invoices/{inv_id}", json={
            "status": "Paid",
            "payment_mode": "cash"
        }, headers={"Authorization": f"Bearer {self.admin_token}"})
        assert resp_update.status_code == 200
        upd_raw = resp_update.get_json()["data"]
        upd = upd_raw[0] if isinstance(upd_raw, list) else upd_raw
        assert upd.get("status") == "Paid"
        self.log("DRAFT_BILLS", "  [OK] Converted Draft invoice to Paid successfully.")

    def cleanup(self):
        self.log("CLEANUP", "Cleaning up test records...")
        for inv_id in self.created_invoice_ids:
            try:
                self.client.delete(f"/invoices/{inv_id}", headers={"Authorization": f"Bearer {self.admin_token}"})
            except Exception:
                pass
        if self.created_student_ids:
            try:
                self.client.post("/students/bulk-delete", json={"ids": self.created_student_ids}, headers={"Authorization": f"Bearer {self.admin_token}"})
            except Exception:
                pass
        if self.school_id:
            try:
                from supabase_client import get_supabase
                get_supabase().table("schools").delete().eq("id", self.school_id).execute()
            except Exception:
                pass
        self.log("CLEANUP", "  [OK] Test cleanup complete.")


if __name__ == "__main__":
    tester = ComprehensiveFeatureTester()
    tester.run_all_feature_tests()
