# -*- coding: utf-8 -*-
"""
BOSS直聘 岗位采集（深圳 · AI Agent 方向）

数据来源：BOSS直聘官方 Web 接口（复用已登录 Cookie）
前置条件：data/cookies.json 存在且有效（由 dump_cookies.py 从已登录的 Chrome 配置导出）

用法：
    python boss_spider.py                  # 抓列表 + 职位描述 + 生成 Excel/报告
    python boss_spider.py --no-details     # 只抓列表
    python boss_spider.py --pages 5        # 每个关键词翻 5 页
    python boss_spider.py --city beijing   # 切换城市
"""
import argparse
import json
import random
import re
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import requests

sys.stdout.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parent
DATA_DIR = BASE / "data"
DATA_DIR.mkdir(exist_ok=True)

CITY_CODES = {
    "shenzhen": "101280600",
    "beijing": "101010100",
    "shanghai": "101020100",
    "hangzhou": "101210100",
    "guangzhou": "101280100",
    "chengdu": "101270100",
}

DEFAULT_KEYWORDS = [
    "Agent工程师",
    "AI Agent开发",
    "AI应用开发",
    "大模型应用工程师",
    "LLM应用开发",
]

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

SKILL_PATTERNS = [
    ("LangChain", r"langchain"),
    ("LangGraph", r"langgraph"),
    ("LlamaIndex", r"llamaindex|llama[- ]?index"),
    ("RAG/检索增强", r"\brag\b|检索增强|知识库检索"),
    ("向量数据库", r"向量数据库|milvus|faiss|pinecone|chroma|pgvector|weaviate|qdrant"),
    ("MCP", r"\bmcp\b|model context protocol"),
    ("Function Calling", r"function[ -]?calling|工具调用"),
    ("多智能体", r"多智能体|multi[- ]?agent|multiagent|智能体协作"),
    ("Prompt工程", r"prompt\s*(工程|优化|设计)|提示词"),
    ("大模型微调", r"微调|fine[- ]?tun|lora|sft"),
    ("模型部署/推理", r"vllm|tensorrt|推理加速|模型部署|ollama"),
    ("Dify/Coze", r"dify|coze|扣子|n8n"),
    ("Python", r"python"),
    ("Java", r"\bjava\b"),
    ("Go", r"\bgolang\b|\bgo语言\b"),
    ("TypeScript/Node", r"typescript|\bnode\.?js\b"),
    ("FastAPI/Flask", r"fastapi|flask"),
    ("Docker/K8s", r"docker|kubernetes|\bk8s\b"),
    ("知识图谱", r"知识图谱|neo4j"),
    ("NLP", r"\bnlp\b|自然语言处理"),
    ("强化学习", r"强化学习|reinforcement learning"),
    ("数据分析/SQL", r"\bsql\b|数据分析"),
    ("Agent框架", r"autogen|crewai|semantic kernel|agent框架|智能体框架"),
    ("具身/机器人", r"具身|机器人|embodied"),
    ("语音/多模态", r"多模态|语音识别|asr|tts"),
    ("WMS 仓储系统", r"\bwms\b|仓储管理|仓库管理"),
    ("TMS 运输系统", r"\btms\b|运输管理|物流管理"),
    ("OMS/订单履约", r"\boms\b|订单管理|订单履约"),
    ("ERP/SAP", r"\berp\b|\bsap\b"),
    ("SRM/采购", r"\bsrm\b|采购管理|供应商管理"),
    ("供应链", r"供应链|supply\s*chain"),
    ("库存/补货", r"库存|补货|调拨"),
    ("BI/数据看板", r"power\s*bi|tableau|帆软|finebi|数据看板"),
    ("Axure/原型", r"axure|原型设计|墨刀|figma"),
    ("项目管理", r"pmp|项目管理|敏捷|scrum"),
    ("B端产品", r"b端|to\s*b|后台产品|业务中台"),
    ("需求分析", r"需求分析|需求调研"),
]


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def load_cookies():
    path = DATA_DIR / "cookies.json"
    if not path.exists():
        raise SystemExit("缺少 data/cookies.json，请先运行 dump_cookies.py 导出登录 Cookie")
    cookies = json.load(open(path, encoding="utf-8"))
    if "wt2" not in cookies:
        raise SystemExit("Cookie 中没有 wt2，登录状态无效，请重新导出")
    return cookies


