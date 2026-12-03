# -*- coding: utf-8 -*-
"""诊断7：禁用 QUIC 后打开搜索页并检查岗位卡片"""
import sys, time, json
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
from patchright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent
URL = "https://www.zhipin.com/web/geek/jobs?query=Agent%E5%B7%A5%E7%A8%8B%E5%B8%88&city=101280600"

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        user_data_dir=str(BASE / "chrome_profile"),
        channel="chrome", headless=False, no_viewport=True, locale="zh-CN",
        args=["--disable-quic", "--no-first-run", "--start-maximized"],
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=45000)
    except Exception as e:
        print("GOTO_ERR:", str(e)[:160], flush=True)
    time.sleep(6)
    try:
        data = page.evaluate("""() => ({
            url: location.href,
            title: document.title,
            cards: document.querySelectorAll('li.job-card-wrapper').length,
            body: (document.body && document.body.innerText || '').slice(0, 300)
        })""")
        print(json.dumps(data, ensure_ascii=False, indent=2), flush=True)
    except Exception as e:
        print("EVAL_ERR:", str(e)[:160], flush=True)
    cookies = ctx.cookies("https://www.zhipin.com")
    print("COOKIE_NAMES:", sorted(c["name"] for c in cookies), flush=True)
    ctx.close()
