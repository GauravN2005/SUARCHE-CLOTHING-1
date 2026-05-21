import requests, json, os
BASE='http://127.0.0.1:5000'
outdir='..\\backend_data'
os.makedirs(outdir, exist_ok=True)

r = requests.get(f'{BASE}/schools')
if not r.ok:
    print('Failed to fetch schools', r.status_code)
    raise SystemExit(1)
schools = r.json().get('data') or []
open(os.path.join(outdir,'schools.json'),'w',encoding='utf-8').write(json.dumps(schools,indent=2))
print('Saved schools.json')
for s in schools:
    sid=s.get('id')
    name=s.get('school_name')
    print('Fetching for', name)
    cat=requests.get(f'{BASE}/uniform-catalog/{sid}'); open(os.path.join(outdir,f'{sid}_catalog.json'),'w',encoding='utf-8').write(json.dumps(cat.json(),indent=2))
    studs=requests.get(f'{BASE}/students/school/{sid}'); open(os.path.join(outdir,f'{sid}_students.json'),'w',encoding='utf-8').write(json.dumps(studs.json(),indent=2))
    inv=requests.get(f'{BASE}/invoices/school/{sid}'); open(os.path.join(outdir,f'{sid}_invoices.json'),'w',encoding='utf-8').write(json.dumps(inv.json(),indent=2))
    print('Saved files for', sid)