def make_session(cookies):
    s = requests.Session()
    s.headers.update({
        "User-Agent": UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Cookie": "; ".join(f"{k}={v}" for k, v in cookies.items()),
    })
    return s


def api_get(session, url, referer, retries=3):
    for i in range(retries):
        try:
            r = session.get(url, headers={"Referer": referer}, timeout=25)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            log(f"请求失败 {i + 1}/{retries}：{str(e)[:110]}")
            time.sleep(1.5 * (i + 1))
    return None


def normalize(item, kw):
    """把接口返回的岗位条目转成统一结构"""
    city = item.get("cityName") or ""
    area = "·".join([x for x in (item.get("areaDistrict"), item.get("businessDistrict")) if x])
    return {
        "jobId": item.get("encryptJobId") or item.get("securityId"),
        "title": item.get("jobName") or "",
        "salary": item.get("salaryDesc") or "",
        "company": item.get("brandName") or "",
        "industry": item.get("brandIndustry") or "",
        "companySize": item.get("brandScaleName") or "",
        "stage": item.get("brandStageName") or "",
        "city": city,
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


def scrape_keyword(session, kw, city_code, pages):
    jobs = []
    referer = f"https://www.zhipin.com/web/geek/jobs?query={quote(kw)}&city={city_code}"
    for p in range(1, pages + 1):
        url = (
            "https://www.zhipin.com/wapi/zpgeek/search/joblist.json"
            f"?scene=1&query={quote(kw)}&city={city_code}&page={p}&pageSize=30"
        )
        data = api_get(session, url, referer)
        if not data:
            log(f"[{kw}] 第 {p} 页请求失败，跳过")
            continue
        if data.get("code") != 0:
            log(f"[{kw}] 接口返回异常：code={data.get('code')} msg={data.get('message')}")
            break
        zp = data.get("zpData") or {}
        lst = zp.get("jobList") or []
        if not lst:
            log(f"[{kw}] 第 {p} 页无数据，结束该关键词")
            break
        for item in lst:
            jobs.append(normalize(item, kw))
        log(f"[{kw}] 第 {p} 页：{len(lst)} 条（该关键词共 {zp.get('resCount', '?')} 条）")
        time.sleep(random.uniform(0.5, 1.0))
    return jobs


def fetch_detail(session, job):
    sid = job.get("securityId")
    if not sid:
        return job
    referer = job.get("url", "https://www.zhipin.com/")
    url = f"https://www.zhipin.com/wapi/zpgeek/job/detail.json?securityId={quote(sid)}"
    data = api_get(session, url, referer, retries=2)
    if data and data.get("code") == 0:
        zp = data.get("zpData") or {}
        ji = zp.get("jobInfo") or {}
        bi = zp.get("brandComInfo") or {}
        boss = zp.get("bossInfo") or {}
        job["description"] = (ji.get("postDescription") or "").strip()
        job["experience"] = ji.get("experienceName") or job["experience"]
        job["degree"] = ji.get("degreeName") or job["degree"]
        job["address"] = ji.get("address") or job["address"]
        job["industry"] = bi.get("industryName") or job["industry"]
        job["companySize"] = bi.get("scaleName") or job["companySize"]
        job["stage"] = bi.get("stageName") or job["stage"]
        job["hrName"] = boss.get("name") or job["hrName"]
        job["hrTitle"] = boss.get("title") or job["hrTitle"]
        if not job["description"]:
            card = api_get(
                session,
                f"https://www.zhipin.com/wapi/zpgeek/job/card.json?securityId={quote(sid)}",
                referer,
                retries=1,
            )
            if card and card.get("code") == 0:
                job["description"] = ((card.get("zpData") or {}).get("jobCard") or {}).get("postDescription") or ""
    return job


def parse_salary(s):
    if not s:
        return None, None, None, None
    s = s.replace(" ", "")
    m = re.search(r"(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)K", s)
    months = 12
    mm = re.search(r"[·xX*](\d{2})薪", s)
    if mm:
        months = int(mm.group(1))
    if m:
        lo, hi = float(m.group(1)), float(m.group(2))
        mid = (lo + hi) / 2
        return lo, hi, round(mid, 1), round(mid * months, 1)
    m = re.search(r"(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)元/天", s)
    if m:
        mid = (float(m.group(1)) + float(m.group(2))) / 2 * 21.75 / 1000
        return None, None, round(mid, 1), round(mid * 12, 1)
    return None, None, None, None


def enrich(job):
    lo, hi, mid, annual = parse_salary(job.get("salary", ""))
    job["salaryLoK"] = lo
    job["salaryHiK"] = hi
    job["salaryMidK"] = mid
    job["salaryAnnualK"] = annual
    desc = (job.get("description") or "").lower()
    hits = [name for name, pat in SKILL_PATTERNS if re.search(pat, desc)]
    api_skills = [s for s in (job.get("skills") or "").split("、") if s]
    aliases = {
        "wms": "WMS 仓储系统",
        "tms": "TMS 运输系统",
        "oms": "OMS/订单履约",
        "erp": "ERP/SAP",
        "srm": "SRM/采购",
        "rag": "RAG/检索增强",
        "nlp": "NLP",
        "bi": "BI/数据看板",
    }
    merged = []
    for s in api_skills + hits:
        s = aliases.get(s.lower(), s)
        if s not in merged:
            merged.append(s)
    job["skillTags"] = "、".join(merged)
    return job


def save_raw(jobs):
    path = DATA_DIR / "raw_jobs.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(jobs, f, ensure_ascii=False, indent=2)
    log(f"已保存原始数据：{path}（{len(jobs)} 条）")


def style_sheet(ws):
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    fill = PatternFill("solid", fgColor="1F4E79")
    for c in ws[1]:
        c.fill = fill
        c.font = Font(color="FFFFFF", bold=True)
    for col in ws.columns:
        width = max(len(str(c.value or "")) for c in col) * 2 + 4
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(width, 10), 60)
    ws.freeze_panes = "A2"


