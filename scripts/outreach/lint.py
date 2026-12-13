"""规则检查（代码实现，不靠模型判断）。命中任何一条错误就退回。

草稿格式（JSON）：
{
  "kind": "email" | "greeting" | "dm" | "followup",
  "lang": "en" | "zh",
  "to": "公开邮箱（只用于 email）", "to_source": "邮箱出处链接",
  "subject": "...", "body": "...",
  "facts": [{"id": "F1", "text": "...", "url": "...", "accessed": "YYYY-MM-DD"}],
  "evidence_ids": ["E1", "E2"]
}
用法：python -m scripts.outreach.lint 草稿.json
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from . import evidence as ev
from .config import profile

BANNED = [r"hope this (email )?finds you well", r"I'?m reaching out", r"I noticed that", r"figured I'?d reach out",
          r"passionate", r"excited to", r"amazing", r"game-?changer", r"leverage", r"synergy", r"rockstar",
          r"\bexpert\b", r"thoughts\?", r"just following up", r"bumping this", r"—", r"--"]
CALENDAR = re.compile(r"calendly|cal\.com|savvycal|calendar\.app|30[- ]?min", re.I)


def words(s: str) -> int:
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’.-]*", s))


def zh_chars(s: str) -> int:
    return len(re.sub(r"\s", "", s))


def sentences(s: str) -> list[str]:
    return [x.strip() for x in re.split(r"(?<=[.!?。！？])\s+|\n+", s.strip()) if x.strip()]


def numbers(s: str) -> set[str]:
    return {n.rstrip(".,") for n in re.findall(r"\d[\d,.]*\+?%?", s)}


def lint(d: dict, items: list[dict] | None = None, prof: dict | None = None) -> dict:
    """返回 {"ok": bool, "errors": [...], "warnings": [...], "stats": {...}}"""
    items = ev.load() if items is None else items
    prof = profile() if prof is None else prof
    errs, warns = [], []
    kind, lang = d.get("kind", "email"), d.get("lang", "en")
    body, subject = d.get("body", ""), d.get("subject", "")
    sents = sentences(body)
    n_w, n_zh = words(body), zh_chars(body)

    # 1. 长度
    if lang == "en":
        limit = {"email": (60, 125), "followup": (1, 60), "dm": (1, 50)}.get(kind)
        if limit and not (limit[0] <= n_w <= limit[1]):
            errs.append(f"字数 {n_w} 个英文词，不在 {limit[0]}–{limit[1]} 之内")
        if kind == "email" and 100 < n_w <= 125:
            warns.append(f"字数 {n_w}，超过建议的 100 词")
        if kind == "email" and not (3 <= len(sents) <= 6):
            warns.append(f"{len(sents)} 句，建议 3–5 句")
    else:
        cap = {"email": 200, "greeting": 60, "dm": 80, "followup": 120}.get(kind, 200)
        if n_zh > cap:
            errs.append(f"字数 {n_zh}，超过 {cap} 字")

    # 2. 主题行（只对邮件）
    if kind == "email":
        sw = len(subject.split()) if lang == "en" else None
        if not subject:
            errs.append("没有主题行")
        elif lang == "en" and not (3 <= sw <= 5):
            errs.append(f"主题行 {sw} 个词，应为 3–5 个")
        if len(subject) >= 30 and lang == "en":
            errs.append(f"主题行 {len(subject)} 个字符，应少于 30")
        if re.search(r"\d", subject):
            errs.append("主题行里有数字")

    # 3. 第一句写对方，不以 I 开头；第二句是身份句
    if kind in ("email", "dm") and sents:
        if re.match(r"(I|I'm|I’m|我)\b", sents[0]):
            errs.append("第一句以 I / 我 开头，应先写对方")
        if not d.get("facts"):
            errs.append("没有关于对方的事实（第一句需要一条带来源的事实）")
    if kind == "email" and lang == "en":
        ident = (prof.get("identity_en") or "").strip().rstrip(".")
        if not ident:
            errs.append("私有档案 profile.md 里没有 identity_en（身份句）")
        elif ident.lower() not in body.lower():
            errs.append("正文里没有原样使用身份句")

    # 4. 禁用词
    for pat in BANNED:
        if re.search(pat, f"{subject}\n{body}", re.I):
            errs.append(f"禁用表达：{pat}")
    if CALENDAR.search(body):
        errs.append("出现了日历链接或要求 30 分钟")

    # 5. 一个 CTA
    q = body.count("?") + body.count("？")
    if kind in ("email", "dm", "followup") and q != 1:
        errs.append(f"问句 {q} 个，应只有 1 个 CTA 问句")

    # 6. 证据只用「已确认」，最多 2 条
    ok_ids = {e["id"] for e in items}
    used = d.get("evidence_ids") or []
    if len(used) > 2:
        errs.append(f"证明用了 {len(used)} 条，最多 2 条")
    bad = [x for x in used if x not in ok_ids]
    if bad:
        errs.append(f"证据 {bad} 不在证据库「已确认」条目里")

    # 7. 事实可追溯：每条事实要有链接和访问日期；正文里的数字只能来自证据或事实
    for f in d.get("facts") or []:
        if not f.get("url") or not f.get("accessed"):
            errs.append(f"事实 {f.get('id')} 缺来源链接或访问日期")
    allowed = ev.numbers_in([e for e in items if e["id"] in used])
    for f in d.get("facts") or []:
        allowed |= numbers(f.get("text", ""))
    allowed |= numbers(prof.get("identity_en", "") + prof.get("identity_zh", ""))
    stray = sorted(n for n in numbers(body) if n not in allowed and n.rstrip("+%") not in {a.rstrip("+%") for a in allowed})
    if stray:
        errs.append(f"正文数字 {stray} 在证据库和事实表里找不到")

    # 8. 收件邮箱必须是公开的，且写明出处
    if kind == "email" and (not d.get("to") or not d.get("to_source")):
        errs.append("收件邮箱缺失，或没写邮箱的公开出处")

    you = len(re.findall(r"\byou(r|rs)?\b", body, re.I)) + body.count("你") + body.count("您")
    me = len(re.findall(r"\b(I|me|my|we|our)\b", body)) + body.count("我")
    return {"ok": not errs, "errors": errs, "warnings": warns,
            "stats": {"words": n_w, "zh_chars": n_zh, "sentences": len(sents), "questions": q, "you": you, "i_we": me}}


if __name__ == "__main__":
    res = lint(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    print(json.dumps(res, ensure_ascii=False, indent=1))
    sys.exit(0 if res["ok"] else 1)
