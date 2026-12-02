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

from .common import (DATA, classify, company_index, criteria, dump_json, job_id, load_json,
                     norm_company, now_iso, rx, sources, today)
from .enrich import enrich
from .verify import check_many
from .fetchers import ats, eleduck, funding, hn, shixiseng, web3, yc

FETCHERS = {"ats": ats, "yc": yc, "hn": hn, "shixiseng": shixiseng, "eleduck": eleduck, "web3": web3}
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
    }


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
        s += max(0, 30 - (date.today() - seen).days) / 3
    return round(s, 1)


def _age(r: dict):
    d = _parse_date(r.get("posted_at") or r.get("first_seen"))
    return (date.today() - d).days if d else None


def top_picks(visible: list[dict]) -> list[dict]:
    """定向投递 Top N：方向贴合 + 新鲜 + 公司质量 + 可投递性，按规则打分，附上理由。"""
    cfg = criteria()["top_pick"]
    fams = set(cfg["families"])
    scored = []
    for r in visible:
        if r["company"].get("big_tech"):   # 定向投递只推 AI 初创 / Web3 / 中小公司，大厂在大厂列表里看
            continue
        reasons, s = [], 0.0
        age = _age(r)
        if age is not None and age <= 7:
            s += 40; reasons.append(f"{age} 天内发布" if age else "今天发布")
        elif age is not None and age <= 14:
            s += 20; reasons.append("两周内发布")
        if r["role_family"] in fams:
            s += 30; reasons.append(FAMILY_ZH.get(r["role_family"], r["role_family"]))
        if r.get("sector") == "ai":
            s += 25; reasons.append("AI 公司")
        elif r.get("sector") == "web3":
            s += 15; reasons.append("Web3")
        if r["company"]["chinese_team"]:
            s += 10; reasons.append("华人团队/出海")
        if r["lane"] == "remote":
            s += 20; reasons.append("可远程")
        elif r.get("china_city"):
            s += 10; reasons.append(f"{r['china_city']}线下")
        if r["company"]["tier"] == "A":
            s += 15; reasons.append("融资有公开来源")
        elif r["company"].get("big_tech") or r["company"]["tier"] == "B":
            s += 8
        if r["pay"].get("min"):
            s += 5; reasons.append("写了薪资")
        if r.get("contact_email"):
            s += 10; reasons.append("有招聘邮箱")
        if r.get("entry_level") or r.get("semi_technical"):
            s -= 15
        scored.append((s, r, reasons))
    scored.sort(key=lambda x: -x[0])
    picks, per_company = [], Counter()
    for s, r, reasons in scored:
        if per_company[r["company"]["name"]] >= 1:   # 每家公司只推一个，保证多样
            continue
        per_company[r["company"]["name"]] += 1
        r["top_pick"] = len(picks) + 1
        r["pick_reasons"] = reasons
        picks.append(r)
        if len(picks) >= cfg.get("count", 7):
            break
    return picks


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
        soft = {"overseas_onsite", "region_limited"}  # 这两项可能被 AI 改判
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
        "startup_list": sum(r.get("sector") == "ai" and not r["company"].get("big_tech") for r in visible),
        "big_tech_list": sum(r.get("sector") != "web3" and r["company"].get("big_tech") for r in visible),
        "other_list": sum(r.get("sector") == "other" and not r["company"].get("big_tech") for r in visible),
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
                       if (i["key"] in (f"{name}_seen", f"{name}_candidates") or (name == "web3" and i["key"].endswith("_seen")))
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
                        else {"web3career", "dejob", "hashkey"} if name == "web3" else {name})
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
    log("seconds", round(time.time() - t0))
    dump_json(RUNLOG, {"at": now_iso(), "items": log.items})


if __name__ == "__main__":
    main()
