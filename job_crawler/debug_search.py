# -*- coding: utf-8 -*-
"""诊断5：先访问首页再进入搜索页，检查连接是否被重置"""
import sys, time
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
from patchright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent
SEARCH = "https://www.zhipin.com/web/geek/jobs?query=Agent%E5%B7%A5%E7%A8%8B%E5%B8%88&city=101280600"

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        user_data_dir=str(BASE / "chrome_profile"),
        channel="chrome", headless=False, no_viewport=True, locale="zh-CN",
        args=["--no-first-run", "--start-maximized"],
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.on("response", lambda r: print("RESP", r.status, r.url[:110], flush=True) if r.request.resource_type == "document" else None)

    for label, url in (("HOME", "https://www.zhipin.com/"), ("SEARCH", SEARCH)):
        try:
            page.goto(url, wait_until="commit", timeout=45000)
            print(f"{label} GOTO OK", flush=True)
        except Exception as e:
            print(f"{label} GOTO_ERR: {str(e)[:180]}", flush=True)
        time.sleep(5)
        try:
            cards = page.evaluate("document.querySelectorAll('li.job-card-wrapper').length")
            print(f"{label} url={page.url} title={page.title()!r} cards={cards}", flush=True)
        except Exception as e:
            print(f"{label} EVAL_ERR: {str(e)[:120]}", flush=True)

    try:
        body = page.evaluate("(document.body && document.body.innerText || '').slice(0,400)")
        print("BODY:", repr(body), flush=True)
        page.screenshot(path=str(BASE / "debug_search.png"))
        print("SHOT_OK", flush=True)
    except Exception as e:
        print("BODY_ERR:", str(e)[:120], flush=True)
    time.sleep(2)
    ctx.close()
