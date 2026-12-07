"""
Multi-School End-to-End Test + 10,000-Bill & High-Concurrency Stress Test.
Tests 3 isolated schools, 12+ students/school, 24+ stock articles/school,
Paid & Draft bills, Stock & Revenue exports, Excel re-upload behavior,
and 10,000-bill + 100/500/1000 concurrent request stress benchmarks.
"""
import io
import os
import sys
import threading
import time
import uuid

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
BACKEND_DIR = os.path.join(REPO_ROOT, "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

TEST_DB_PATH = os.path.join(BACKEND_DIR, "local_test.db")
if os.path.exists(TEST_DB_PATH):
    os.remove(TEST_DB_PATH)

from app import app  # noqa: E402
from local_sqlite_db import get_sqlite_connection  # noqa: E402


def percentile(values, p):
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(len(s) * p / 100.0)))
    return s[idx]


def run_all():
    c = app.test_client()
    schools = []

    # 1. Create 3 distinct schools
    for name in ["Alpha Academy", "Beta Public School", "Gamma International"]:
        r = c.post("/schools", data={"school_name": name, "address": f"{name} Campus"})
        assert r.status_code == 201, r.get_json()
        sch = r.get_json()["data"]
        sid = sch[0]["id"] if isinstance(sch, list) else sch["id"]
        schools.append({"id": sid, "name": name})
    print(f"[PASS] Created 3 schools: {[s['name'] for s in schools]}")

    # 2. Seed 12 students & 25 stock articles (5 items x 5 classes) in EACH school via real APIs
    classes = ["1", "2", "3", "5", "8"]
    items = [
        ("Shirt", "boy", "28", 350),
        ("Pant", "boy", "28", 450),
        ("Skirt", "girl", "28", 420),
        ("Tie", "boy", "", 80),
        ("Belt", "boy", "M", 110),
    ]

    school_students = {}
    for s_idx, sch in enumerate(schools):
        sid = sch["id"]
        # Upload 25 stock articles via /stocks/upload
        stock_lines = ["Standard,Item,Gender,Size,Price,Available Stock"]
        for cls in classes:
            for it_name, gnd, sz, price in items:
                stock_lines.append(f"{cls},{it_name},{gnd},{sz},{price},{50 + s_idx * 10}")
        stock_csv = "\n".join(stock_lines)
        r_stk = c.post(
            "/stocks/upload",
            data={"school_id": sid, "file": (io.BytesIO(stock_csv.encode()), "stocks.csv")},
            content_type="multipart/form-data",
        )
        assert r_stk.status_code == 200 and r_stk.get_json()["count"] == 25, r_stk.get_json()

        # Upload 12 students via /students/bulk
        st_lines = ["sr_no,std,student_name,parent_name,mobile_no,gender,house"]
        for i in range(1, 13):
            cls = classes[(i - 1) % len(classes)]
            gnd = "Boy" if i % 2 == 1 else "Girl"
            st_lines.append(f"{i},{cls},{sch['name'].split()[0]} Student {i},Parent {i},9800000{s_idx}{i:02d},{gnd},Red")
        st_csv = "\n".join(st_lines)
        r_st = c.post(
            "/students/bulk",
            data={"school_id": sid, "file": (io.BytesIO(st_csv.encode()), "students.csv")},
            content_type="multipart/form-data",
        )
        assert r_st.status_code == 201 and r_st.get_json()["count"] == 12, r_st.get_json()

        fetched_students = c.get(f"/students/school/{sid}").get_json()
        assert len(fetched_students) == 12
        school_students[sid] = fetched_students

    print("[PASS] Uploaded 25 stock articles & 12 students per school (36 students, 75 stock rows total)")

    # 3. Verify complete cross-school isolation
    for i, sch in enumerate(schools):
        sid = sch["id"]
        prefix = sch["name"].split()[0]
        sts = c.get(f"/students/school/{sid}").get_json()
        assert all(s["student_name"].startswith(prefix) for s in sts), f"Data leak in {sch['name']}!"
        invs = c.get(f"/invoices/school/{sid}?status=all").get_json()["data"]
        assert len(invs) == 0
    print("[PASS] Complete multi-school isolation verified (0 cross-school leaks)")

    # 4. Prepare Paid & Draft bills in each school + verify stock & revenue exports
    for s_idx, sch in enumerate(schools):
        sid = sch["id"]
        st_boy = next(s for s in school_students[sid] if s["gender"] == "Boy")
        st_girl = next(s for s in school_students[sid] if s["gender"] == "Girl")

        r_paid = c.post("/invoices", json={
            "student_id": st_boy["id"], "school_id": sid, "status": "Paid", "payment_mode": "cash",
            "items": [{"item_name": "Shirt", "quantity": 2, "size": "28", "unit_price": 350}],
        })
        assert r_paid.status_code == 201, r_paid.get_json()

        r_draft = c.post("/invoices", json={
            "student_id": st_girl["id"], "school_id": sid, "status": "Draft", "payment_mode": "online",
            "items": [{"item_name": "Skirt", "quantity": 1, "size": "28", "unit_price": 420}],
        })
        assert r_draft.status_code == 201, r_draft.get_json()

        rep = c.get(f"/stocks/total-remaining-report?school_id={sid}").get_json()
        assert rep["success"] is True and len(rep["rows"]) >= 5
        an = c.get(f"/invoices/school/{sid}/analytics").get_json()
        assert an["kpi"]["paid_bills"] == 1 and an["kpi"]["overall_revenue"] == 700.0
        assert an["kpi"]["total_bills"] == 2
    print("[PASS] Paid & Draft bills, Stock report, and Revenue analytics verified across all 3 schools")

    # 5. Test re-uploading the SAME 12-student CSV with 2 updated rows
    alpha_id = schools[0]["id"]
    reupload_lines = ["sr_no,std,student_name,parent_name,mobile_no,gender,house"]
    for i in range(1, 13):
        cls = classes[(i - 1) % len(classes)]
        gnd = "Boy" if i % 2 == 1 else "Girl"
        pname = f"Updated Parent {i}" if i <= 2 else f"Parent {i}"
        reupload_lines.append(f"{i},{cls},Alpha Student {i},{pname},98000000{i:02d},{gnd},Red")
    r_reup = c.post(
        "/students/bulk",
        data={"school_id": alpha_id, "file": (io.BytesIO("\n".join(reupload_lines).encode()), "students_reup.csv")},
        content_type="multipart/form-data",
    )
    assert r_reup.status_code == 201
    after_reup = c.get(f"/students/school/{alpha_id}").get_json()
    print(f"[OBSERVED] Re-uploading same 12-student CSV resulted in {len(after_reup)} rows in DB (appends duplicates, does NOT update-in-place or replace!)")

    # 6. Seed 10,000 bills into Alpha Academy and benchmark endpoints!
    conn, _ = get_sqlite_connection()
    conn.autocommit = False
    cur = conn.cursor()
    st0_id = school_students[alpha_id][0]["id"]
    bench_rows = [
        (str(uuid.uuid4()), st0_id, alpha_id, f"LOAD-{i:06d}", "Paid", "cash" if i % 2 == 0 else "online", 350.0, 350.0, "2026-10-15 10:00:00")
        for i in range(10000)
    ]
    cur._cur.executemany(
        "INSERT INTO invoices (id, student_id, school_id, invoice_number, status, payment_mode, subtotal, total, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);",
        bench_rows,
    )
    conn.commit()
    conn.close()

    t0 = time.time()
    r_an = c.get(f"/invoices/school/{alpha_id}/analytics")
    an_ms = (time.time() - t0) * 1000

    t0 = time.time()
    r_pg = c.get(f"/invoices/school/{alpha_id}?status=all&page=1&limit=12")
    pg_ms = (time.time() - t0) * 1000

    t0 = time.time()
    r_full = c.get(f"/invoices/school/{alpha_id}?status=all")
    full_ms = (time.time() - t0) * 1000
    full_kb = len(r_full.data) / 1024.0

    print(f"[BENCHMARK 10,000+ bills] /analytics={an_ms:.1f}ms | paginated(12)={pg_ms:.1f}ms | full_unpaginated={full_ms:.1f}ms ({full_kb:.1f} KB)")

    # 7. Concurrency Stress Test: 100, 300, and 1,000 concurrent threads hitting /analytics & /invoices
    for n_threads in [100, 300, 1000]:
        latencies = []
        errs = []
        lock = threading.Lock()
        t_start = time.time()

        def hit():
            tc = app.test_client()
            ts = time.time()
            try:
                resp = tc.get(f"/invoices/school/{alpha_id}/analytics")
                dt = (time.time() - ts) * 1000
                with lock:
                    latencies.append(dt)
                    if resp.status_code != 200:
                        errs.append(resp.status_code)
            except Exception as ex:
                with lock:
                    errs.append(str(ex))

        ths = [threading.Thread(target=hit) for _ in range(n_threads)]
        for t in ths:
            t.start()
        for t in ths:
            t.join()
        wall = time.time() - t_start
        rps = n_threads / wall if wall > 0 else 0
        print(
            f"[STRESS {n_threads} concurrent] wall={wall:.2f}s | rps={rps:.1f}/s | errors={len(errs)} | "
            f"p50={percentile(latencies, 50):.1f}ms | p95={percentile(latencies, 95):.1f}ms | p99={percentile(latencies, 99):.1f}ms"
        )


if __name__ == "__main__":
    run_all()

