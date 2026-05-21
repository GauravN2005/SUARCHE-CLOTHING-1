#!/usr/bin/env python3
"""Quick test to verify Supabase connection and add test data"""

from supabase_client import get_supabase

supabase = get_supabase()

# Test 1: Check if schools table exists and has data
try:
    response = supabase.table("schools").select("*").execute()
    print(f"✓ Schools table exists. Current schools: {len(response.data)}")
    for school in response.data:
        print(f"  - {school.get('school_name', 'Unnamed')} (ID: {school.get('id')})")
except Exception as e:
    print(f"✗ Error reading schools: {e}")
    exit(1)

# Test 2: If no schools, add test data
if len(response.data) == 0:
    print("\n→ No schools found. Adding test schools...")
    try:
        test_schools = [
            {
                "school_name": "Shree Saraswati School",
                "address": "Mumbai, India",
                "contact_person": "Mr. Patel",
                "contact_person_number": "9876543210",
                "academic_year": "2024-2025"
            },
            {
                "school_name": "St. Mary's High School",
                "address": "Delhi, India",
                "contact_person": "Ms. Sharma",
                "contact_person_number": "9876543211",
                "academic_year": "2024-2025"
            },
            {
                "school_name": "Riverside International School",
                "address": "Bangalore, India",
                "contact_person": "Mr. Desai",
                "contact_person_number": "9876543212",
                "academic_year": "2024-2025"
            }
        ]
        
        result = supabase.table("schools").insert(test_schools).execute()
        print(f"✓ Added {len(result.data)} test schools")
        for school in result.data:
            print(f"  - {school.get('school_name')} (ID: {school.get('id')})")
    except Exception as e:
        print(f"✗ Error adding test schools: {e}")
        exit(1)

# Test 3: Verify schools can now be fetched
try:
    response = supabase.table("schools").select("*").execute()
    print(f"\n✓ Final verification: {len(response.data)} schools in database")
except Exception as e:
    print(f"✗ Final verification failed: {e}")
    exit(1)

print("\n✓ Supabase connection successful and test data ready!")
