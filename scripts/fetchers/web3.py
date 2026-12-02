"""Web3 / 加密招聘渠道（2026-12-01 实测可访问）：

- web3.career 实习列表（HTML，按时间倒序）+ 详情页里的 JobPosting 结构化数据（JD 原文、发布时间）
- Dejob（dejob.ai，华语 Web3 招聘平台）公开列表接口

已验证不可用 / 不划算：cryptojobslist（403）、cryptocurrencyjobs.co（实习帖大多半年前）、
remote3（实习页 404）。交易所官网里，币安走 companies.yaml 的 Greenhouse；
欧易、Bybit、Bitget 官网程序访问不到，放进 Chrome 巡检。
"""
from __future__ import annotations

import html as H
import json
import re
import time
from datetime import date, datetime

import requests

from ..common import UA, criteria, rx, sources, strip_html

W3 = "https://web3.career"
DEJOB = "https://dejob.ai/api/worker/topics"
TIMEOUT = 20


def _w3_rows(t: str) -> list[dict]:
    out = []
    for r in t.split('class="job-row-grid table_row"')[1:]:
        href = re.search(r"tableTurboRowClick\(event, '([^']+)'\)", r)
        title = re.search(r"<h2[^>]*>\s*(.*?)\s*</h2>", r, re.S)
        comp = re.search(r"<h3[^>]*>\s*(.*?)\s*</h3>", r, re.S)
        dt = re.search(r'datetime="([^"]+)"', r)
        loc = re.search(r"job-loc-pin>📍</span>(.*?)</span>", r, re.S)
        if href and title:
            out.append({"path": href.group(1), "title": H.unescape(strip_html(title.group(1))),
                        "company": H.unescape(strip_html(comp.group(1))) if comp else "",
                        "posted": dt.group(1)[:10] if dt else None,
                        "loc": strip_html(loc.group(1)) if loc else ""})
    return out


def _w3_detail(s: requests.Session, path: str) -> dict:
    t = s.get(W3 + path, headers=UA, timeout=TIMEOUT).text
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', t, re.S):
        try:
            d = json.loads(m.group(1), strict=False)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("@type") == "JobPosting":
            return d
    return {}


def web3career(log) -> list[dict]:
    cfg = sources()["web3"]
    tech = rx(criteria()["technical"]["exclude_title"])
    s = requests.Session()
    rows, seen_paths = [], set()
    # 实习频道翻几页；初级非技术 / 初级市场 / 初级远程频道各看 1-2 页（Web3 实习太少，用初级岗补充）
    pages = [("/intern-jobs", p, True) for p in range(1, cfg.get("web3career_pages", 4) + 1)]
    pages += [(path, p, False) for path, n in cfg.get("web3career_entry", {}).items() for p in range(1, n + 1)]
    for path, p, is_intern in pages:
        r = s.get(W3 + path, params={"page": p}, headers=UA, timeout=TIMEOUT)
        if r.status_code != 200:
            log("web3career_error", f"{path} {r.status_code}")
            continue
        for row in _w3_rows(r.text):
            if row["path"] not in seen_paths:
                seen_paths.add(row["path"])
                rows.append({**row, "is_intern": is_intern})
        time.sleep(1.5)
    log("web3career_seen", len(rows))
    out = []
    for row in rows:
        if tech.search(row["title"]) or rx(r"\bquant|trad(er|ing)\b|phd").search(row["title"]):
            continue
        try:
            d = _w3_detail(s, row["path"])
        except requests.RequestException:
            continue
        finally:
            time.sleep(1.5)
        desc = strip_html(d.get("description") or "")
        req = d.get("applicantLocationRequirements") or []
        req = req if isinstance(req, list) else [req]
        loc_req = ", ".join(x.get("name", "") for x in req if isinstance(x, dict) and x.get("name"))
        remote = row["loc"].lower().startswith("remote") or d.get("jobLocationType") == "TELECOMMUTE"
        out.append({
            "company": row["company"], "title": row["title"], "apply_url": W3 + row["path"],
            "apply_method": "web3career", "source": "web3career", "sector": "web3",
            # 「可申请地区」只对远程岗有意义；线下岗如果带上 Anywhere 会被误判成远程
            "location": " ".join(filter(None, [row["loc"], f"({loc_req})" if loc_req and remote else ""])),
            "is_remote": True if remote else None, "description": desc,
            "posted_at": (d.get("datePosted") or row["posted"] or "")[:10] or None,
            "employment_type": "intern" if row["is_intern"] else None,
        })
    return out


