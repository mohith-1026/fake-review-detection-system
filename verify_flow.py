import sqlite3
import time
import uuid

import requests

base = "http://127.0.0.1:5000"
username = "verify_" + str(uuid.uuid4()).split("-")[0]
password = "testpass123"
s = requests.Session()

reg = s.post(base + "/register", data={"username": username, "password": password}, allow_redirects=False)
print("register_status", reg.status_code)
login = s.post(base + "/login", data={"username": username, "password": password}, allow_redirects=False)
print("login_status", login.status_code)

analyze = s.post(base + "/analyze", json={"url": "https://www.example.com"}, allow_redirects=False)
print("analyze_status", analyze.status_code)
payload = analyze.json()
print("analyze_body", payload)
job_id = payload.get("job_id")

status = None
for _ in range(40):
    time.sleep(0.4)
    job = s.get(base + f"/jobs/{job_id}").json()
    status = job.get("status")
    if status in ("succeeded", "failed"):
        print("job_status", status)
        print("product", (job.get("result") or {}).get("product_name"))
        break

conn = sqlite3.connect("reviews.db")
try:
    row = conn.execute("SELECT COUNT(*) FROM reports WHERE url = ?", ("https://www.example.com",)).fetchone()
    print("report_count", row[0])
finally:
    conn.close()
