# -*- coding: utf-8 -*-
"""
BOSS直聘 浏览器采集（深圳 · AI Agent）
- 全程使用 patchright 驱动真实 Chrome，并禁用 QUIC
- 直接截获页面自身的 joblist / detail 接口响应，避免风控
- 需要人工扫码登录一次

用法：python boss_browser_crawler.py
"""
import argparse
import json
import random
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

sys.stdout.reconfigure(encoding="utf-8")

from patchright.sync_api import sync_playwright, TimeoutError as PWTimeout

from boss_spider import (
    CITY_CODES,
    DATA_DIR,
    DEFAULT_KEYWORDS,
    build_excel,
    build_report,
    enrich,
    log,
    save_raw,
)

BASE = Path(__file__).resolve().parent
LOGIN_URL = "https://login.zhipin.com/?ka=header-login"
CHROME_ARGS = ["--disable-quic", "--no-first-run", "--no-default-browser-check", "--start-maximized"]


def body_text(page, limit=1200):
    try:
        return (page.inner_text("body") or "")[:limit]
    except Exception:
        return ""


def is_logged_out(page):
    try:
        loc = page.get_by_text("登录/注册")
        return loc.count() > 0 and loc.first.is_visible()
    except Exception:
        return True


def ensure_login(page, timeout=600):
    page.goto("https://www.zhipin.com/", wait_until="domcontentloaded", timeout=60000)
    time.sleep(3)
    txt = body_text(page)
    if not is_logged_out(page) and ("消息" in txt or "简历" in txt):
        log("已登录，直接开始采集")
        return True

    page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
    page.bring_to_front()
    time.sleep(2)
    log(">>> 请在弹出的 Chrome 窗口中扫码登录 BOSS直聘（二维码若过期会自动刷新）")
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(3)
        try:
            txt = body_text(page)
            if "安全验证" in txt:
                log("出现安全验证，请手动完成")
            if not is_logged_out(page) and ("消息" in txt or "简历" in txt):
                log("登录成功")
                time.sleep(2)
                return True
        except Exception:
            continue
    return False


def setup_capture(page):
    state = {"list": [], "detail": []}

    def on_response(resp):
        u = resp.url
        try:
            if "search/joblist.json" in u:
                state["list"].append(resp.json())
            elif "job/detail.json" in u:
                state["detail"].append(resp.json())
        except Exception:
            pass

    page.on("response", on_response)
    return state


