import requests, json

BASE = 'http://127.0.0.1:5000'

r = requests.get(f'{BASE}/schools')
schools = r.json().get('data') if r.ok else []
print('Total schools:', len(schools))
print('--- Schools ---')
print(json.dumps(schools, indent=2))

# Try to find Shree Saraswati
match = None
for s in schools:
    name = s.get('school_name','').lower()
    if 'shree' in name or 'saraswati' in name:
        match = s
        break

if not match:
    print('\nNo school matching "Shree" or "Saraswati" found.')
else:
    sid = match.get('id')
    print('\nFound school:', json.dumps(match, indent=2))
    # Fetch catalog
    cat = requests.get(f'{BASE}/uniform-catalog/{sid}')
    print('\n--- Catalog ---')
    print(json.dumps(cat.json(), indent=2))
    # Fetch students
    studs = requests.get(f'{BASE}/students/school/{sid}')
    print('\n--- Students ---')
    try:
        print(json.dumps(studs.json(), indent=2))
    except Exception:
        print('Failed to parse students response')
    # Fetch invoices
    inv = requests.get(f'{BASE}/invoices/school/{sid}')
    print('\n--- Invoices ---')
    try:
        print(json.dumps(inv.json(), indent=2))
    except Exception:
        print('Failed to parse invoices response')
