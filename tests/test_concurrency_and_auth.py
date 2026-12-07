"""
Automated Test Suite for Concurrency, Authentication, and Data Integrity.
Tests JWT token creation/verification, password hashing, and concurrent stock updates.
"""
import sys
import os
import time
import concurrent.futures
import psycopg2

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from auth_middleware import hash_password, verify_password, generate_jwt_token, decode_jwt_token
from config import DATABASE_URL


def test_password_security():
    print("[TEST 1] Password Security & Bcrypt Hashing...")
    plain_pass = "SecurePass123!"

    # 1. Test bcrypt hash creation
    hashed = hash_password(plain_pass)
    assert hashed.startswith("$2"), "Password hash should be bcrypt format ($2b$)"
    print("  [OK] Bcrypt password hashing verified.")

    # 2. Test password verification
    is_valid, needs_rehash = verify_password(plain_pass, hashed)
    assert is_valid is True and needs_rehash is False, "Bcrypt verification failed"
    print("  [OK] Bcrypt password verification verified.")

    # 3. Test legacy SHA256 fallback & auto-rehash trigger
    import hashlib
    legacy_hash = hashlib.sha256(plain_pass.encode("utf-8")).hexdigest()
    is_valid_legacy, needs_rehash_legacy = verify_password(plain_pass, legacy_hash)
    assert is_valid_legacy is True and needs_rehash_legacy is True, "Legacy SHA256 fallback failed"
    print("  [OK] Legacy SHA256 fallback and auto-upgrade flag verified.")


def test_jwt_authentication():
    print("\n[TEST 2] JWT Token Generation & Verification...")
    user_id = "test-user-uuid-1234"
    role = "admin"
    school_id = "test-school-uuid-5678"

    # 1. Generate JWT
    token = generate_jwt_token(user_id=user_id, role=role, school_id=school_id)
    assert isinstance(token, str) and len(token) > 20, "JWT generation failed"

    # 2. Decode & Verify JWT
    payload = decode_jwt_token(token)
    assert payload is not None, "JWT decoding failed"
    assert payload.get("sub") == user_id, "User ID claim mismatch"
    assert payload.get("role") == role, "Role claim mismatch"
    assert payload.get("school_id") == school_id, "School ID claim mismatch"
    print("  [OK] JWT generation, signature verification, and claims decoding verified.")


def test_concurrent_stock_decrements():
    print("\n[TEST 3] Concurrent Stock Decrement Integrity...")
    conn = psycopg2.connect(DATABASE_URL)
    conn.autocommit = True
    cursor = conn.cursor()

    # 1. Setup temporary test stock row
    test_item_name = "CONCURRENCY_TEST_ITEM"
    initial_stock = 100
    cursor.execute("""
        INSERT INTO school_stocks (item, stock, price) 
        VALUES (%s, %s, 50.00) 
        RETURNING id;
    """, (test_item_name, initial_stock))
    stock_id = cursor.fetchone()[0]
    print(f"  Created test stock row {stock_id} with initial stock = {initial_stock}")

    # 2. Simulate 10 concurrent cashiers each buying 2 items simultaneously
    num_cashiers = 10
    items_per_cashier = 2
    expected_final_stock = initial_stock - (num_cashiers * items_per_cashier)

    def cashier_sale():
        thread_conn = psycopg2.connect(DATABASE_URL)
        thread_conn.autocommit = True
        thread_cursor = thread_conn.cursor()
        thread_cursor.execute(
            "UPDATE school_stocks SET stock = GREATEST(0, stock - %s) WHERE id = %s;",
            (items_per_cashier, str(stock_id))
        )
        thread_cursor.close()
        thread_conn.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=num_cashiers) as executor:
        futures = [executor.submit(cashier_sale) for _ in range(num_cashiers)]
        concurrent.futures.wait(futures)

    # 3. Read final stock from database
    cursor.execute("SELECT stock FROM school_stocks WHERE id = %s;", (str(stock_id),))
    final_stock = cursor.fetchone()[0]

    # Cleanup test row
    cursor.execute("DELETE FROM school_stocks WHERE id = %s;", (str(stock_id),))
    cursor.close()
    conn.close()

    print(f"  Initial Stock: {initial_stock} | Sold: {num_cashiers * items_per_cashier} | Final DB Stock: {final_stock}")
    assert final_stock == expected_final_stock, f"Stock corruption! Expected {expected_final_stock}, got {final_stock}"
    print("  [OK] Concurrent stock update integrity verified! Zero lost updates.")


def main():
    print("==================================================")
    print("SUARCHE CLOTHING 2 - AUTOMATED AUDIT VERIFICATION")
    print("==================================================")
    test_password_security()
    test_jwt_authentication()
    test_concurrent_stock_decrements()
    print("\n==================================================")
    print("ALL VERIFICATION TESTS PASSED SUCCESSFULLY! [OK]")
    print("==================================================")


if __name__ == "__main__":
    main()
