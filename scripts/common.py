"""共享工具：读配置、文本清洗、规则分类。"""
from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"

UA = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def today() -> str:
    """按北京时间算「今天」：凌晨的更新属于当天，不会被算成前一天。"""
    return datetime.now(timezone(timedelta(hours=8))).date().isoformat()


@lru_cache
def criteria() -> dict:
    return yaml.safe_load((CONFIG / "criteria.yaml").read_text(encoding="utf-8"))


@lru_cache
def sources() -> dict:
    return yaml.safe_load((CONFIG / "sources.yaml").read_text(encoding="utf-8"))


def companies() -> list[dict]:
    return yaml.safe_load((DATA / "companies.yaml").read_text(encoding="utf-8")) or []


@lru_cache(maxsize=512)
def rx(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I)


def strip_html(s: str | None) -> str:
    if not s:
        return ""
    s = html.unescape(s)
    s = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<li[^>]*>", "• ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\xa0]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def job_id(company: str, title: str, url: str) -> str:
    return hashlib.sha1(f"{company}|{title}|{url}".lower().encode()).hexdigest()[:12]


def norm_company(name: str) -> str:
    return re.sub(r"[\s\.\-（）()·,]+", "", (name or "").lower())


def company_index() -> dict[str, dict]:
    idx = {}
    for c in companies():
        for n in [c["name"], *(c.get("aliases") or [])]:
            idx[norm_company(n)] = c
        if c.get("ats"):
            idx[norm_company(c["ats"]["slug"])] = c
    return idx


# ---------------- 规则分类 ----------------

