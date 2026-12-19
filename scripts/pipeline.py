"""每日流水线：抓取 → 规则分类 → AI 摘要 → 合并历史 → 新鲜度 → 排序 → 输出 data/*.json

用法：
  python -m scripts.pipeline                 # 全部渠道
  python -m scripts.pipeline --only ats,yc   # 只跑部分渠道
  python -m scripts.pipeline --no-enrich     # 不调用 Claude
"""
from __future__ import annotations

import argparse
from collections import Counter
import re
import time
from datetime import date, datetime, timedelta, timezone

import yaml

from .common import (DATA, ROOT, classify, company_index, criteria, dump_json, job_id, load_json,
                     norm_company, now_iso, rx, sources, today)
from .enrich import enrich
from .verify import check_many
from .fetchers import ats, eleduck, funding, hn, remote_boards, shixiseng, web3, yc

FETCHERS = {"ats": ats, "yc": yc, "hn": hn, "shixiseng": shixiseng, "eleduck": eleduck, "web3": web3,
            "remote_boards": remote_boards}
JOBS = DATA / "jobs.json"
CHANGES = DATA / "changes.json"
REJECTED = DATA / "rejected.json"
LEADS = DATA / "funding_leads.json"
RUNLOG = DATA / "run_log.json"
REVIEW = DATA / "review_queue.json"

TIER_BY_STATUS = {"verified": "A", "public": "A", "yc_only": "B", "self_reported": "B"}


class Log:
    def __init__(self):
        self.items = []

    def __call__(self, key, value):
        print(f"[{key}] {value}", flush=True)
        self.items.append({"key": key, "value": value})


def _parse_date(s):
    if not s:
        return None
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def _ago_to_date(s: str | None):
    """YC 的 createdAt 是「2 months」这种相对时间。"""
    if not s:
        return None
    m = re.match(r"(?:about |over |almost )?(\d+|a|an) (day|week|month|year)", s)
    if not m:
        return None
    n = 1 if m.group(1) in ("a", "an") else int(m.group(1))
    days = {"day": 1, "week": 7, "month": 30, "year": 365}[m.group(2)] * n
    return date.today() - timedelta(days=days)


def _pay(job: dict) -> dict:
    t = job.get("pay_text") or ""
    nums = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*\.?\d*", t)]
    if not nums:
        return {"text": t or None}
    cur = "CNY" if re.search(r"元|/天|¥|RMB", t) and "$" not in t else ("USD" if "$" in t else "")
    unit = "day" if re.search(r"天|day", t, re.I) else ("hour" if re.search(r"hr|hour|小时", t, re.I) else
            ("month" if re.search(r"月|month", t, re.I) else ("year" if re.search(r"K|year", t) else "")))
    mult = 1000 if re.search(r"\dK", t) else 1
    return {"text": t, "min": nums[0] * mult, "max": (nums[1] if len(nums) > 1 else nums[0]) * mult,
            "currency": cur, "unit": unit}


def _company(job: dict, idx: dict) -> dict:
    c = idx.get(norm_company(job["company"]))
    meta = job.get("company_meta") or {}
    if c is None:
        c = {"name": job["company"], "site": meta.get("site"),
             "funding": meta.get("funding") or {"status": "unverified"},
             "chinese_team": meta.get("chinese_team", False)}
    funding = dict(c.get("funding") or {"status": "unverified"})
    status = funding.get("status", "unverified")
    if status == "verified" and not funding.get("source_url"):
        funding["needs_source"] = True
    tier = TIER_BY_STATUS.get(status) or ("B" if c.get("notable") or c.get("big_tech") else "C")
    return {
        "name": c["name"], "site": c.get("site") or meta.get("site"),
        "one_liner": c.get("one_liner_zh") or meta.get("one_liner"),
        "chinese_team": bool(c.get("chinese_team")), "funding": funding, "tier": tier,
        "big_tech": bool(c.get("big_tech") or rx(criteria()["big_tech_names"]).search(c["name"] or "")), "apply_email": c.get("apply_email"), "blocked": c.get("blocked"), "batch": meta.get("batch"), "team_size": meta.get("team_size"),
        "size": meta.get("size") or (f"{meta['team_size']} 人" if meta.get("team_size") else None),
        "funding_text": meta.get("funding_text"),
    }


OFFICIAL = {"ashby", "greenhouse", "lever", "workable", "smartrecruiters", "recruitee", "yc", "hashkey", "exchange"}


VETTING_FILE = DATA / "vetting.yaml"
_VET: dict | None = None


def vetting_for(name: str) -> dict | None:
    """人工核查档案（data/vetting.yaml）。按公司名和别名匹配。"""
    global _VET
    if _VET is None:
        _VET = {}
        for v in (yaml.safe_load(VETTING_FILE.read_text(encoding="utf-8")) if VETTING_FILE.exists() else None) or []:
            for n in [v["name"], *(v.get("aliases") or [])]:
                _VET[norm_company(n)] = v
    return _VET.get(norm_company(name))


LARGE_SIZE = re.compile(r"2000人以上|1000-9999|1001-5000|5001-10000|10001|10000人以上")
EARLY_STAGE = re.compile(r"天使|种子|pre-?a|^a轮|^a\+", re.I)


def _size_min(size: str | None) -> int | None:
    m = re.search(r"(\d+)", (size or "").replace(",", ""))
    if not m:
        return None
    return 0 if re.search(r"少于|以下", size) else int(m.group(1))


