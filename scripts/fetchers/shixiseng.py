"""实习僧：低频关键词查询。页面用自定义字体混淆数字/部分汉字，用字体 cmap 还原。

每天每个关键词只看前 N 页，请求之间有间隔；遇到异常状态码立即停止，不尝试绕过。
"""
from __future__ import annotations

import html
import io
import logging
import re
import time

import requests
from fontTools.ttLib import TTFont

from datetime import date, timedelta

from ..common import DATA, UA, criteria, dump_json, load_json, rx, sources, strip_html, today

BASE = "https://www.shixiseng.com"
logging.getLogger("fontTools").setLevel(logging.ERROR)


class NotFound(Exception):
    """单个岗位页 404（岗位已删除），跳过即可，不算渠道失败。"""


class Blocked(Exception):
    pass


def _decode(s: requests.Session, text: str) -> str:
    m = re.search(r"url\((/interns/iconfonts/file\?rand=[0-9.]+)\)", text)
    mapping = {}
    if m:
        f = TTFont(io.BytesIO(s.get(BASE + m.group(1), headers=UA, timeout=20).content))
        mapping = {k: chr(int(v[3:], 16)) for k, v in f.getBestCmap().items() if v.startswith("uni")}
    text = html.unescape(text)
    return "".join(mapping.get(ord(ch), ch) for ch in text)


def _get(s: requests.Session, url: str, **kw) -> str:
    for attempt in range(3):   # 网络抖动重试，间隔逐渐拉长
        try:
            r = s.get(url, headers=UA, timeout=20, **kw)
            break
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))
    if r.status_code in (404, 410):
        raise NotFound(url)
    if r.status_code != 200 or "captcha" in r.url:
        raise Blocked(f"{r.status_code} {r.url}")
    return _decode(s, r.text)


def parse_list(t: str) -> list[tuple]:
    """按 data-intern-id 切块，每块独立用简单正则取字段（避免大正则回溯卡死）。"""
    out = []
    chunks = t.split('data-intern-id="')[1:]
    for ch in chunks:
        ch = ch[:6000]
        iid = ch[: ch.find('"')]
        def g(pat):
            m = re.search(pat, ch, re.S)
            return strip_html(m.group(1)) if m else ""
        title = g(r'class="title ellipsis font"[^>]*>([^<]*)</a>')
        pay = g(r'class="day font"[^>]*>([^<]*)</span>')
        city = g(r'class="city ellipsis"[^>]*>([^<]*)</span>')
        fonts = re.findall(r'<span class="font"[^>]*>([^<]*)</span>', ch)
        days = strip_html(fonts[0]) if len(fonts) > 0 else ""
        months = strip_html(fonts[1]) if len(fonts) > 1 else ""
        company = g(r'intern-detail__company[^>]*>\s*<p[^>]*>\s*<a title="([^"]*)"')
        if iid.startswith("inn_") and title:
            out.append((iid, title, pay, city, days, months, company))
    return out


def _field(t: str, cls: str) -> str:
    m = re.search(rf'class="{cls}[^"]*"[^>]*>(.*?)</', t, re.S)
    return strip_html(m.group(1)) if m else ""


def detail(s: requests.Session, iid: str) -> dict:
    t = _get(s, f"{BASE}/intern/{iid}")
    desc = ""
    m = re.search(r'class="job_detail"[^>]*>(.*?)</div>\s*</div>', t, re.S)
    if m:
        desc = strip_html(m.group(1))
    comp_intro = ""
    m = re.search(r'class="com-detail"[^>]*>(.*?)</div>', t, re.S)
    if m:
        comp_intro = strip_html(m.group(1))
    deadline = re.search(r"截止日期[:：]\s*(\d{4}-\d{2}-\d{2})", t)
    refresh = re.search(r'class="job_date[^"]*"[^>]*>.*?(\d{4}-\d{2}-\d{2}|\d+天前|今天|昨天)', t, re.S)
    # 页面内嵌数据里有公司规模、投递人数、融资阶段（有的公司不填）
    scale = re.search(r'i\.scale="([^"]*)"', t)
    delivered = re.search(r"i\.delivered_num=(\d+)", t)
    stock = re.search(r'i\.stock_status="([^"]+)"', t)
    return {
        "description": desc, "company_intro": comp_intro,
        "scale": scale.group(1) if scale else "", "applicants": int(delivered.group(1)) if delivered else None,
        "stock_status": stock.group(1) if stock else "",
        "deadline": deadline.group(1) if deadline else None,
        "refreshed": refresh.group(1) if refresh else None,
        "offline": "已下线" in t or "职位已关闭" in t,
        "remote_flag": bool(re.search(r'class="job_good_list"[^>]*>(?:(?!</div>).)*远程', t, re.S))
        or bool(re.search(r"远程实习|全远程|线上实习|居家办公", desc)),
    }


EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
REMOTE_HINT = re.compile(r"远程|线上|居家|在家")
DETAIL_CACHE = DATA / "raw" / "shixiseng_details.json"


