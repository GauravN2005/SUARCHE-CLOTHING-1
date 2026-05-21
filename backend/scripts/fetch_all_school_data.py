import requests, json
BASE = 'http://127.0.0.1:5000'

r = requests.get(f'{BASE}/schools')
if not r.ok:
    print('Failed to fetch schools', r.status_code, r.text)
    raise SystemExit(1)

schools = r.json().get('data') or []
print('Total schools:', len(schools))
for s in schools:
    sid = s.get('id')
    name = s.get('school_name')
    print('\n=== School:', name, '(', sid, ') ===')
    print(json.dumps(s, indent=2))

    # Catalog
    try:
        cat = requests.get(f'{BASE}/uniform-catalog/{sid}')
        print('\n-- Catalog --')
        print(json.dumps(cat.json(), indent=2))
    except Exception as e:
        print('Catalog fetch error:', str(e))

    # Students
    try:
        studs = requests.get(f'{BASE}/students/school/{sid}')
        print('\n-- Students --')
        print(json.dumps(studs.json(), indent=2))
    except Exception as e:
        print('Students fetch error:', str(e))

    # Invoices
    try:
        inv = requests.get(f'{BASE}/invoices/school/{sid}')
        print('\n-- Invoices --')
        print(json.dumps(inv.json(), indent=2))
    except Exception as e:
        print('Invoices fetch error:', str(e))
