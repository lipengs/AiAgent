# -*- coding: utf-8 -*-
"""临时诊断脚本：检查 BOSS 搜索页在 Playwright 中的实际状态"""
import sys, time, json
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

BASE = Path(__file__).resolve().parent
URL = "https://www.zhipin.com/web/geek/jobs?query=Agent%E5%B7%A5%E7%A8%8B%E5%B8%88&city=101280600"

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        user_data_dir=str(BASE / "chrome_profile"),
        channel="chrome", headless=False, no_viewport=True, locale="zh-CN",
        args=["--disable-blink-features=AutomationControlled", "--no-first-run", "--start-maximized"],
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=45000)
    except Exception as e:
        print("GOTO_ERR:", type(e).__name__, str(e)[:300])
    time.sleep(6)
    info = page.evaluate("""() => ({
        url: location.href,
        title: document.title,
        cards: document.querySelectorAll('li.job-card-wrapper').length,
        loginSelectors: ['.sign-form','.login-form','.boss-login-dialog','.login-dialog'].map(s => document.querySelectorAll(s).length),
        body: (document.body && document.body.innerText || '').slice(0, 500)
    })""")
    print(json.dumps(info, ensure_ascii=False, indent=2))
    try:
        page.screenshot(path=str(BASE / "debug.png"), full_page=False)
        print("SCREENSHOT_OK")
    except Exception as e:
        print("SHOT_ERR:", e)
    time.sleep(2)
    ctx.close()
