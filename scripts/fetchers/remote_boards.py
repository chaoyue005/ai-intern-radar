"""海外远程招聘站（2026-12-03 实测）：

- Himalayas 公开搜索接口（/jobs/api/search）：实习多，但大部分限定某个国家；只收不限地区或含英国 / 中国 / 香港的
- We Work Remotely 公开 RSS
- RemoteOK 公开接口（按要求链回原帖、注明来源）

- Jobicy 公开接口（要求注明来源、申请按钮指向原帖）
- Working Nomads 公开接口（exposed_jobs）

不抓：Remotive（robots.txt 禁止程序访问 /api）。
"""
from __future__ import annotations

import html as H
import re
import time
from datetime import datetime, timezone

import requests

from ..common import UA, rx, sources, strip_html

TIMEOUT = 25
INTERN = r"\bintern(ship)?s?\b|part[- ]?time"
OK_REGIONS = r"united kingdom|\buk\b|europe|emea|china|hong kong|asia|apac|worldwide|anywhere|global"


def _region_ok(regions: list[str]) -> bool:
    return not regions or any(rx(OK_REGIONS).search(r or "") for r in regions)


def himalayas(log) -> list[dict]:
    cfg = sources().get("remote_boards", {})
    out, seen = [], set()
    for q in cfg.get("himalayas_queries", ["intern"]):
        for p in range(1, cfg.get("himalayas_pages", 5) + 1):
            r = requests.get("https://himalayas.app/jobs/api/search", params={"q": q, "page": p}, headers=UA, timeout=TIMEOUT)
            if r.status_code != 200:
                log("himalayas_error", f"{q} p{p} {r.status_code}")
                break
            jobs = r.json().get("jobs") or []
            for j in jobs:
                url = j.get("guid") or j.get("applicationLink")
                if not url or url in seen:
                    continue
                seen.add(url)
                if not rx(INTERN).search(j.get("title") or "") and j.get("employmentType") not in ("Intern", "Part Time"):
                    continue
                regions = j.get("locationRestrictions") or []
                if not _region_ok(regions):
                    continue
                ts = int(j.get("pubDate") or 0)
                out.append({
                    "company": j.get("companyName") or "", "title": j.get("title") or "",
                    "apply_url": url, "apply_method": "himalayas", "source": "himalayas",
                    "location": "Remote" + (f" ({', '.join(regions)})" if regions else " (Worldwide)"),
                    "is_remote": True, "description": strip_html(j.get("description") or ""),
                    "posted_at": datetime.fromtimestamp(ts, timezone.utc).date().isoformat() if ts else None,
                    "employment_type": "intern" if j.get("employmentType") == "Intern" or rx(r"intern").search(j.get("title") or "") else None,
                    "company_meta": {"site": f"https://himalayas.app/companies/{j.get('companySlug')}" if j.get("companySlug") else None},
                })
            if len(jobs) < 20:
                break
            time.sleep(1.5)
    log("himalayas_seen", len(seen))
    return out


def weworkremotely(log) -> list[dict]:
    r = requests.get("https://weworkremotely.com/remote-jobs.rss", headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    out, items = [], r.text.split("<item>")[1:]
    for it in items:
        def g(tag):
            m = re.search(rf"<{tag}>(.*?)</{tag}>", it, re.S)
            return H.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", m.group(1))).strip() if m else ""
        full = g("title")                      # 「公司: 职位」
        company, _, title = full.partition(": ")
        if not rx(INTERN).search(title):
            continue
        region = g("region")
        if not _region_ok([region] if region else []):
            continue
        try:
            posted = datetime.strptime(g("pubDate")[:16], "%a, %d %b %Y").date().isoformat()
        except ValueError:
            posted = None
        out.append({"company": company, "title": title or full, "apply_url": g("link"), "apply_method": "weworkremotely",
                    "source": "weworkremotely", "location": f"Remote ({region or 'Anywhere'})", "is_remote": True,
                    "description": strip_html(g("description")), "posted_at": posted})
    log("weworkremotely_seen", len(items))
    return out


def remoteok(log) -> list[dict]:
    r = requests.get("https://remoteok.com/api", headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    rows = [x for x in r.json() if isinstance(x, dict) and x.get("position")]
    out = []
    for x in rows:
        if not rx(INTERN).search(x.get("position") or ""):
            continue
        loc = x.get("location") or ""
        if loc and not _region_ok([loc]):
            continue
        out.append({"company": x.get("company") or "", "title": x["position"], "apply_url": x.get("url"),
                    "apply_method": "remoteok", "source": "remoteok", "location": f"Remote ({loc or 'Worldwide'})",
                    "is_remote": True, "description": strip_html(x.get("description") or ""),
                    "posted_at": (x.get("date") or "")[:10] or None})
    log("remoteok_seen", len(rows))
    return out


def jobicy(log) -> list[dict]:
    seen, out = 0, []
    for ind in ("marketing", "business", "management", "copywriting", "supporting", "seller", "dev"):
        r = requests.get("https://jobicy.com/api/v2/remote-jobs", params={"count": 100, "industry": ind}, headers=UA, timeout=TIMEOUT)
        if r.status_code != 200:
            continue
        rows = r.json().get("jobs", [])
        seen += len(rows)
        for x in rows:
            if not rx(INTERN).search(x.get("jobTitle") or "") or not _region_ok([x.get("jobGeo") or ""]):
                continue
            out.append({"company": x.get("companyName") or "", "title": H.unescape(x["jobTitle"]), "apply_url": x.get("url"),
                        "apply_method": "jobicy", "source": "jobicy", "location": f"Remote ({x.get('jobGeo') or 'Worldwide'})",
                        "is_remote": True, "description": strip_html(x.get("jobDescription") or ""),
                        "posted_at": (x.get("pubDate") or "")[:10] or None})
        time.sleep(1)
    log("jobicy_seen", seen)
    return out


def workingnomads(log) -> list[dict]:
    r = requests.get("https://www.workingnomads.com/api/exposed_jobs/", headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    rows = r.json()
    out = []
    for x in rows:
        if not rx(INTERN).search(x.get("title") or "") or not _region_ok([x.get("location") or ""]):
            continue
        out.append({"company": x.get("company_name") or "", "title": x["title"], "apply_url": x.get("url"),
                    "apply_method": "workingnomads", "source": "workingnomads", "location": f"Remote ({x.get('location') or 'Worldwide'})",
                    "is_remote": True, "description": strip_html(x.get("description") or ""),
                    "posted_at": (x.get("pub_date") or "")[:10] or None})
    log("workingnomads_seen", len(rows))
    return out


def fetch_all(log) -> list[dict]:
    out = []
    for name, fn in (("himalayas", himalayas), ("weworkremotely", weworkremotely), ("remoteok", remoteok),
                     ("jobicy", jobicy), ("workingnomads", workingnomads)):
        try:
            got = fn(log)
            log(f"{name}_got", len(got))
            out += got
        except Exception as e:  # 单个渠道失败不影响其他
            log(f"{name}_failed", str(e)[:200])
    return out
