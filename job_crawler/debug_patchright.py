# -*- coding: utf-8 -*-
"""诊断4：用 patchright（反检测版 Playwright）测试 BOSS 登录页是否稳定"""
import sys, time
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
from patchright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent
URL = "https://login.zhipin.com/?ka=header-login"

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        user_data_dir=str(BASE / "chrome_profile"),
        channel="chrome", headless=False, no_viewport=True, locale="zh-CN",
        args=["--no-first-run", "--start-maximized"],
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.on("framenavigated", lambda f: print("NAV:", f.url, flush=True) if f == page.main_frame else None)
    try:
        page.goto(URL, wait_until="commit", timeout=45000)
    except Exception as e:
        print("GOTO_ERR:", str(e)[:200], flush=True)
    for i in range(8):
        time.sleep(2)
        try:
            print(f"[{i}] url={page.url} title={page.title()!r}", flush=True)
        except Exception as e:
            print(f"[{i}] ERR {type(e).__name__}", flush=True)
    try:
        body = page.evaluate("(document.body && document.body.innerText || '').slice(0,300)")
        print("BODY:", repr(body), flush=True)
        page.screenshot(path=str(BASE / "debug_login_pr.png"))
        print("SCREENSHOT_OK", flush=True)
    except Exception as e:
        print("EVAL_ERR:", str(e)[:150], flush=True)
    time.sleep(2)
    ctx.close()