def _queries(cfg) -> list[tuple[str, str, int, str]]:
    """(关键词, 城市, 页数, 用途)。岗位族关键词按每个线下城市查；AI / 远程 / Web3 关键词查全国。"""
    q = []
    for kw in cfg.get("family_keywords", []):
        for city in cfg.get("cities", []):
            q.append((kw, city, 1, "city"))
    for kw in cfg.get("keywords", []):
        q.append((kw, "全国", cfg.get("pages_per_keyword", 2), "ai"))
    for kw in cfg.get("remote_keywords", []):
        q.append((kw, "全国", cfg.get("pages_per_keyword", 2), "remote"))
    for kw in cfg.get("web3_keywords", []):
        q.append((kw, "全国", cfg.get("pages_per_keyword", 2), "web3"))
    return q


def fetch_all(log) -> list[dict]:
    cfg = sources()["shixiseng"]
    s = requests.Session()
    tech = rx(criteria()["technical"]["exclude_title"])
    target = set(cfg.get("cities", []))
    seen: dict[str, dict] = {}
    cache = load_json(DETAIL_CACHE, {})
    t_today = today()
    try:
        for kw, city, pages, kind in _queries(cfg):
            for page in range(1, pages + 1):
                try:
                    t = _get(s, f"{BASE}/interns", params={"keyword": kw, "city": city, "page": page})
                except requests.RequestException as e:
                    log("shixiseng_query_error", f"{kw}/{city}: {str(e)[:80]}")
                    break
                items = parse_list(t)
                for iid, title, pay, loc, days, months, company in items:
                    title = strip_html(title)
                    if iid in seen or tech.search(title):
                        continue
                    seen[iid] = {"title": title, "pay_text": strip_html(pay), "city": strip_html(loc),
                                 "days": strip_html(days), "months": strip_html(months),
                                 "company": strip_html(company), "kw": kw, "kind": kind}
                time.sleep(cfg.get("delay_seconds", 2.5))
                if len(items) < 10:
                    break
        log("shixiseng_candidates", len(seen))

        # 只为可能保留的岗位打开详情：目标城市，或来自远程 / AI / Web3 关键词，或标题写了远程
        def worth(it):
            return any(c in it["city"] for c in target) or it["kind"] != "city" or REMOTE_HINT.search(it["title"])
        todo = [(iid, it) for iid, it in seen.items() if worth(it)]
        out, opened = [], 0
        for iid, it in todo:
            c = cache.get(iid)
            fresh = c and c.get("fetched", "") >= str(date.today() - timedelta(days=7))
            # 旧缓存没有公司规模：名额够就重新打开补上，名额不够就先用旧的
            if fresh and ("scale" in c["d"] or opened >= cfg.get("max_details", 600)):
                d = c["d"]       # 7 天内看过详情：列表里还在，就视为仍在招，直接复用
            else:
                if opened >= cfg.get("max_details", 600):
                    continue
                opened += 1
                try:
                    d = detail(s, iid)
                except NotFound:
                    log("shixiseng_skipped_404", iid)
                    continue
                except requests.RequestException:
                    continue
                finally:
                    time.sleep(cfg.get("delay_seconds", 2.5))
                cache[iid] = {"fetched": t_today, "d": d}
            cache[iid]["seen"] = t_today
            if d["offline"]:
                continue
            loc = it["city"] + (" 远程" if d["remote_flag"] else "")
            m = EMAIL.search(d["description"])
            out.append({
                "company": it["company"], "title": it["title"],
                "apply_url": f"{BASE}/intern/{iid}", "apply_method": "shixiseng", "source": "shixiseng",
                "location": loc, "description": d["description"], "company_intro": d["company_intro"],
                "deadline": d["deadline"], "contact_email": m.group(0) if m else None,
                "pay_text": it["pay_text"], "days_text": it["days"], "months_text": it["months"],
                "posted_at": d["refreshed"] if d["refreshed"] and d["refreshed"][:2] == "20" else None,
                "employment_type": "intern", "is_remote": d["remote_flag"] or None,
                # 只看标题、公司名、公司介绍判断 Web3（正文顺带提到「区块链」不算）
                "sector": "web3" if it["kind"] == "web3" and rx(criteria()["sector"]["web3"]).search(
                    f"{it['title']} {it['company']} {d['company_intro']}") else None,
                "applicants": d.get("applicants"),
                "company_meta": {"one_liner": d["company_intro"][:120], "chinese_team": True,
                                 "size": d.get("scale") or None, "funding_text": d.get("stock_status") or None},
            })
        log("shixiseng_details_opened", opened)
        return out
    except Blocked as e:
        log("shixiseng_blocked", str(e))
        return []
    finally:
        # 14 天没在列表里出现过的详情缓存清掉
        cut = str(date.today() - timedelta(days=14))
        dump_json(DETAIL_CACHE, {k: v for k, v in cache.items() if v.get("seen", v.get("fetched", "")) >= cut})