def build_excel(jobs, path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "岗位明细"
    cols = [
        ("职位名称", "title", 32),
        ("薪资", "salary", 14),
        ("公司", "company", 26),
        ("行业", "industry", 16),
        ("融资阶段", "stage", 12),
        ("公司规模", "companySize", 14),
        ("城市", "city", 8),
        ("区域", "area", 14),
        ("经验", "experience", 10),
        ("学历", "degree", 8),
        ("技能/关键词", "skillTags", 40),
        ("福利", "welfare", 30),
        ("月薪中位K", "salaryMidK", 11),
        ("年薪中位K", "salaryAnnualK", 11),
        ("招聘者", "hrName", 10),
        ("HR职位", "hrTitle", 16),
        ("工作地址", "address", 30),
        ("搜索词", "_kws", 20),
        ("职位链接", "url", 48),
        ("职位描述", "description", 60),
    ]
    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_font = Font(color="FFFFFF", bold=True)
    for i, (name, _, width) in enumerate(cols, 1):
        c = ws.cell(row=1, column=i, value=name)
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = "A2"

    for r, job in enumerate(jobs, 2):
        for i, (_, key, _) in enumerate(cols, 1):
            if key == "_kws":
                v = "、".join(job.get("keywordList", []))
            elif key == "description":
                v = (job.get("description") or "")[:3000]
            else:
                v = job.get(key, "")
            ws.cell(row=r, column=i, value=v)
    if jobs:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(jobs)+1}"

    skill_counter = Counter()
    for j in jobs:
        for s in (j.get("skillTags") or "").split("、"):
            if s:
                skill_counter[s] += 1
    ws2 = wb.create_sheet("技能词频")
    ws2.append(["技能/技术", "提及岗位数", "占比"])
    for name, cnt in skill_counter.most_common():
        ws2.append([name, cnt, f"{cnt/len(jobs)*100:.1f}%"])
    style_sheet(ws2)

    ws3 = wb.create_sheet("公司排行")
    ws3.append(["公司", "在招岗位数"])
    for name, cnt in Counter(j.get("company", "") for j in jobs if j.get("company")).most_common():
        ws3.append([name, cnt])
    style_sheet(ws3)

    ws4 = wb.create_sheet("薪资分布")
    ws4.append(["经验", "样本数", "平均月薪中位K", "最低K", "最高K"])
    groups = {}
    for j in jobs:
        if j.get("salaryMidK") and j.get("experience"):
            groups.setdefault(j["experience"], []).append(j["salaryMidK"])
    for exp, vals in sorted(groups.items(), key=lambda x: -len(x[1])):
        ws4.append([exp, len(vals), round(sum(vals) / len(vals), 1), min(vals), max(vals)])
    style_sheet(ws4)

    wb.save(path)
    log(f"Excel 已生成：{path}")


