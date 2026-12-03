# -*- coding: utf-8 -*-
"""探测风控状态：PC / 移动端接口是否可用"""
import json, sys
from pathlib import Path
from urllib.parse import quote
import requests
sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
cookies = json.load(open(BASE / "data" / "cookies.json", encoding="utf-8"))
cookie_hdr = "; ".join(f"{k}={v}" for k, v in cookies.items())
PC_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
M_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"

tests = [
    ("PC 列表", f"https://www.zhipin.com/wapi/zpgeek/search/joblist.json?scene=1&query={quote('Agent工程师')}&city=101280600&page=1&pageSize=30", "https://www.zhipin.com/web/geek/jobs?query=Agent", PC_UA),
    ("移动端列表", f"https://m.zhipin.com/wapi/zpgeek/mobile/search/joblist.json?query={quote('Agent工程师')}&city=101280600&page=1&pageSize=30", "https://m.zhipin.com/", M_UA),
    ("移动端搜索", f"https://m.zhipin.com/wapi/zpgeek/search/joblist.json?scene=1&query={quote('Agent工程师')}&city=101280600&page=1&pageSize=30", "https://m.zhipin.com/", M_UA),
]
for name, url, ref, ua in tests:
    try:
        r = requests.get(url, headers={"User-Agent": ua, "Referer": ref, "Cookie": cookie_hdr}, timeout=20)
        print(f"{name}: status={r.status_code} len={len(r.text)}")
        print("   ", r.text[:180].replace("\n", " "))
    except Exception as e:
        print(f"{name}: ERR {str(e)[:100]}")
