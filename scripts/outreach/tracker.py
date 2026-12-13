"""外联记录（outreach-tracker）：私有目录里的 outreach_log.csv。

- 同一公司或同一人 30 天内已有记录（任何状态）的，跳过并写明原因；
- 发出满 5 个工作日、没有回复也没有跟进过的，列为待跟进（只跟进一次）。
"""
from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path

from .config import private_path

FIELDS = ["date", "pipeline", "target_type", "company", "person", "role_title", "job_id", "channel", "cv_version",
          "email_version", "subject", "draft_path", "review_score", "status", "sent_date", "followup_due",
          "followup_sent", "reply_date", "reply_type", "notes"]
WINDOW = 30


def _path(path: Path | None) -> Path:
    return path or private_path("outreach_log.csv")


def _norm(s: str) -> str:
    return "".join((s or "").lower().split())


def _d(s: str) -> date | None:
    try:
        return date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def read(path: Path | None = None) -> list[dict]:
    f = _path(path)
    if not f.exists():
        return []
    with f.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def append(row: dict, path: Path | None = None) -> None:
    f = _path(path)
    new = not f.exists() or f.stat().st_size == 0
    with f.open("a", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in FIELDS})


def add_workdays(d: date, n: int) -> date:
    while n:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def recent_contact(company: str, person: str = "", today: date | None = None, path: Path | None = None) -> str | None:
    """30 天内联系过（或已经备好草稿）的公司 / 人，返回原因；否则 None。"""
    today = today or date.today()
    c, p = _norm(company), _norm(person)
    for r in read(path):
        when = _d(r.get("sent_date")) or _d(r.get("date"))
        if not when or (today - when).days > WINDOW:
            continue
        if p and _norm(r.get("person")) == p:
            return f"30 天内已联系过此人（{when}，{r.get('status')}）"
        if c and _norm(r.get("company")) == c:
            return f"30 天内已联系过这家公司（{when}，{r.get('status')}）"
    return None


def followups_due(today: date | None = None, path: Path | None = None) -> list[dict]:
    today = today or date.today()
    out = []
    for r in read(path):
        sent = _d(r.get("sent_date"))
        if r.get("status") != "已发送" or not sent or r.get("reply_date") or r.get("followup_sent"):
            continue
        if add_workdays(sent, 5) <= today:
            out.append(r)
    return out