def classify(job: dict) -> dict:
    """返回分类结果：keep(bool)、reasons(排除原因)、role_family、remote、work_auth 等。"""
    c = criteria()
    title = job.get("title") or ""
    desc = job.get("description") or ""
    loc = job.get("location") or ""
    blob = f"{title}\n{loc}\n{desc}"
    head = f"{title}\n{loc}\n{desc[:1500]}"
    reasons: list[str] = []

    # 行业：Web3 单独成列表；AI 公司加分
    sec_blob = f"{title}\n{job.get('company','')}\n{job.get('company_intro') or ''}\n{desc[:1500]}"
    # Web3：看标题、公司名、公司介绍；正文只是顺带提到一次「区块链」不算（贝塔斯曼「消费投资」被误判过）
    w3 = rx(c["sector"]["web3"])
    web3 = job.get("sector") == "web3" or bool(w3.search(f"{title}\n{job.get('company','')}\n{job.get('company_intro') or ''}")) \
        or len(w3.findall(desc[:3000])) >= 2
    ai_co = job.get("sector") == "ai" or bool(rx(c["sector"]["ai"]).search(sec_blob))
    sector = "web3" if web3 else ("ai" if ai_co else "other")

    is_intern = bool(rx(c["intern"]["include"]).search(title)) or (job.get("employment_type") == "intern")
    # Web3 实习太少：额外收兼职 / 初级 / 应届非技术岗（单独打标签）
    entry_level = False
    if not is_intern and web3 and rx(c["web3_entry_level"]).search(title) \
            and not rx(c["intern"]["exclude_title"].replace(r"|^(?!.*(实习|intern)).*兼职", "")).search(title):
        is_intern = entry_level = True
    if not is_intern:
        reasons.append("not_intern")
    elif rx(c["intern"]["exclude_title"]).search(title) and not rx(r"intern|实习").search(title) and not entry_level:
        reasons.append("senior_or_fulltime")

    # 斜杠标题：任何一段是职级岗、且这一段不带实习/兼职 → 排除
    parts = [p for p in re.split(r"\s*[/|｜·]\s*", title) if p.strip()]
    if len(parts) > 1 and any(rx(c["rank_title"]).search(p) and not rx(r"intern|实习|兼职|part[- ]?time").search(p) for p in parts):
        reasons.append("rank_in_title")

    semi = bool(rx(c["technical"]["semi_technical"]).search(title))
    if rx(c["technical"]["exclude_title"]).search(title) and not semi:
        reasons.append("technical")

    family = None
    for fam, pat in c["role_families"].items():
        if rx(pat).search(title):
            family = fam
            break
    if family is None:
        for fam, pat in c["role_families"].items():
            if rx(pat).search(desc[:800]):
                family = fam
                break

    # 写了「实习补贴 / 津贴 / stipend」也算有薪（Mojo 写了「实习补贴」又提到「实习证明」，被误判过）
    if rx(c["unpaid"]).search(blob) and not rx(r"paid internship|带薪|\$\d|¥|元/天|/天|(?<!无)(?<!不提供)补贴|津贴|实习补助|\bstipend").search(blob):
        reasons.append("unpaid")
    for key, pat in (c.get("title_exclude") or {}).items():
        if rx(pat).search(title):
            reasons.append(key)
    for key, pat in c["hard_exclude"].items():
        if rx(pat).search(f"{title}\n{job.get('company','')}\n{desc[:3000]}"):
            reasons.append(key)

    # 远程判断
    pos = bool(rx(c["remote"]["positive"]).search(head)) or job.get("is_remote") is True
    neg = rx(c["remote"]["negative"]).search(head)
    # 地点写的是某个国家/美国城市，且没说全球 → 视为地区限制
    us_loc = rx(r"\b(united states|usa|u\.s\.|us|canada|[A-Z][a-z]+, (CA|NY|WA|TX|MA))\b").search(loc) \
        or rx(r"美国|加拿大|旧金山|纽约|硅谷").search(loc)  # 巡检录入的中文地点：只限美国 / 加拿大境内的远程也算地区限制
    global_ok = rx(r"anywhere|global|worldwide|全球|不限地区").search(head)
    if pos and us_loc and not global_ok:
        neg = True
    if pos and not neg:
        remote = "remote_ok"
    elif pos and neg:
        remote = "region_limited"
    elif rx(r"hybrid").search(head):
        remote = "hybrid"
    elif loc:
        remote = "onsite"
    else:
        remote = "unknown"

    # 签证/工作许可
    visa = job.get("visa") or ""
    if "not required" in visa.lower():
        work_auth = "none_stated"
    elif rx(c["work_auth"]["us_only"]).search(blob) or "us citizen" in visa.lower():
        work_auth = "us_only"
    elif rx(r"sponsor (visas?|h-?1b)|visa sponsorship (is )?available").search(blob):
        work_auth = "sponsors"
    else:
        work_auth = "none_stated"
    if remote == "region_limited" and rx(r"\b(us|usa|united states)\b").search(head):
        work_auth = "us_only" if work_auth == "none_stated" else work_auth

    # 国内线下城市
    city = next((x for x in c["china_cities"] if x.lower() in f"{loc} {title}".lower()), None)

    # 海外线下且不远程：只有在国内城市时保留（5 月后线下页签）
    if remote in ("onsite", "hybrid") and not city:
        reasons.append("overseas_onsite")
    if work_auth == "us_only":
        reasons.append("us_only")
    if remote == "region_limited" and not city:
        reasons.append("region_limited")

    # HR 岗按标题已排除；剩下被归到 hr 的只是描述里提到了招聘，不算 HR 岗
    if family == "hr":
        family = None
    return {
        "keep": not reasons,
        "reasons": reasons,
        "role_family": family or ("semi_tech" if semi else "other"),
        "semi_technical": semi,
        "remote": remote,
        "work_auth": work_auth,
        "china_city": city,
        "sector": sector,
        "entry_level": entry_level,
        # 只有描述里明确写了全球 / 不限地区，才标「全球远程」；国内远程岗不标签证相关的东西
        "remote_scope": "global" if remote == "remote_ok" and rx(
            r"work from anywhere|remote[^.\n]{0,25}(anywhere|worldwide)|(anywhere|worldwide)[^.\n]{0,15}remote|全球远程|不限地区|不限城市|任何地点"
        ).search(head) else None,
    }


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def dump_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
