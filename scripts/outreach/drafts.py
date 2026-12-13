"""保存草稿。只建草稿，没有任何发送功能。

- 默认（dry-run）：写成私有目录 drafts/ 下的 <日期>_<公司>_<类型>.json 和 .eml（邮件）。
- 真实 Gmail 草稿：在 Claude Code 里由 Gmail 连接器的 create_draft 完成（只建草稿，绝不调用 send）。
  这个模块只负责准备好收件人、主题、正文，并在 JSON 里记录 gmail_draft_id。
- 保存前必须通过 lint；审稿结果一并写进 JSON。
"""
from __future__ import annotations

import json
import re
from datetime import date
from email.message import EmailMessage
from pathlib import Path

from .config import private_path
from .lint import lint


class DraftRejected(ValueError):
    pass


def _slug(s: str) -> str:
    return re.sub(r"[^\w一-鿿]+", "-", s or "x").strip("-")[:40] or "x"


def save(draft: dict, review: dict | None = None, today: date | None = None, items=None, prof=None) -> Path:
    res = lint(draft, items, prof)
    if not res["ok"]:
        raise DraftRejected("；".join(res["errors"]))
    today = today or date.today()
    base = private_path("drafts", f"{today}_{_slug(draft.get('company', ''))}_{draft.get('kind', 'email')}")
    out = {**draft, "lint": res, "review": review, "saved_at": today.isoformat(), "gmail_draft_id": None, "sent": False}
    base.with_suffix(".json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    if draft.get("kind") == "email":
        m = EmailMessage()
        m["To"], m["Subject"] = draft["to"], draft["subject"]
        m.set_content(draft["body"])
        base.with_suffix(".eml").write_bytes(bytes(m))
    return base.with_suffix(".json")


def mark_gmail(json_path: Path, draft_id: str) -> None:
    """Gmail 连接器建好草稿后，记录草稿 id（仍是草稿，未发送）。"""
    d = json.loads(json_path.read_text(encoding="utf-8"))
    d["gmail_draft_id"] = draft_id
    json_path.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def list_today(today: date | None = None) -> list[dict]:
    today = today or date.today()
    out = []
    for f in sorted(private_path("drafts").glob(f"{today}_*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        d["_path"] = str(f)
        out.append(d)
    return out
