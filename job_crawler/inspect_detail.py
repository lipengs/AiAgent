# -*- coding: utf-8 -*-
import json, sys
from pathlib import Path
from urllib.parse import quote
import requests
sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
cookies = json.load(open(BASE / "data" / "cookies.json", encoding="utf-8"))
cookie_hdr = "; ".join(f"{k}={v}" for k, v in cookies.items())
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
kw = "Agent工程师"
r = requests.get(f"https://www.zhipin.com/wapi/zpgeek/search/joblist.json?scene=1&query={quote(kw)}&city=101280600&page=1&pageSize=30",
    headers={"User-Agent": UA, "Referer": f"https://www.zhipin.com/web/geek/jobs?query={quote(kw)}&city=101280600", "Cookie": cookie_hdr}, timeout=20)
job = r.json()["zpData"]["jobList"][0]
d = requests.get(f"https://www.zhipin.com/wapi/zpgeek/job/detail.json?securityId={quote(job['securityId'])}",
    headers={"User-Agent": UA, "Referer": f"https://www.zhipin.com/job_detail/{job['encryptJobId']}.html", "Cookie": cookie_hdr}, timeout=20).json()
zp = d["zpData"]
print("JOBINFO KEYS:", sorted(zp.get("jobInfo", {}).keys()))
ji = zp.get("jobInfo", {})
for k in ("jobName", "salaryDesc", "jobExperience", "jobDegree", "postDescription", "skills", "jobLabels", "locationName", "address", "cityName", "areaDistrict", "businessDistrict"):
    v = ji.get(k)
    if isinstance(v, str):
        v = v[:80]
    print(f"  {k}: {v}")
print("BRAND KEYS:", sorted(zp.get("brandComInfo", {}).keys()))
bi = zp.get("brandComInfo", {})
for k in ("brandName", "brandIndustry", "brandScaleName", "brandStageName"):
    print(f"  {k}: {bi.get(k)}")
print("BOSS KEYS:", sorted((zp.get("bossInfo") or {}).keys())[:30])