def trust_of(rec: dict) -> dict:
    """靠谱度：high 高 / mid 中 / low 低 / unverified 未核实。
    有人工核查档案的以档案为准；没有档案的只按招聘平台信息初筛，最高只给「中」，并写明未逐项核实。"""
    c = rec["company"]
    v = vetting_for(c["name"])
    if v:
        dims = {k: v.get(k) for k in ("funding", "team", "business", "growth", "ownership", "risk") if v.get(k)}
        return {"level": v["rating"], "vetted": True, "checked": str(v.get("checked") or ""),
                "region": v.get("region"), "dims": dims, "sources": v.get("sources") or [],
                "contacts": v.get("contacts") or [],
                "why": [x for x in [v.get("funding"), v.get("business")] if x][:2]}
    size, ft = c.get("size") or "", c.get("funding_text") or ""
    if c.get("big_tech"):
        if rec.get("lane") == "remote" and rec.get("source") == "shixiseng":
            return {"level": "unverified", "vetted": False,
                    "why": ["大厂极少开放远程实习，招聘平台上的「远程线上实习」帖常是外包或代招，请先在公司官方招聘站确认"]}
        return {"level": "high", "vetted": False,
                "why": ["大厂 / 上市公司：资金和商业化没有疑问", "实习能参与多深取决于具体团队"]}
    low = [x for x in [
        "猎头 / 人力资源公司代发" if re.search(r"headhunter|猎头|人力资源服务|人才服务", c["name"], re.I) else None,
        f"团队 {size}" if (_size_min(size) is not None and _size_min(size) < 15) else None,
        "招聘平台显示未融资，且规模很小" if "未融资" in ft and (_size_min(size) or 0) < 50 else None,
    ] if x]
    if low:
        return {"level": "low", "vetted": False, "why": low}
    if re.search(r"上市|D轮及以上|C轮", ft) or LARGE_SIZE.search(size) or c["tier"] == "A":
        return {"level": "mid", "vetted": False,
                "why": [x for x in [ft or None, size or None, "融资有公开来源" if c["tier"] == "A" else None] if x]
                + ["只按招聘平台信息初筛，团队和商业化还没有逐项核实"]}
    return {"level": "unverified", "vetted": False,
            "why": [x for x in [ft or None, size or None] if x] + ["还没有逐项核实融资、团队和商业化"]}


def _lane(cls: dict) -> str | None:
    if cls["remote"] == "remote_ok" and cls["work_auth"] != "us_only":
        return "remote"
    if cls["china_city"]:
        return "china_onsite"
    return None


def _apply_ai(job: dict, cls: dict) -> None:
    """AI 摘要可以纠正规则判断，但只往更严格的方向纠正（除远程以外）。"""
    ai = job.get("ai")
    if not ai:
        return
    if not ai.get("is_nontech_intern", True):
        cls["reasons"].append("ai_says_technical_or_not_intern")
    if ai.get("us_work_auth_required"):
        cls["work_auth"] = "us_only"
        if not cls["china_city"]:
            cls["reasons"].append("us_only")
    if ai.get("remote") == "region_limited" and cls["remote"] == "remote_ok":
        cls["remote"] = "region_limited"
    elif ai.get("remote") == "remote_ok" and cls["remote"] in ("unknown",):
        cls["remote"] = "remote_ok"
    if ai.get("is_paid") is False and re.search(r"unpaid|无薪|实习证明", job.get("description") or "", re.I):
        cls["reasons"].append("unpaid")
    cls["reasons"] = sorted(set(cls["reasons"]))
    cls["keep"] = not cls["reasons"]


def freshness_status(posted_at, first_seen, deadline, last_verified_at) -> str:
    """过截止日 → closed；超过 180 天 → zombie；超过 60 天且今天没有确认仍在招 → stale_unverified（网站不显示）。"""
    fc = criteria()["freshness"]
    ref = _parse_date(posted_at) or _parse_date(first_seen)
    age = (date.today() - ref).days if ref else 0
    dl = _parse_date(deadline)
    if dl and dl < date.today():
        return "closed"
    if age > fc["zombie_days"]:
        return "zombie"
    if age > fc["stale_days"] and str(last_verified_at) != today():
        return "stale_unverified"
    return "open"


def company_reject(comp: dict) -> list[str]:
    """公司层面的排除：声誉风险公司、大厂（平台只收 AI 初创公司）。"""
    out = []
    if comp.get("blocked"):
        out.append("blocked_company")
    if comp.get("big_tech") and criteria().get("exclude_big_tech", True):
        out.append("big_tech")
    return out


def _score(j: dict) -> float:
    w = criteria()["ranking"]
    s = 0.0
    if j["lane"] == "remote":
        s += w["remote_no_visa"]
    if j["company"]["chinese_team"] and not j["company"].get("big_tech"):
        s += w["chinese_team"]
    if j.get("sector") == "ai":
        s += w.get("ai_company", 30)
    elif j.get("sector") == "other":
        s -= w.get("non_ai_penalty", 20)
    if j["company"].get("big_tech"):
        s -= w.get("big_tech_penalty", 25)
    s += w["tier"].get(j["company"]["tier"], 0)
    dl = _parse_date(j.get("deadline"))
    if dl and 0 <= (dl - date.today()).days <= 14:
        s += w["deadline_within_14d"]
    if j["pay"].get("min"):
        s += w["has_pay"]
    seen = _parse_date(j.get("posted_at") or j.get("first_seen"))
    if seen:
        d = (date.today() - seen).days
        s += max(0, 30 - d) / 3
        s += 60 if d <= 3 else (25 if d <= 7 else 0)  # 2026-12-19：3 天内的排最前，其次一周内
    return round(s, 1)