HASHKEY_FEED = "https://group.hashkey.com/en/category/roles/feed/"


def hashkey(log) -> list[dict]:
    """HashKey 集团（香港持牌交易所）官网职位 RSS。"""
    r = requests.get(HASHKEY_FEED, headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    for it in r.text.split("<item>")[1:]:
        def g(tag):
            m = re.search(rf"<{tag}>(.*?)</{tag}>", it, re.S)
            return H.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", m.group(1))).strip() if m else ""
        body = g("content:encoded") or g("description")
        try:
            posted = datetime.strptime(g("pubDate")[:16], "%a, %d %b %Y").date().isoformat()
        except ValueError:
            posted = None
        title = g("title")
        loc = "Hong Kong" if rx(r"hong kong|香港").search(f"{title} {body[:2000]}") else ""
        out.append({"company": "HashKey", "title": title, "apply_url": g("link"), "apply_method": "ats",
                    "source": "hashkey", "sector": "web3", "location": loc,
                    "is_remote": True if rx(r"\bremote\b").search(title) else None,
                    "description": strip_html(body), "posted_at": posted,
                    "company_meta": {"site": "hashkey.com", "chinese_team": True}})
    log("hashkey_seen", len(out))
    return out


def _dejob_title(x: dict) -> str:
    t = (x.get("positionName") or "").strip()
    wt = x.get("workTypeName") or ""
    if wt == "Intern" and not rx(r"intern|实习").search(t):
        t += "（实习）"
    elif wt == "Part Time" and not rx(r"part|兼职").search(t):
        t += "（兼职）"
    return t


def dejob(log) -> list[dict]:
    cfg = sources()["web3"]
    out, seen = [], 0
    for p in range(1, cfg.get("dejob_pages", 6) + 1):
        r = requests.get(DEJOB, params={"page": p, "limit": 50}, headers=UA, timeout=TIMEOUT)
        if r.status_code != 200:
            log("dejob_error", r.status_code)
            break
        res = (r.json().get("data") or {}).get("results") or []
        seen += len(res)
        for x in res:
            if x.get("status") not in (0, None):
                continue
            title = _dejob_title(x)
            desc = "\n".join(filter(None, [x.get("content"), x.get("content2"), x.get("content3")]))
            remote = (x.get("officeModeName") or "").startswith("Remote")
            pay = ""
            if x.get("minSalary"):
                per = {"per_month": "/月", "per_year": "/年", "per_day": "/天", "per_hour": "/小时"}.get(x.get("payPeriod"), "")
                pay = f"{x['minSalary']}-{x.get('maxSalary') or x['minSalary']} {x.get('currency') or ''}{per}"
            ts = x.get("createTime")
            out.append({
                "company": x.get("company") or "Dejob 招聘方", "title": title,
                "apply_url": x.get("url") or f"https://dejob.ai/jobDetail?id={x.get('topicId')}",
                "apply_method": "dejob", "source": "dejob", "sector": "web3",
                "location": " ".join(filter(None, ["远程" if remote else "", x.get("base") or "", x.get("location") or ""])),
                "is_remote": True if remote else None, "description": desc,
                "company_intro": x.get("companyIntroduction") or "",
                "contact_email": x.get("email") or None, "pay_text": pay,
                "posted_at": date.fromtimestamp(ts / 1000).isoformat() if ts else None,
                "employment_type": "intern" if x.get("workTypeName") == "Intern" else None,
                "views": x.get("viewCount"), "applicants": x.get("applyCount"),
                "company_meta": {"site": x.get("companyWebsite"), "chinese_team": bool(re.search(r"[一-鿿]", desc[:200]))},
            })
        if len(res) < 50:
            break
        time.sleep(4)   # 连续请求太快会被限流（429）
    log("dejob_seen", seen)
    return out


def fetch_all(log) -> list[dict]:
    out = []
    for name, fn in (("web3career", web3career), ("dejob", dejob), ("hashkey", hashkey)):
        try:
            got = fn(log)
            log(f"{name}_got", len(got))
            out += got
        except Exception as e:  # 单个子渠道失败不影响另一个
            log(f"{name}_failed", str(e)[:200])
    return out
