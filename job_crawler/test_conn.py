# -*- coding: utf-8 -*-
"""诊断6：测试不同浏览器/参数能否打开 BOSS"""
import sys, time
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
from patchright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent
URL = "https://www.zhipin.com/"

cases = [
    ("chrome+noquic", "chrome", ["--disable-quic", "--no-first-run"]),
    ("edge", "msedge", ["--no-first-run"]),
]
with sync_playwright() as p:
    for name, channel, extra in cases:
        try:
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=str(BASE / f"profile_{name.split('+')[0]}"),
                channel=channel, headless=False, no_viewport=True, locale="zh-CN",
                args=extra + ["--start-maximized"],
            )
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            try:
                page.goto(URL, wait_until="commit", timeout=30000)
                time.sleep(4)
                print(f"{name}: url={page.url} title={page.title()!r} cards={page.evaluate('document.querySelectorAll(\"li.job-card-wrapper\").length')}", flush=True)
            except Exception as e:
                print(f"{name}: ERR {str(e)[:160]}", flush=True)
            ctx.close()
        except Exception as e:
            print(f"{name}: LAUNCH_ERR {str(e)[:160]}", flush=True)