def _age(r: dict):
    d = _parse_date(r.get("posted_at") or r.get("first_seen"))
    return (date.today() - d).days if d else None


DOMESTIC_SOURCES = {"shixiseng", "eleduck", "boss", "dejob", "jike", "nowcoder", "maimai", "xiaohongshu", "hashkey"}


def list_of(r: dict) -> str:
    """网站上的列表：web3 / bigtech 大厂 / sme 中小厂 / overseas 海外 AI 初创 / startup 国内或华人 AI 初创 / other。
    有核查档案的按档案里的类别；否则按规模、融资阶段判断。"""
    c = r["company"]
    v = vetting_for(c["name"])
    cat = v.get("category") if v else None
    head = f"{r['title']} {(r.get('description') or '')[:600]}"
    cjk = len(re.findall(r"[\u4e00-\u9fff]", head)) / max(1, len(head))
    overseas = r["lane"] == "overseas_onsite" or (
        r["lane"] == "remote" and not r.get("china_city") and not c["chinese_team"]
        and r.get("source") not in DOMESTIC_SOURCES and cjk < 0.1)
    if cat == "bigtech":
        return "bigtech"
    if cat == "web3" or (not cat and r.get("sector") == "web3"):
        return "web3"
    if cat == "sme":
        return "sme"
    if cat == "ai_startup":
        return "overseas" if overseas or (v.get("region") or "").startswith(("北美", "欧洲")) else "startup"
    size, ft = c.get("size") or "", c.get("funding_text") or ""
    n = _size_min(size)
    if c.get("big_tech") or LARGE_SIZE.search(size) or (re.search(r"上市", ft) and (n is None or n >= 500) and not re.search(r"500-2000", size)):
        return "bigtech"
    if r.get("sector") == "ai":
        if overseas:
            return "overseas"
        if n is not None and n >= 50 and not EARLY_STAGE.search(ft):
            return "sme"
        return "startup"
    if n is not None and 15 <= n < 2000:
        return "sme"
    return "other"


def apply_fresh_window(rows: list[dict]) -> None:
    """硬性时效：只显示 14 天内发布的岗位，超过 14 天一律下架（2026-12-14 起取消 15–30 天的例外）。"""
    win = criteria()["freshness"].get("fresh_days", 14)
    for r in rows:
        if r["status"] != "open":
            continue
        r["older"] = False
        age = _age(r)
        if age is not None and age > win:
            r["status"] = "older_hidden"


RATING_ZH = {"high": "高", "mid": "中", "low": "低", "unverified": "未核实"}
LIST_ZH = {"startup": "AI 初创", "overseas": "海外 AI 初创", "sme": "中小厂", "bigtech": "大厂", "web3": "Web3", "other": "其他"}


