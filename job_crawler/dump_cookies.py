# -*- coding: utf-8 -*-
"""从 Chrome 配置中读取已登录 Cookie，供 requests 复用"""
import json, sys
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
from patchright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        user_data_dir=str(BASE / "chrome_profile"),
        channel="chrome", headless=True, no_viewport=True, locale="zh-CN",
        args=["--no-first-run"],
    )
    cookies = ctx.cookies("https://www.zhipin.com")
    ctx.close()

data = {c["name"]: c["value"] for c in cookies}
with open(BASE / "data" / "cookies.json", "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
print("COOKIE_NAMES:", sorted(data))
print("HAS_WT2:", "wt2" in data)
print("HAS_STOKEN:", "__zp_stoken__" in data)
print("STOKEN_LEN:", len(data.get("__zp_stoken__", "")))
print("WT2_LEN:", len(data.get("wt2", "")))
