import requests, json
BASE = 'http://127.0.0.1:5000'
payload = {
    'school_name': 'Shree Saraswati School',
    'address': '123 Example Rd',
    'contact_person': 'Admin',
    'contact_person_number': '9999999999',
    'academic_year': '2025-2026'
}
r = requests.post(f'{BASE}/schools', json=payload)
print('Status:', r.status_code)
try:
    print(json.dumps(r.json(), indent=2))
except Exception:
    print('Non-JSON response')