def top_picks(visible: list[dict]) -> list[dict]:
    """定向投递 10–15 个：公司必须靠谱度「高」（不够 10 个时才用「中」补，并写明缺什么）；
    方向对口、可远程或国内线下；每家公司一个；AI 初创 / 海外 / 中小厂 / 大厂 / Web3 都要覆盖。"""
    cfg = criteria()["top_pick"]
    fams = set(cfg["families"])
    off = rx(cfg["exclude_title"])
    n_max, n_min = cfg.get("count", 15), cfg.get("min_count", 10)
    per_list_max, bigtech_max = cfg.get("max_per_list", 4), cfg.get("bigtech_max", 3)
    cands = []
    for r in visible:
        t = r["company"]["trust"]
        if t["level"] not in ("high", "mid") or r["lane"] not in ("remote", "china_onsite"):
            continue
        if r["role_family"] not in fams or off.search(r["title"]) or r.get("entry_level") or r.get("semi_technical"):
            continue
        age = _age(r)
        s = (100 if t["level"] == "high" else 0) + (15 if t.get("vetted") else 0)
        s += 30 if age is not None and age <= 3 else (20 if age is not None and age <= 7 else (8 if age is not None and age <= 10 else 0))
        s += 15 if r["lane"] == "remote" else 0
        s += 3 if r["pay"].get("min") else 0
        s += 10 if re.search(r"\bAI\b|AIGC|智能体|agent|大模型", r["title"], re.I) else 0
        cands.append((s, r))
    cands.sort(key=lambda x: (-x[0], x[1]["company"]["name"]))
    picks, seen, per_list = [], set(), Counter()

    def ckey(r):  # 同一家公司的不同叫法（如 Carousell / Carousell Group）算一家
        v = vetting_for(r["company"]["name"])
        return v["name"] if v else r["company"]["name"]

    def can(r):
        lst = r["list"]
        v = vetting_for(r["company"]["name"])
        if v and v.get("no_pick"):  # 档案里标了不推荐的（例如用户明确不认可的公司）
            return False
        return (ckey(r) not in seen and per_list[lst] < (bigtech_max if lst == "bigtech" else per_list_max))

    def take(r):
        seen.add(ckey(r)); per_list[r["list"]] += 1; picks.append(r)

    # 第一轮：每个类别先各取 2 个「高」（有的话），保证覆盖面
    for lst in ("overseas", "startup", "sme", "bigtech", "web3"):
        for s, r in cands:
            if per_list[lst] >= 2:
                break
            if r["list"] == lst and r["company"]["trust"]["level"] == "high" and can(r):
                take(r)
    # 给第三轮留位置：某类别「高」不到 2 个、但有可用的「中」时，先预留名额，避免被别的类别的「高」挤掉覆盖面
    reserved = 0
    for lst in ("overseas", "startup", "sme", "web3"):
        avail = len({ckey(r) for s, r in cands if r["list"] == lst and can(r)})
        reserved += min(max(0, 2 - per_list[lst]), avail)
    # 第二轮：剩下的「高」按分数补到上限（扣除预留）
    for s, r in cands:
        if len(picks) >= n_max - reserved:
            break
        if r["company"]["trust"]["level"] == "high" and can(r):
            take(r)
    # 第三轮：某个类别不到 2 个「高」时，用该类别最好的「中」补到 2 个（卡片写明缺什么）
    for lst in ("overseas", "startup", "sme", "web3"):
        for s, r in cands:
            if per_list[lst] >= 2 or len(picks) >= n_max:
                break
            if r["list"] == lst and can(r):
                take(r)
    # 第四轮：总数不够 10 个时再用「中」补
    for s, r in cands:
        if len(picks) >= n_min:
            break
        if can(r):
            take(r)
    score = {r["id"]: s for s, r in cands}
    picks.sort(key=lambda r: (r["company"]["trust"]["level"] != "high", -score[r["id"]]))
    for i, r in enumerate(picks, 1):
        t = r["company"]["trust"]
        r["top_pick"] = i
        r["pick_reasons"] = [f"靠谱度 {RATING_ZH[t['level']]}", LIST_ZH.get(r["list"], r["list"]),
                             "可远程" if r["lane"] == "remote" else f"{r.get('china_city') or ''}线下",
                             f"来源 {SOURCE_ZH.get(r['source'], r['source'])}"]
        if t["level"] == "mid" and (t.get("dims") or {}).get("risk"):
            r["pick_reasons"].append(f"注意：{t['dims']['risk']}")
        r["outreach"] = outreach_of(r)
    return picks


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
LEAD_KW = {"growth": "growth", "gtm": "GTM", "pmm": "marketing", "marketing": "marketing", "content": "content",
           "social": "social media", "community": "community", "ops": "operations", "bd": "business development",
           "founders_office": "founder", "pm": "product", "strategy": "strategy"}


def outreach_of(r: dict) -> list[dict]:
    """定向投递的外联渠道。只用公开写出的信息，不猜邮箱、不用付费查询：
    1) JD 或公司档案里公开写出的邮箱（附出处）；2) 官方投递入口；3) 领英搜索链接（找招聘负责人和业务负责人，由你自己打开查看）。"""
    out, seen = [], set()
    def add(kind, value, source=None, note=None):
        if value and value not in seen:
            seen.add(value)
            out.append({"type": kind, "value": value, "source": source, "note": note})
    for c in (r["company"].get("trust") or {}).get("contacts") or []:
        add(c.get("type", "联系方式"), c.get("value"), c.get("source"), c.get("note"))
    text = " ".join(x for x in (r.get("contact_email"), r.get("description"), r.get("company_intro")) if x)
    for m in EMAIL_RE.findall(text):
        if not re.search(r"noreply|no-reply|example|privacy|support@|abuse|举报", m, re.I):
            add("JD 里公开的邮箱", m, r.get("apply_url"))
    add("官方投递入口", r.get("apply_url"), note=f"来源 {SOURCE_ZH.get(r['source'], r['source'])}")
    from urllib.parse import quote
    name = re.sub(r"[（(].*?[)）]", "", r["company"]["name"]).strip()
    kw = LEAD_KW.get(r["role_family"], "")
    add("领英：找招聘负责人", "https://www.linkedin.com/search/results/people/?keywords=" + quote(f"{name} recruiter OR talent OR HR"),
        note="只读查看，不要自动加好友")
    if kw:
        add("领英：找业务负责人", "https://www.linkedin.com/search/results/people/?keywords=" + quote(f"{name} head of {kw}"),
            note="冷邮件写给业务负责人通常比写给 HR 回复率高")
    return out


SOURCE_ZH = {"shixiseng": "实习僧", "boss": "Boss 直聘", "linkedin": "领英", "x": "X", "dejob": "Dejob",
             "web3career": "web3.career", "himalayas": "Himalayas", "weworkremotely": "We Work Remotely",
             "remoteok": "RemoteOK", "jobicy": "Jobicy", "workingnomads": "Working Nomads", "ashby": "官网", "greenhouse": "官网", "lever": "官网", "yc": "YC",
             "hashkey": "官网", "wellfound": "Wellfound", "eleduck": "电鸭", "jobsdb": "JobsDB 香港", "nowcoder": "牛客",
             "lagou": "拉勾", "indeed": "Indeed", "glassdoor": "Glassdoor", "hiringcafe": "Hiring Cafe", "vc_board": "VC 招聘板",
             "company_site": "官网"}

FAMILY_ZH = {"growth": "增长方向", "gtm": "GTM/商业化", "pmm": "产品营销", "marketing": "市场方向",
             "content": "内容方向", "social": "社媒/KOL", "community": "社区运营", "ops": "运营方向",
             "bd": "BD/合作", "founders_office": "创始人办公室", "pm": "产品方向", "strategy": "战略/研究"}


