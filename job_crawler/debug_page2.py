# -*- coding: utf-8 -*-
"""诊断2：观察 BOSS 页面跳转链，判断是否被重定向到安全验证/登录"""
import sys, time
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent
URL = "https://www.zhipin.com/web/geek/jobs?query=Agent%E5%B7%A5%E7%A8%8B%E5%B8%88&city=101280600"

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        user_data_dir=str(BASE / "chrome_profile"),
        channel="chrome", headless=False, no_viewport=True, locale="zh-CN",
        args=["--disable-blink-features=AutomationControlled", "--no-first-run", "--start-maximized"],
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.on("framenavigated", lambda f: print("NAV:", f.url, flush=True) if f == page.main_frame else None)

    try:
        page.goto(URL, wait_until="commit", timeout=45000)
    except Exception as e:
        print("GOTO_ERR:", str(e)[:200], flush=True)

    for i in range(12):
        time.sleep(2)
        try:
            url = page.url
            title = page.title()
            cards = page.evaluate("document.querySelectorAll('li.job-card-wrapper').length")
            body = page.evaluate("(document.body && document.body.innerText || '').slice(0,200)")
            print(f"[{i}] url={url} title={title!r} cards={cards} body={body!r}", flush=True)
        except Exception as e:
            print(f"[{i}] EVAL_ERR {type(e).__name__}: {str(e)[:120]}", flush=True)

    try:
        page.screenshot(path=str(BASE / "debug.png"))
        print("SCREENSHOT_OK", flush=True)
    except Exception as e:
        print("SHOT_ERR:", str(e)[:150], flush=True)
    time.sleep(3)
    ctx.close()
