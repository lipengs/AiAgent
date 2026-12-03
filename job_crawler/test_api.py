# -*- coding: utf-8 -*-
"""测试 BOSS 搜索接口（复用登录 Cookie）"""
import json, sys
from pathlib import Path
from urllib.parse import quote
import requests

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
cookies = json.load(open(BASE / "data" / "cookies.json", encoding="utf-8"))
cookie_hdr = "; ".join(f"{k}={v}" for k, v in cookies.items())

kw = "Agent工程师"
url = f"https://www.zhipin.com/wapi/zpgeek/search/joblist.json?scene=1&query={quote(kw)}&city=101280600&page=1&pageSize=30"
headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Referer": f"https://www.zhipin.com/web/geek/jobs?query={quote(kw)}&city=101280600",
    "Accept": "application/json, text/plain, */*",
    "Cookie": cookie_hdr,
}
r = requests.get(url, headers=headers, timeout=20)
print("STATUS:", r.status_code)
print("LEN:", len(r.text))
print(r.text[:600])
try:
    d = r.json()
    print("CODE:", d.get("code"), "MSG:", d.get("message"))
    jl = (d.get("zpData") or {}).get("jobList") or []
    print("JOBS:", len(jl))
    if jl:
        print("SAMPLE KEYS:", sorted(jl[0].keys()))
        print("SAMPLE:", json.dumps(jl[0], ensure_ascii=False)[:800])
except Exception as e:
    print("JSON_ERR:", e)