def build(raw: list[dict], fetched_sources: set[str], log: Log, do_enrich: bool) -> None:
    idx = company_index()
    prev = {j["id"]: j for j in load_json(JOBS, {}).get("jobs", [])}
    manual = yaml.safe_load((DATA / "manual_jobs.yaml").read_text(encoding="utf-8")) or []
    for m in manual:
        m.setdefault("apply_method", "ats")
        m["manual"] = True
    # 每天重新打开人工收录岗位的链接，确认仍在招聘
    live = check_many([m.get("apply_url", "") for m in manual if m.get("status") != "closed"])
    for m in manual:
        ok = live.get(m.get("apply_url", ""))
        if ok is False:
            m["status"] = "closed"
            log("manual_closed", f"{m['company']} {m['title']}")
        elif ok is True:
            m["verified_at"] = today()
    all_raw = manual + raw

    # 去重：同一投递链接只保留一条（人工条目优先）
    seen_urls, uniq = set(), []
    for j in all_raw:
        # 只去掉跟踪参数；像 jobDetail?id=123 这种参数本身就是岗位编号，不能删
        u = re.sub(r"[?&](utm_[a-z]+|ref|source|gh_src|lever-source)=[^&]*", "", j.get("apply_url") or "").rstrip("/?&")
        if u in seen_urls:
            continue
        seen_urls.add(u)
        uniq.append(j)

    # 先用规则粗筛，只有可能保留的才交给 Claude（省钱）
    staged, rejected = [], []
    for j in uniq:
        if j.get("status") == "closed":
            continue
        known = idx.get(norm_company(j["company"])) or {}
        if known.get("sector") and not j.get("sector"):
            j["sector"] = known["sector"]
        cls = classify(j)
        comp = _company(j, idx)
        bad = company_reject(comp)
        if bad:
            cls["reasons"] += bad
            cls["keep"] = False
        soft = {"overseas_onsite", "region_limited", "us_only"}  # 可能被 AI 改判，或作为海外线下岗位保留
        if cls["keep"] or set(cls["reasons"]) <= soft:
            staged.append((j, cls, comp))
        else:
            rejected.append({"company": j["company"], "title": j["title"], "url": j.get("apply_url"),
                             "source": j.get("source"), "reasons": cls["reasons"]})

    if do_enrich:
        enrich([s[0] for s in staged], log)

    out = []
    for j, cls, comp in staged:
        _apply_ai(j, cls)
        lane = _lane(cls)
        # 海外 AI 公司官网发布的非技术实习（线下 / 限地区 / 需当地工作许可）：保留在「海外 AI 初创」里供参考，
        # 标明需要当地工作许可，不进定向投递
        # 2026-12-19 起停用：海外（伦敦、北美等）只要线上岗位，线下 / 混合一律不收
        if False and not cls["keep"] and j.get("source") in OFFICIAL and not cls["china_city"] \
                and set(cls["reasons"]) <= {"overseas_onsite", "region_limited", "us_only"}:
            cls["keep"], cls["reasons"], lane = True, [], "overseas_onsite"
        if cls["keep"] and lane is None:
            cls["reasons"].append("no_lane")
            cls["keep"] = False
        if not cls["keep"]:
            rejected.append({"company": j["company"], "title": j["title"], "url": j.get("apply_url"),
                             "source": j.get("source"), "reasons": cls["reasons"]})
            continue
        ai = j.get("ai") or {}
        jid = job_id(comp["name"], j["title"], j.get("apply_url", ""))
        old = prev.get(jid, {})
        posted = j.get("posted_at") or (_ago_to_date(j.get("posted_ago")) or None)
        rec = {
            "id": jid, "title": j["title"], "apply_url": j.get("apply_url"),
            "apply_method": j.get("apply_method", "ats"), "source": j.get("source"),
            "location": j.get("location", ""), "lane": lane, "china_city": cls["china_city"],
            "remote": cls["remote"], "work_auth": cls["work_auth"],
            "role_family": cls["role_family"], "semi_technical": cls["semi_technical"],
            "sector": cls["sector"], "entry_level": cls["entry_level"], "remote_scope": cls["remote_scope"],
            # 竞争热度：渠道公开了才有（Dejob 有浏览/投递数；LinkedIn 巡检时记录申请人数）
            "views": j.get("views"), "applicants": j.get("applicants"),
            # JD 原文：一字不删，网站展开卡片时原样显示
            "description": (j.get("description") or "").strip()[:12000],
            "company_intro": (j.get("company_intro") or "").strip()[:3000],
            "contact_email": j.get("contact_email") or comp.get("apply_email"),
            "company": {**comp, "one_liner": ai.get("one_liner_zh") or comp["one_liner"]},
            "posted_at": str(posted) if posted else None,
            "deadline": str(j["deadline"]) if j.get("deadline") else None,
            "first_seen": old.get("first_seen") or today(),
            "last_verified_at": today() if j.get("source") in fetched_sources
            else str(j.get("verified_at") or old.get("last_verified_at") or today()),
            "pay": _pay(j), "days_text": j.get("days_text"), "months_text": j.get("months_text"),
            "days_per_week": ai.get("days_per_week"), "duration_months": ai.get("duration_months"),
            "duties_zh": ai.get("duties_zh") or [], "requirements_zh": ai.get("requirements_zh") or [],
            "skills": ai.get("skills") or [], "portfolio_required": ai.get("portfolio_required", False),
            "grad_year_limit": ai.get("grad_year_limit") or "",
            "needs_review": bool(j.get("needs_review")),
            "labels": {
                "fact": [x for x in ["融资有公开来源" if comp["tier"] == "A" else None,
                                     "大厂" if comp.get("big_tech") else None,
                                     "Web3 初级/兼职（非实习）" if cls["entry_level"] else None,
                                     "官方招聘页" if j.get("source") in ("ashby", "greenhouse", "lever", "yc") else None] if x],
                "inferred": ["远程/签证由描述推断"] if cls["remote"] == "remote_ok" and not j.get("manual") else [],
                "unverified": [x for x in ["融资未核实" if comp["tier"] == "C" else None,
                                           "社区帖子，需人工核实" if j.get("needs_review") else None] if x],
            },
        }
        rec["company"]["trust"] = trust_of(rec)
        rec["status"] = freshness_status(rec["posted_at"], rec["first_seen"], rec["deadline"], rec["last_verified_at"])
        rec["score"] = _score(rec)
        out.append(rec)

    # 同公司、同岗位名（去掉括号里的城市/编号）在多个城市发布 → 合并成一条
    pre_merge = list(out)
    merged, by_key = [], {}
    for r in sorted(out, key=lambda r: -r["score"]):
        k = (r["company"]["name"], r["lane"], re.sub(r"[（(【\[].*?[)）】\]]", "", r["title"]).strip().lower())
        if k in by_key:
            other = by_key[k]
            if r["china_city"] and r["china_city"] not in other.setdefault("also_cities", []) and r["china_city"] != other["china_city"]:
                other["also_cities"].append(r["china_city"])
            continue
        by_key[k] = r
        merged.append(r)
    out = merged
    out.sort(key=lambda r: (-r["score"], r["company"]["name"]))
    apply_fresh_window(out)
    for r in out:
        r["list"] = list_of(r)
        # 靠谱度「低」和「未核实」的公司一律不显示（2026-12-18 起）；核查建档并评为高 / 中后才会出现
        if r["status"] == "open" and r["company"]["trust"]["level"] in ("low", "unverified"):
            r["status"] = "trust_hidden"
        # 2026-12-19：Web3 列表恢复显示；大厂一律不显示（重点是靠谱的中小厂和 AI 初创）
        if r["status"] == "open" and r["list"] == "bigtech":
            r["status"] = "bigtech_hidden"
    visible = [r for r in out if r["status"] == "open"]
    # 变更记录：只按「网站上真正显示的岗位」算，保证「今日新增」≤「在招」
    open_any = {r["id"] for r in pre_merge if r["status"] == "open"}   # 含被合并的多城市重复条目
    vis_ids = {r["id"] for r in visible}
    changes = [c for c in load_json(CHANGES, []) if not (c["date"] == today() and c["type"] == "added")]
    for pid, p in prev.items():
        if p.get("status") == "open" and pid not in open_any and (p.get("source") in fetched_sources or p.get("source") == "seed"):
            changes.append({"date": today(), "type": "removed", "id": pid, "company": p["company"]["name"],
                            "title": p["title"], "url": p.get("apply_url")})
    for r in visible:
        if r["first_seen"] == today():
            changes.append({"date": today(), "type": "added", "id": r["id"], "company": r["company"]["name"],
                            "title": r["title"], "url": r.get("apply_url")})
    cutoff = str(date.today() - timedelta(days=30))
    dedup = {(c["date"], c["type"], c["id"]): c for c in changes if c["date"] >= cutoff}
    changes = sorted(dedup.values(), key=lambda c: c["date"], reverse=True)
    picks = top_picks(visible)
    stats = {
        "updated_at": now_iso(), "total": len(visible),
        # 最近一次全渠道抓取的时间（巡检推送触发的「只重新生成」不算），定时任务据此每 2 天抓一次
        "crawled_at": now_iso() if fetched_sources else load_json(JOBS, {}).get("stats", {}).get("crawled_at"),
        "remote": sum(r["lane"] == "remote" for r in visible),
        "china_onsite": sum(r["lane"] == "china_onsite" for r in visible),
        "ai_list": sum(r.get("sector") != "web3" for r in visible),
        "web3_list": sum(r.get("sector") == "web3" for r in visible),
        "top_picks": [r["id"] for r in picks],
        "startup_list": sum(r["list"] == "startup" for r in visible),
        "overseas_list": sum(r["list"] == "overseas" for r in visible),
        "big_tech_list": sum(r["list"] == "bigtech" for r in visible),
        "other_list": sum(r["list"] == "other" for r in visible),
        "sme_list": sum(r["list"] == "sme" for r in visible),
        "overseas_onsite": sum(r["lane"] == "overseas_onsite" for r in visible),
        "vetted_companies": len({r["company"]["name"] for r in visible if r["company"]["trust"].get("vetted")}),
        "trust_levels": dict(Counter(r["company"]["trust"]["level"] for r in visible)),
        "older_shown": sum(bool(r.get("older")) for r in visible),
        "older_hidden": sum(r["status"] == "older_hidden" for r in out),
        "trust_hidden": sum(r["status"] == "trust_hidden" for r in out),
        "bigtech_hidden": sum(r["status"] == "bigtech_hidden" for r in out),
        "posted_7d": sum(_age(r) is not None and _age(r) <= 7 for r in visible),
        "by_source": dict(sorted(Counter(r["source"] for r in visible).items(), key=lambda kv: -kv[1])),
        "added_today": sum(r["first_seen"] == today() for r in visible),
        "removed_7d": sum(1 for c in changes if c["type"] == "removed" and c["date"] >= str(date.today() - timedelta(days=7))),
        "companies": len({r["company"]["name"] for r in visible}),
        "sources": sorted(fetched_sources),
    }
    dump_json(JOBS, {"stats": stats, "jobs": out})
    dump_json(CHANGES, changes)
    dump_json(REJECTED, rejected[:3000])
    log("stats", stats)


