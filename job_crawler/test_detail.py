# -*- coding: utf-8 -*-
"""测试 BOSS 职位详情接口"""
import json, sys
from pathlib import Path
from urllib.parse import quote
import requests

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
cookies = json.load(open(BASE / "data" / "cookies.json", encoding="utf-8"))
cookie_hdr = "; ".join(f"{k}={v}" for k, v in cookies.items())
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

# 先取一条列表数据
kw = "Agent工程师"
list_url = f"https://www.zhipin.com/wapi/zpgeek/search/joblist.json?scene=1&query={quote(kw)}&city=101280600&page=1&pageSize=30"
r = requests.get(list_url, headers={
    "User-Agent": UA,
    "Referer": f"https://www.zhipin.com/web/geek/jobs?query={quote(kw)}&city=101280600",
    "Cookie": cookie_hdr,
}, timeout=20)
job = r.json()["zpData"]["jobList"][0]
sid = job["securityId"]
print("JOB:", job["jobName"], job["encryptJobId"])
print("SKILLS:", job.get("skills"), "LABELS:", job.get("jobLabels"))

for api in (
    f"https://www.zhipin.com/wapi/zpgeek/job/detail.json?securityId={quote(sid)}",
    f"https://www.zhipin.com/wapi/zpgeek/job/card.json?securityId={quote(sid)}",
):
    try:
        rr = requests.get(api, headers={
            "User-Agent": UA,
            "Referer": f"https://www.zhipin.com/job_detail/{job['encryptJobId']}.html",
            "Accept": "application/json, text/plain, */*",
            "Cookie": cookie_hdr,
        }, timeout=20)
        print("\nAPI:", api.split("/wapi/")[-1][:50], "STATUS:", rr.status_code, "LEN:", len(rr.text))
        d = rr.json()
        print("CODE:", d.get("code"), "MSG:", d.get("message"))
        zp = d.get("zpData") or {}
        print("TOP KEYS:", list(zp.keys())[:20])
        print("SNIPPET:", json.dumps(zp, ensure_ascii=False)[:700])
    except Exception as e:
        print("ERR:", e)
