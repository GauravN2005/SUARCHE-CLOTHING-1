"""
Seed Script for Riverside International School.
Creates persistent, production-quality sample records for:
1. Riverside International School
2. 10 Parent Details & Student Profiles
3. Excel / CSV File Generation & Bulk Import Validation
4. Comprehensive Available Stocks (Uniforms, House T-Shirts, Shoes, Accessories)
5. 10 POS Invoices (5 Draft Invoices + 5 Paid Invoices)
6. Admin User Account (admin@riverside.com / AdminPassword123!)
"""
import os
import sys
import uuid
import csv
import json

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from supabase_client import get_supabase
from auth_middleware import hash_password

def seed_riverside_data():
    print("======================================================================")
    print("SEEDING PERSISTENT DATA FOR RIVERSIDE INTERNATIONAL SCHOOL")
    print("======================================================================")
    
    supabase = get_supabase()

    # 1. Create or Get Admin User
    admin_email = "admin@riverside.com"
    admin_pass = "AdminPassword123!"
    existing_user = supabase.table("users").select("*").eq("email", admin_email).execute().data
    if existing_user:
        admin_id = existing_user[0]["id"]
        print(f"[AUTH] Admin User exists (ID: {admin_id})")
    else:
        user_payload = {
            "email": admin_email,
            "username": "Riverside Admin",
            "password_hash": hash_password(admin_pass),
            "role": "admin",
            "is_active": True
        }
        res_user = supabase.table("users").insert(user_payload).execute()
        admin_id = res_user.data[0]["id"]
        print(f"[AUTH] Created Admin User: {admin_email} (ID: {admin_id})")

    # 2. Create Riverside International School
    school_name = "Riverside International School"
    existing_school = supabase.table("schools").select("*").ilike("school_name", school_name).execute().data
    if existing_school:
        school_id = existing_school[0]["id"]
        print(f"[SCHOOL] School exists: {school_name} (ID: {school_id})")
    else:
        school_payload = {
            "school_name": school_name,
            "address": "100 Riverside Campus Road, Tech Park, Pune, Maharashtra",
            "contact_person": "Dr. A. K. Sharma (Principal)",
            "contact_person_number": "+91 98230 11223",
            "academic_year": "2026-2027"
        }
        res_school = supabase.table("schools").insert(school_payload).execute()
        school_id = res_school.data[0]["id"]
        print(f"[SCHOOL] Created School: {school_name} (ID: {school_id})")

    # 3. Seed Available Stocks Inventory
    print("[STOCKS] Seeding Available Stock Inventory...")
    stock_items = [
        # Regular Uniform Items
        {"item": "Shirt", "standard": "5th", "gender": "Boy", "size": "30", "price": 350.0, "stock": 150},
        {"item": "Shirt", "standard": "5th", "gender": "Girl", "size": "30", "price": 350.0, "stock": 140},
        {"item": "Shirt", "standard": "6th", "gender": "Boy", "size": "32", "price": 380.0, "stock": 150},
        {"item": "Shirt", "standard": "6th", "gender": "Girl", "size": "32", "price": 380.0, "stock": 130},
        {"item": "Shirt", "standard": "7th", "gender": "Boy", "size": "34", "price": 400.0, "stock": 120},
        {"item": "Pant", "standard": "5th", "gender": "Boy", "size": "30", "price": 450.0, "stock": 120},
        {"item": "Pant", "standard": "6th", "gender": "Boy", "size": "32", "price": 480.0, "stock": 110},
        {"item": "Pant", "standard": "7th", "gender": "Boy", "size": "34", "price": 500.0, "stock": 100},
        {"item": "Skirt", "standard": "5th", "gender": "Girl", "size": "30", "price": 400.0, "stock": 130},
        {"item": "Skirt", "standard": "6th", "gender": "Girl", "size": "32", "price": 420.0, "stock": 120},
        
        # House T-Shirts & Track Pants
        {"item": "T-Shirt", "standard": "5th", "gender": "Boy", "size": "S", "price": 250.0, "stock": 200},
        {"item": "T-Shirt", "standard": "6th", "gender": "Girl", "size": "M", "price": 270.0, "stock": 180},
        {"item": "Track Pant", "standard": "5th", "gender": "Boy", "size": "S", "price": 400.0, "stock": 150},
        {"item": "Track Pant", "standard": "6th", "gender": "Girl", "size": "M", "price": 420.0, "stock": 140},

        # Accessories & Shoes
        {"item": "Tie", "standard": "All", "gender": "Unisex", "size": "Free", "price": 100.0, "stock": 300},
        {"item": "Belt", "standard": "All", "gender": "Unisex", "size": "M", "price": 120.0, "stock": 300},
        {"item": "School Shoes", "standard": "5th", "gender": "Boy", "size": "5", "price": 550.0, "stock": 80},
        {"item": "School Shoes", "standard": "6th", "gender": "Girl", "size": "6", "price": 580.0, "stock": 80},
        {"item": "House Shoes", "standard": "5th", "gender": "Boy", "size": "5", "price": 500.0, "stock": 70},
        {"item": "Socks School", "standard": "All", "gender": "Unisex", "size": "M", "price": 80.0, "stock": 400},
    ]

    # Delete existing stocks for school and insert clean dataset
    try:
        supabase.table("school_stocks").delete().eq("school_id", school_id).execute()
    except Exception:
        pass

    for row in stock_items:
        row["school_id"] = school_id

    res_stock = supabase.table("school_stocks").insert(stock_items).execute()
    print(f"[STOCKS] Successfully inserted {len(res_stock.data or [])} stock items.")

    # 4. Generate CSV File for 10 Students & Parents Details
    students_data = [
        {"sr_no": 1, "std": "5th", "student_name": "Aarav Patel", "mobile_no": "9876543210", "parent_name": "Ramesh Patel", "gender": "Boy", "house": "Red", "shirt": "30", "pant": "30", "t_shirt": "S"},
        {"sr_no": 2, "std": "5th", "student_name": "Ananya Sharma", "mobile_no": "9876543211", "parent_name": "Suresh Sharma", "gender": "Girl", "house": "Blue", "shirt": "30", "skirt": "30", "t_shirt": "S"},
        {"sr_no": 3, "std": "6th", "student_name": "Vihaan Joshi", "mobile_no": "9876543212", "parent_name": "Vikram Joshi", "gender": "Boy", "house": "Green", "shirt": "32", "pant": "32", "t_shirt": "M"},
        {"sr_no": 4, "std": "6th", "student_name": "Diya Deshmukh", "mobile_no": "9876543213", "parent_name": "Rajesh Deshmukh", "gender": "Girl", "house": "Yellow", "shirt": "32", "skirt": "32", "t_shirt": "M"},
        {"sr_no": 5, "std": "7th", "student_name": "Kabir Kulkarni", "mobile_no": "9876543214", "parent_name": "Nitin Kulkarni", "gender": "Boy", "house": "Red", "shirt": "34", "pant": "34", "t_shirt": "M"},
        {"sr_no": 6, "std": "7th", "student_name": "Anvi Shinde", "mobile_no": "9876543215", "parent_name": "Anand Shinde", "gender": "Girl", "house": "Blue", "shirt": "34", "skirt": "34", "t_shirt": "M"},
        {"sr_no": 7, "std": "8th", "student_name": "Reyansh Jadhav", "mobile_no": "9876543216", "parent_name": "Sunil Jadhav", "gender": "Boy", "house": "Green", "shirt": "34", "pant": "34", "t_shirt": "L"},
        {"sr_no": 8, "std": "8th", "student_name": "Myra Pawar", "mobile_no": "9876543217", "parent_name": "Prakash Pawar", "gender": "Girl", "house": "Yellow", "shirt": "34", "skirt": "34", "t_shirt": "L"},
        {"sr_no": 9, "std": "9th", "student_name": "Ishaan More", "mobile_no": "9876543218", "parent_name": "Vijay More", "gender": "Boy", "house": "Red", "shirt": "34", "pant": "34", "t_shirt": "L"},
        {"sr_no": 10, "std": "9th", "student_name": "Saisha Kadam", "mobile_no": "9876543219", "parent_name": "Santosh Kadam", "gender": "Girl", "house": "Blue", "shirt": "34", "skirt": "34", "t_shirt": "L"}
    ]

    # Delete existing students for school
    try:
        supabase.table("students").delete().eq("school_id", school_id).execute()
    except Exception:
        pass

    for s in students_data:
        s["school_id"] = school_id

    res_students = supabase.table("students").insert(students_data).execute()
    inserted_students = res_students.data or []
    print(f"[STUDENTS] Successfully created {len(inserted_students)} Student & Parent records.")

    # Save CSV export for user reference
    csv_path = os.path.join(ROOT_DIR, "data", "riverside_students_import.csv")
    os.makedirs(os.path.join(ROOT_DIR, "data"), exist_ok=True)
    all_fieldnames = list(set().union(*(d.keys() for d in students_data)))
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=all_fieldnames)
        writer.writeheader()
        writer.writerows(students_data)
    print(f"[FILE] Saved sample student import CSV to: {csv_path}")

    # 5. Create 10 Invoices (5 Draft Invoices + 5 Paid Invoices)
    print("[INVOICES] Generating 10 POS Invoices (5 Draft + 5 Paid)...")
    
    # Clean up old invoices for school
    try:
        supabase.table("invoices").delete().eq("school_id", school_id).execute()
    except Exception:
        pass

    for idx, st in enumerate(inserted_students):
        is_draft = (idx < 5)  # First 5 are Draft, next 5 are Paid
        status = "Draft" if is_draft else "Paid"
        payment_mode = "cash" if idx % 2 == 0 else "online"
        inv_no = f"INV-RIVER-{1000 + idx}"

        subtotal = 350.0 + (450.0 if st["gender"] == "Boy" else 400.0)
        tax_amount = round(subtotal * 0.05, 2)
        grand_total = round(subtotal + tax_amount, 2)

        inv_payload = {
            "student_id": st["id"],
            "school_id": school_id,
            "invoice_number": inv_no,
            "created_by_user_id": admin_id,
            "created_by": "Riverside Admin",
            "status": status,
            "payment_mode": payment_mode,
            "subtotal": subtotal,
            "tax_percent": 5.0,
            "tax_amount": tax_amount,
            "total": grand_total,
            "utr_no": f"UTR{99887700 + idx}" if payment_mode == "online" else None,
            "has_pending_items": is_draft
        }

        res_inv = supabase.table("invoices").insert(inv_payload).execute()
        inv_id = res_inv.data[0]["id"]

        # Insert Invoice Line Items
        line_items = [
            {
                "invoice_id": inv_id,
                "item_name": "Shirt",
                "quantity": 1,
                "size": st.get("shirt") or "30",
                "unit_price": 350.0,
                "is_pending": is_draft,
                "quantity_shipped": 0 if is_draft else 1,
                "quantity_pending": 1 if is_draft else 0
            },
            {
                "invoice_id": inv_id,
                "item_name": "Pant" if st["gender"] == "Boy" else "Skirt",
                "quantity": 1,
                "size": st.get("pant") or st.get("skirt") or "30",
                "unit_price": 450.0 if st["gender"] == "Boy" else 400.0,
                "is_pending": is_draft,
                "quantity_shipped": 0 if is_draft else 1,
                "quantity_pending": 1 if is_draft else 0
            }
        ]
        supabase.table("invoice_items").insert(line_items).execute()
        print(f"  [{status.upper()} BILL] Invoice #{inv_no} for {st['student_name']} (Total: Rs. {grand_total})")

    print("\n======================================================================")
    print("RIVERSIDE INTERNATIONAL SCHOOL PERSISTENT DATA SEEDING COMPLETE! [OK]")
    print(f"  - School Name: {school_name}")
    print(f"  - Admin Login: {admin_email} / {admin_pass}")
    print(f"  - Students & Parent Profiles: 10 Records")
    print(f"  - Draft Bills: 5 Invoices (Viewable in Draft Bills tab)")
    print(f"  - Paid Bills: 5 Invoices (Viewable in Sales & Sold by Size reports)")
    print(f"  - Stock Inventory: 20 Items populated")
    print("======================================================================")

if __name__ == "__main__":
    seed_riverside_data()