CHANNELS_FILE = DATA / "channels.json"
# 已确认的渠道清单。auto = GitHub 程序自动抓取；patrol = Chrome 巡检（需要登录 / 程序被拒）
CHANNELS = [
    ("shixiseng", "实习僧", "auto", "shixiseng", ["shixiseng"]),
    ("ats", "海外 AI 初创官网（Ashby / Greenhouse / Lever 等）", "auto", "ats", ["ashby", "greenhouse", "lever", "workable", "smartrecruiters", "recruitee"]),
    ("yc", "YC Work at a Startup", "auto", "yc", ["yc"]),
    ("hn", "Hacker News Who's Hiring", "auto", "hn", ["hn"]),
    ("eleduck", "电鸭（远程）", "auto", "eleduck", ["eleduck"]),
    ("himalayas", "Himalayas（海外远程）", "auto", "remote_boards", ["himalayas"]),
    ("weworkremotely", "We Work Remotely（海外远程）", "auto", "remote_boards", ["weworkremotely"]),
    ("remoteok", "RemoteOK（海外远程）", "auto", "remote_boards", ["remoteok"]),
    ("jobicy", "Jobicy（海外远程）", "auto", "remote_boards", ["jobicy"]),
    ("workingnomads", "Working Nomads（海外远程）", "auto", "remote_boards", ["workingnomads"]),
    ("remotive", "Remotive（海外远程）", "skip", None, []),
    ("web3career", "web3.career", "auto", "web3", ["web3career"]),
    ("dejob", "Dejob（华语 Web3）", "auto", "web3", ["dejob"]),
    ("hashkey", "HashKey 官网", "auto", "web3", ["hashkey"]),
    ("exchange", "交易所官网（Bitget / Gate / KuCoin / HTX）", "patrol", None, ["exchange"]),
    ("cryptojobslist", "Web3 招聘站（cryptojobslist 等）", "patrol", None, ["cryptojobslist", "web3_board"]),
    ("web3_vc", "加密 VC 投资组合招聘板", "patrol", None, ["web3_vc"]),
    ("x", "X（推特）", "patrol", None, ["x"]),
    ("linkedin", "领英 LinkedIn", "patrol", None, ["linkedin"]),
    ("boss", "Boss 直聘", "patrol", None, ["boss"]),
    ("wellfound", "Wellfound", "patrol", None, ["wellfound"]),
    ("jobsdb", "JobsDB 香港", "patrol", None, ["jobsdb"]),
    ("ctgoodjobs", "CTgoodjobs 香港", "patrol", None, ["ctgoodjobs"]),
    ("jike", "即刻", "patrol", None, ["jike"]),
    ("nowcoder", "牛客", "patrol", None, ["nowcoder"]),
    ("maimai", "脉脉", "patrol", None, ["maimai"]),
    ("xiaohongshu", "小红书", "patrol", None, ["xiaohongshu"]),
    ("lagou", "拉勾", "patrol", None, ["lagou"]),
    ("liepin", "猎聘", "patrol", None, ["liepin"]),
    ("zhaopin", "智联招聘", "patrol", None, ["zhaopin"]),
    ("job51", "前程无忧 51job", "patrol", None, ["job51"]),
    ("yingjiesheng", "应届生求职网", "patrol", None, ["yingjiesheng"]),
    ("haitou", "海投网", "patrol", None, ["haitou"]),
    ("ciwei", "刺猬实习", "patrol", None, ["ciwei"]),
    ("v2ex", "V2EX 酷工作", "patrol", None, ["v2ex"]),
    ("indeed", "Indeed（香港 / 英国 / 美国 / 新加坡）", "patrol", None, ["indeed"]),
    ("glassdoor", "Glassdoor（香港）", "patrol", None, ["glassdoor"]),
    ("hkstp", "香港科技园招聘页", "patrol", None, ["hkstp"]),
    ("cyberport", "香港数码港招聘页", "patrol", None, ["cyberport"]),
    ("wttj", "Welcome to the Jungle（Otta）", "patrol", None, ["wttj"]),
    ("simplify", "Simplify", "patrol", None, ["simplify"]),
    ("builtin", "Built In", "patrol", None, ["builtin"]),
    ("hiringcafe", "Hiring Cafe", "patrol", None, ["hiringcafe"]),
    ("workinstartups", "Work in Startups（英国）", "patrol", None, ["workinstartups"]),
    ("aijobs", "aijobs.net", "patrol", None, ["aijobs"]),
    ("company_site_cn", "国内 AI 初创官网（飞书招聘 / Moka）", "patrol", None, ["company_site"]),
    ("incubator_boards", "孵化器 / VC 招聘板（YC、a16z、红杉、Lightspeed）", "patrol", None, ["incubator_boards", "vc_board"]),
    ("linkedin_na", "领英北美远程（只收对英国 / 欧洲开放的）", "patrol", None, ["linkedin_na"]),
]
SKIP_NOTE = {"remotive": "网站 robots.txt 禁止程序访问它的接口，按规矩不抓"}