def build_report(jobs, path, topic="AI Agent 相关岗位"):
    total = len(jobs)
    companies = len({j.get("company") for j in jobs if j.get("company")})
    sal = [j["salaryMidK"] for j in jobs if j.get("salaryMidK")]
    avg_sal = round(sum(sal) / len(sal), 1) if sal else 0
    median_sal = round(sorted(sal)[len(sal) // 2], 1) if sal else 0
    annual = [j["salaryAnnualK"] for j in jobs if j.get("salaryAnnualK")]
    avg_annual = round(sum(annual) / len(annual), 1) if annual else 0

    exp_counter = Counter(j.get("experience") for j in jobs if j.get("experience"))
    deg_counter = Counter(j.get("degree") for j in jobs if j.get("degree"))
    skill_counter = Counter()
    for j in jobs:
        for s in (j.get("skillTags") or "").split("、"):
            if s:
                skill_counter[s] += 1
    comp_counter = Counter(j.get("company") for j in jobs if j.get("company"))
    kw_counter = Counter(k for j in jobs for k in j.get("keywordList", []))

    lines = [f"# 深圳 {topic}分析报告\n"]
    lines.append(f"- 采集时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append("- 数据来源：BOSS直聘（深圳）")
    lines.append(f"- 搜索关键词：{'、'.join(sorted(kw_counter))}")
    lines.append(f"- 去重后岗位数：**{total}**，涉及公司：**{companies}** 家\n")

    lines.append("## 一、薪资概况")
    lines.append(f"- 有明确薪资样本：{len(sal)} 条")
    lines.append(f"- 平均月薪中位：**{avg_sal}K**，中位数：**{median_sal}K**")
    lines.append(f"- 平均年薪中位：**{avg_annual}K**（按标注薪资月数折算）\n")

    lines.append("## 二、经验与学历要求")
    lines.append("| 经验 | 岗位数 |")
    lines.append("|---|---|")
    for k, v in exp_counter.most_common():
        lines.append(f"| {k} | {v} |")
    lines.append("")
    lines.append("| 学历 | 岗位数 |")
    lines.append("|---|---|")
    for k, v in deg_counter.most_common():
        lines.append(f"| {k} | {v} |")
    lines.append("")

    lines.append("## 三、高频技能要求（职位描述 + 标签）")
    lines.append("| 技能/技术 | 提及岗位数 | 占比 |")
    lines.append("|---|---|---|")
    for name, cnt in skill_counter.most_common(20):
        lines.append(f"| {name} | {cnt} | {cnt/total*100:.1f}% |")
    lines.append("")

    lines.append("## 四、招聘量 TOP 公司")
    lines.append("| 公司 | 在招相关岗位数 |")
    lines.append("|---|---|")
    for name, cnt in comp_counter.most_common(15):
        lines.append(f"| {name} | {cnt} |")
    lines.append("")

    lines.append("## 五、样本岗位示例")
    shown = 0
    for j in sorted(jobs, key=lambda x: -(x.get("salaryMidK") or 0)):
        if not j.get("salaryMidK") or shown >= 8:
            continue
        desc = (j.get("description") or "").replace("\n", " ")[:160]
        lines.append(
            f"- **{j['title']}**｜{j['salary']}｜{j['company']}｜{j.get('area','')}"
            f"｜{j.get('experience','')}/{j.get('degree','')}"
        )
        if desc:
            lines.append(f"  - {desc}…")
        shown += 1
    lines.append("")

    lines.append("## 六、简要结论")
    top_skills = "、".join([k for k, _ in skill_counter.most_common(8)]) or "样本不足"
    lines.append(f"- 深圳 {topic} 的高频技能集中在：{top_skills}。")
    if sal:
        lines.append(f"- 样本月薪中位数约 {median_sal}K，年薪中位样本上限约 {max(annual) if annual else 0}K。")
    lines.append(f"- 招聘主力公司包括：{'、'.join([k for k, _ in comp_counter.most_common(5)])}。")
    lines.append("- 建议按高频技能补充对应系统经验与可量化的项目案例。\n")
    lines.append("---\n*数据由脚本自动采集，仅用于求职市场参考；岗位信息可能随时间变化。*")

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    log(f"分析报告已生成：{path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", default="shenzhen", choices=list(CITY_CODES))
    ap.add_argument("--keywords", default=",".join(DEFAULT_KEYWORDS))
    ap.add_argument("--pages", type=int, default=3)
    ap.add_argument("--no-details", action="store_true")
    ap.add_argument("--max-details", type=int, default=300)
    args = ap.parse_args()

    city_code = CITY_CODES[args.city]
    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    log(f"目标城市：{args.city}（{city_code}），关键词：{keywords}，每词 {args.pages} 页")

    session = make_session(load_cookies())

    raw = []
    for kw in keywords:
        log(f"===== 开始抓取关键词：{kw} =====")
        raw.extend(scrape_keyword(session, kw, city_code, args.pages))
        save_raw(raw)

    merged = {}
    for j in raw:
        key = j.get("jobId")
        if not key:
            continue
        if key in merged:
            for k in j.get("keywordList", []):
                if k not in merged[key]["keywordList"]:
                    merged[key]["keywordList"].append(k)
        else:
            merged[key] = j
    jobs = list(merged.values())
    log(f"去重后：{len(jobs)} 条")

    if not args.no_details:
        log(f"开始抓取职位详情（最多 {args.max_details} 条）")
        for idx, j in enumerate(jobs[: args.max_details], 1):
            fetch_detail(session, j)
            if idx % 20 == 0:
                log(f"详情进度：{idx}/{min(len(jobs), args.max_details)}")
                save_raw(jobs)
            time.sleep(random.uniform(0.35, 0.8))

    for j in jobs:
        enrich(j)
    save_raw(jobs)

    xlsx = DATA_DIR / f"BOSS_{args.city}_Agent岗位_{datetime.now().strftime('%Y%m%d')}.xlsx"
    build_excel(jobs, xlsx)
    report = DATA_DIR / f"BOSS_{args.city}_Agent岗位分析报告_{datetime.now().strftime('%Y%m%d')}.md"
    build_report(jobs, report)

    log(f"完成：共 {len(jobs)} 条岗位")
    log(f"Excel：{xlsx}")
    log(f"报告：{report}")


if __name__ == "__main__":
    main()
