"""证据库读取器：只返回用户标为「已确认」的条目。

证据库格式（每条一行）：`E1 | 经历标题 | 具体做了什么、数字 | 已确认`
最后一栏不是「已确认」的（待确认、空、其他），一律不返回。agent 不得自行添加条目。
"""
from __future__ import annotations

import re
from pathlib import Path

from .config import private_path

LINE = re.compile(r"^\s*(E\d+)\s*\|(.+)\|\s*([^|]*?)\s*$")


def load(path: Path | None = None, confirmed_only: bool = True) -> list[dict]:
    f = path or private_path("evidence_bank.md")
    if not f.exists():
        return []
    out = []
    for line in f.read_text(encoding="utf-8").splitlines():
        m = LINE.match(line)
        if not m:
            continue
        eid, middle, status = m.group(1), m.group(2), m.group(3).strip()
        parts = [p.strip() for p in middle.split("|")]
        item = {"id": eid, "title": parts[0], "detail": " | ".join(parts[1:]), "status": status}
        if confirmed_only and status != "已确认":
            continue
        out.append(item)
    return out


def by_id(path: Path | None = None) -> dict[str, dict]:
    return {e["id"]: e for e in load(path)}


def numbers_in(items: list[dict]) -> set[str]:
    """证据里出现过的所有数字（规则检查用：草稿里的数字必须能在这里找到）。"""
    nums = set()
    for e in items:
        nums |= set(re.findall(r"\d[\d,.]*\+?%?", f"{e['title']} {e['detail']}"))
    return {n.rstrip(".,") for n in nums}