def write_channels(log: Log, ran: set[str]) -> None:
    """渠道报告：每个已确认渠道最近一次的检索结果 + 网站上现在显示多少条来自它。"""
    prev = load_json(CHANNELS_FILE, {}).get("channels", {})
    items = {i["key"]: i["value"] for i in log.items}
    jobs = [j for j in load_json(JOBS, {}).get("jobs", []) if j.get("status") == "open"]
    by_src = Counter(j.get("source") for j in jobs)
    reports = sorted((ROOT / "patrol" / "inbox").glob("*.report.json"))
    patrol = load_json(reports[-1], {}) if reports else {}
    patrol_date = reports[-1].name[:10] if reports else None
    out = {}
    for key, name, kind, fetcher, srcs in CHANNELS:
        e = dict(prev.get(key, {}))
        e.update({"name": name, "kind": kind, "shown": sum(by_src[x] for x in srcs)})
        if kind == "skip":
            e.update({"status": "skipped", "note": SKIP_NOTE.get(key, "")})
        elif kind == "auto" and fetcher in ran:
            failed = items.get(f"{key}_failed") or items.get(f"{key}_blocked") or (
                items.get(f"{fetcher}_failed") if fetcher == key or fetcher in ("ats", "yc", "hn", "eleduck", "shixiseng") else None)
            seen = items.get(f"{key}_seen") or items.get(f"{key}_candidates") or items.get(f"{key}_companies")
            got = items.get(f"{key}_got", items.get(f"{key}_raw"))
            e.update({"at": now_iso(), "status": "failed" if failed else "ok", "seen": seen, "collected": got,
                      "note": str(failed)[:200] if failed else ""})
        elif kind == "auto" and not e.get("status"):
            e.update({"status": "pending", "note": "下一次全量抓取后显示（每 2 天一次）"})
        elif kind == "patrol":
            r = patrol.get(key) or {}
            if patrol_date:
                e.update({"at": patrol_date, "status": r.get("status") or "missing", "seen": r.get("seen"),
                          "collected": r.get("collected"), "note": r.get("note") or ("巡检报告里没有这个渠道" if not r else "")})
            else:
                e.update({"status": "not_run", "note": "Chrome 巡检还没有运行过"})
        out[key] = e
    dump_json(CHANNELS_FILE, {"updated_at": now_iso(), "patrol_date": patrol_date, "channels": out})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--no-enrich", action="store_true")
    args = ap.parse_args()
    log = Log()
    only = set(filter(None, args.only.split(",")))
    raw, fetched = [], set()
    t0 = time.time()
    for name, mod in FETCHERS.items():
        cache = DATA / "raw" / f"{name}.json"
        if (only and name not in only) or not sources().get(name, {}).get("enabled", True):
            # 本次不抓这个渠道：沿用上次的抓取结果（不算「已核实」，也不会因此判定下线）
            raw.extend(load_json(cache, []))
            continue
        try:
            got = mod.fetch_all(log)
            # 渠道正常返回了帖子、只是全被规则筛掉时，0 条是真实结果，不算失败
            seen = sum(i["value"] for i in log.items
                       if (i["key"] in (f"{name}_seen", f"{name}_candidates") or (name in ("web3", "remote_boards") and i["key"].endswith("_seen")))
                       and isinstance(i["value"], int))
            if not got and not seen and load_json(cache, []):
                # 抓到 0 条但上次有数据：大概率是被拦或改版，沿用旧数据，交给 health 报警
                log(f"{name}_failed", "本次抓到 0 条，已沿用上次数据")
                raw.extend(load_json(cache, []))
                continue
            dump_json(cache, got)
            raw.extend(got)
            # 「本次成功抓取的来源」用于判断岗位是否下线
            fetched |= ({"ashby", "greenhouse", "lever", "workable", "smartrecruiters", "recruitee"} if name == "ats"
                        else {"web3career", "dejob", "hashkey"} if name == "web3"
                        else {"himalayas", "weworkremotely", "remoteok", "jobicy", "workingnomads"} if name == "remote_boards" else {name})
            log(f"{name}_raw", len(got))
        except Exception as e:
            # 渠道整体出错（网络中断等）：沿用上次数据，不让岗位凭空消失
            log(f"{name}_failed", str(e)[:300])
            raw.extend(load_json(cache, []))
    if not only or "funding" in only:
        try:
            leads = funding.fetch_all(log)
            old = {l["url"]: l for l in load_json(LEADS, [])}
            for l in leads:
                old.setdefault(l["url"], {**l, "first_seen": today()})
            dump_json(LEADS, sorted(old.values(), key=lambda l: l["first_seen"], reverse=True)[:300])
            log("funding_leads", len(leads))
        except Exception as e:
            log("funding_failed", str(e)[:300])
    build(raw, fetched, log, do_enrich=not args.no_enrich)
    ran = {n for n in FETCHERS if not only or n in only}
    write_channels(log, ran if fetched else set())
    log("seconds", round(time.time() - t0))
    dump_json(RUNLOG, {"at": now_iso(), "items": log.items})


if __name__ == "__main__":
    main()
