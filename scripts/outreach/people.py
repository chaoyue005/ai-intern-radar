"""流水线 B 的代码校验：people-verifier 产出的人物记录，先过这里才能写入私有目录 people.jsonl。

规则（outreach/SPEC_people_discovery.md、schemas/person.schema.json）：
- 每项 AI 成果至少 2 个相互独立的来源（不同网站域名），每个来源都有链接和访问日期；
- 公司融资或规模至少 1 个来源；
- 总分不低于 65，并且等于各分项之和、各分项不超过上限；
- 邮件联系方式必须写明公开出处（不猜邮箱）；
- 每天最多 5 位；30 天内联系过的人或公司不纳入。
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from . import tracker
from .config import private_path

CAPS = {"ai_achievement": 25, "company": 20, "signals": 20, "direction_fit": 15, "evidence_fit": 10, "contactability": 10}
REQUIRED = ["id", "name", "title", "company", "company_evidence", "ai_achievements", "signals", "fit_reason",
            "evidence_ids", "score", "contact", "status", "created_at"]
MIN_SCORE, DAILY_MAX = 65, 5


def _src_ok(s: dict) -> bool:
    return bool(s.get("url")) and bool(s.get("accessed"))


def _host(u: str) -> str:
    h = urlparse(u).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def validate(p: dict) -> list[str]:
    errs = [f"缺字段 {k}" for k in REQUIRED if k not in p]
    if errs:
        return errs
    ce = p["company_evidence"]
    if ce.get("type") not in ("funding", "sme_scale") or not ce.get("sources") or not all(map(_src_ok, ce["sources"])):
        errs.append("公司融资或规模缺少带日期的来源")
    if not p["ai_achievements"]:
        errs.append("没有可核实的 AI 成果")
    for a in p["ai_achievements"]:
        srcs = [s for s in a.get("sources", []) if _src_ok(s)]
        if len({_host(s["url"]) or s["url"] for s in srcs}) < 2:
            errs.append(f"AI 成果「{a.get('claim', '')[:20]}」少于 2 个独立来源")
    sc = p["score"]
    parts = {k: sc.get(k, 0) for k in CAPS}
    for k, cap in CAPS.items():
        if not 0 <= parts[k] <= cap:
            errs.append(f"分项 {k}={parts[k]} 超出 0–{cap}")
    if abs(sum(parts.values()) - sc.get("total", 0)) > 0.01:
        errs.append(f"总分 {sc.get('total')} 不等于分项之和 {sum(parts.values())}")
    if sc.get("total", 0) < MIN_SCORE:
        errs.append(f"总分 {sc.get('total')} 低于 {MIN_SCORE}，不外联")
    c = p["contact"]
    if c.get("channel") not in ("email", "linkedin_dm", "x_dm"):
        errs.append("联系渠道不合法")
    if c.get("channel") == "email" and not (c.get("email") and c.get("email_source_url")):
        errs.append("邮箱没有写明公开出处")
    return errs


def _path(path: Path | None) -> Path:
    return path or private_path("people.jsonl")


def load(path: Path | None = None) -> list[dict]:
    f = _path(path)
    return [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()] if f.exists() else []


def add(candidates: list[dict], today: date | None = None, path: Path | None = None, log_path: Path | None = None) -> dict:
    """校验后按分数取前几位写入；返回 {"added": [...], "rejected": [(name, 原因)]}。"""
    today = today or date.today()
    existing = load(path)
    slots = DAILY_MAX - sum(1 for p in existing if p.get("created_at") == today.isoformat())
    added, rejected = [], []
    for p in sorted(candidates, key=lambda x: -x.get("score", {}).get("total", 0)):
        errs = validate(p)
        dup = tracker.recent_contact(p.get("company", ""), p.get("name", ""), today, log_path)
        if not dup and any(e.get("name") == p.get("name") and e.get("company") == p.get("company") for e in existing):
            dup = "已在人物名单里"
        if dup:
            errs.append(dup)
        if not errs and slots <= 0:
            errs.append(f"今天已满 {DAILY_MAX} 位")
        if errs:
            rejected.append((p.get("name"), errs))
            continue
        added.append(p); slots -= 1
    if added:
        with _path(path).open("a", encoding="utf-8") as fh:
            for p in added:
                fh.write(json.dumps(p, ensure_ascii=False) + "\n")
    return {"added": added, "rejected": rejected}