def wait_cards(page, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        n = page.evaluate(
            "document.querySelectorAll('div.job-card-wrap, li.job-card-wrapper').length"
        )
        if n:
            return n
        time.sleep(1)
    return 0


def collect_keyword(page, state, kw, city_code, target=45):
    url = f"https://www.zhipin.com/web/geek/jobs?query={quote(kw)}&city={city_code}"
    state["list"].clear()
    page.goto(url, wait_until="domcontentloaded", timeout=45000)
    if "安全验证" in body_text(page):
        log("搜索页出现安全验证，请在浏览器中完成")
        time.sleep(20)
    wait_cards(page)
    time.sleep(2)

    seen = set()
    jobs = []
    stagnant = 0
    for step in range(12):
        new = 0
        for data in state["list"]:
            for item in ((data.get("zpData") or {}).get("jobList") or []):
                key = item.get("encryptJobId")
                if key and key not in seen:
                    seen.add(key)
                    jobs.append(item)
                    new += 1
        state["list"].clear()
        if len(jobs) >= target or stagnant >= 3:
            break
        stagnant = stagnant + 1 if new == 0 else 0

        # 尝试“加载更多”按钮，再滚动列表容器
        clicked = False
        for sel in ("button:has-text('加载更多')", "text=加载更多", "text=查看更多"):
            loc = page.locator(sel)
            if loc.count() and loc.first.is_visible():
                try:
                    loc.first.click()
                    clicked = True
                    break
                except Exception:
                    pass
        page.evaluate("""() => {
            Array.from(document.querySelectorAll('div,ul'))
                .filter(e => e.scrollHeight > e.clientHeight + 200 && e.clientHeight > 200)
                .forEach(e => { e.scrollTop = e.scrollHeight; });
            window.scrollTo(0, document.body.scrollHeight);
        }""")
        time.sleep(2.5 if clicked else 2.0)

    log(f"[{kw}] 列表采集 {len(jobs)} 条")
    return jobs


def normalize(item, kw):
    area = "·".join([x for x in (item.get("areaDistrict"), item.get("businessDistrict")) if x])
    return {
        "jobId": item.get("encryptJobId") or item.get("securityId"),
        "title": item.get("jobName") or "",
        "salary": item.get("salaryDesc") or "",
        "company": item.get("brandName") or "",
        "industry": item.get("brandIndustry") or "",
        "companySize": item.get("brandScaleName") or "",
        "stage": item.get("brandStageName") or "",
        "city": item.get("cityName") or "",
        "area": area,
        "experience": item.get("jobExperience") or "",
        "degree": item.get("jobDegree") or "",
        "skills": "、".join(item.get("skills") or []),
        "welfare": "、".join(item.get("welfareList") or []),
        "hrName": item.get("bossName") or "",
        "hrTitle": item.get("bossTitle") or "",
        "url": f"https://www.zhipin.com/job_detail/{item.get('encryptJobId')}.html",
        "securityId": item.get("securityId") or "",
        "description": "",
        "address": "",
        "keywordList": [kw],
        "crawlTime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def fetch_detail(page, state, job):
    state["detail"].clear()
    try:
        page.goto(job["url"], wait_until="domcontentloaded", timeout=45000)
    except Exception:
        return job
    time.sleep(random.uniform(1.5, 2.5))
    if "安全验证" in body_text(page):
        log("详情页出现安全验证，等待 15s")
        time.sleep(15)

    if state["detail"]:
        d = state["detail"][0]
        zp = d.get("zpData") or {}
        ji = zp.get("jobInfo") or {}
        bi = zp.get("brandComInfo") or {}
        boss = zp.get("bossInfo") or {}
        job["salary"] = ji.get("salaryDesc") or job["salary"]
        job["experience"] = ji.get("experienceName") or job["experience"]
        job["degree"] = ji.get("degreeName") or job["degree"]
        job["description"] = (ji.get("postDescription") or "").strip()
        job["address"] = ji.get("address") or job["address"]
        job["industry"] = bi.get("industryName") or job["industry"]
        job["companySize"] = bi.get("scaleName") or job["companySize"]
        job["stage"] = bi.get("stageName") or job["stage"]
        job["hrName"] = boss.get("name") or job["hrName"]
        job["hrTitle"] = boss.get("title") or job["hrTitle"]
        extra = ji.get("skills") or []
        if extra:
            job["skills"] = "、".join(dict.fromkeys(
                [s for s in (job.get("skills") or "").split("、") if s] + list(extra)
            ))
    else:
        # DOM 兜底
        try:
            banner = page.inner_text(".job-banner")
        except Exception:
            banner = ""
        if not job["salary"]:
            m = re.search(r"\d+(?:\.\d+)?-\d+(?:\.\d+)?K(?:·\d+薪)?", banner)
            if m:
                job["salary"] = m.group(0)
        if not job["description"]:
            try:
                job["description"] = "\n".join(page.locator(".job-sec-text").all_inner_texts()).strip()
            except Exception:
                pass
    return job


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", default="shenzhen", choices=list(CITY_CODES))
    ap.add_argument("--keywords", default=",".join(DEFAULT_KEYWORDS))
    ap.add_argument("--pages", type=int, default=3, help="每个关键词目标页数（每页约15条）")
    ap.add_argument("--max-details", type=int, default=120)
    ap.add_argument("--no-details", action="store_true")
    ap.add_argument("--tag", default="Agent岗位", help="用于输出文件名")
    ap.add_argument("--topic", default="AI Agent 相关岗位", help="用于报告标题")
    ap.add_argument("--title-filter", default="", help="只保留标题匹配该正则的岗位")
    args = ap.parse_args()

    city_code = CITY_CODES[args.city]
    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    target = max(args.pages, 1) * 15

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(BASE / "chrome_profile"),
            channel="chrome",
            headless=False,
            no_viewport=True,
            locale="zh-CN",
            args=CHROME_ARGS,
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        state = setup_capture(page)

        if not ensure_login(page):
            log("未登录，退出")
            ctx.close()
            return

        raw = []
        for kw in keywords:
            log(f"===== 关键词：{kw} =====")
            items = collect_keyword(page, state, kw, city_code, target)
            raw.extend(normalize(x, kw) for x in items)
            save_raw(raw)

        merged = {}
        for j in raw:
            key = j["jobId"]
            if key in merged:
                for k in j["keywordList"]:
                    if k not in merged[key]["keywordList"]:
                        merged[key]["keywordList"].append(k)
            else:
                merged[key] = j
        jobs = list(merged.values())
        log(f"去重后 {len(jobs)} 条")

        if args.title_filter:
            pat = re.compile(args.title_filter)
            before = len(jobs)
            jobs = [j for j in jobs if pat.search(j.get("title") or "")]
            log(f"标题过滤 {args.title_filter}：{before} -> {len(jobs)} 条")

        if not args.no_details:
            log(f"抓取详情（最多 {args.max_details} 条）")
            for i, j in enumerate(jobs[: args.max_details], 1):
                fetch_detail(page, state, j)
                if i % 10 == 0:
                    log(f"详情进度 {i}/{min(len(jobs), args.max_details)}")
                    save_raw(jobs)
                time.sleep(random.uniform(1.0, 2.0))

        for j in jobs:
            enrich(j)
        save_raw(jobs)

        xlsx = DATA_DIR / f"BOSS_{args.city}_{args.tag}_{datetime.now().strftime('%Y%m%d')}.xlsx"
        build_excel(jobs, xlsx)
        report = DATA_DIR / f"BOSS_{args.city}_{args.tag}分析报告_{datetime.now().strftime('%Y%m%d')}.md"
        build_report(jobs, report, topic=args.topic)
        log(f"完成：{len(jobs)} 条岗位")
        log(f"Excel：{xlsx}")
        log(f"报告：{report}")
        ctx.close()


if __name__ == "__main__":
    main()
