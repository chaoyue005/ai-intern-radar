"""审稿（skill email-review）：11 项打分 + 退回 / 重写 / 需人工处理的决定。

能用代码判断的项目由代码打分（以 lint 结果为准）：1 字数、3 证明 ≤2 条、5 单一 CTA、6 you ≥ I/we、8 主题行、9 禁用词、11 事实可追溯。
需要读懂语义的 2、4、7、10 由 email-reviewer 子 agent 给出（默认不信任撰写者），通过 model_checks 传入；没传入的一律按不通过算。
低于 9/11 或规则检查不通过 → 退回重写；第 2 次重写后仍不通过 → 「需人工处理」。
"""
from __future__ import annotations

from .lint import lint

ITEMS = {
    1: "字数符合标准", 2: "第一句写对方，并且有来源", 3: "最多 2 条证明", 4: "每条证明对应 JD 或对方需求",
    5: "只有一个 CTA，且是问兴趣", 6: "you 不少于 I/we", 7: "用词平实", 8: "主题行简短中性",
    9: "没有套话和禁用词", 10: "没有虚假紧迫感和夸大", 11: "事实都能在事实表或证据库找到",
}
MAX_REWRITES = 2
PASS = 9


def score(draft: dict, model_checks: dict | None = None, items=None, prof=None) -> dict:
    lr = lint(draft, items, prof)
    e = " ".join(lr["errors"])
    st = lr["stats"]
    code = {
        1: "字数" not in e,
        3: "证明用了" not in e,
        5: "问句" not in e and "日历" not in e,
        6: st["you"] >= st["i_we"],
        8: draft.get("kind") != "email" or "主题行" not in e,
        9: "禁用表达" not in e,
        11: "找不到" not in e and "缺来源" not in e and "不在证据库" not in e,
    }
    m = model_checks or {}
    res = {}
    for k, name in ITEMS.items():
        if k in code:
            res[k] = {"item": name, "pass": code[k], "by": "代码"}
        else:
            v = m.get(k) or m.get(str(k)) or {}
            ok = bool(v.get("pass")) if isinstance(v, dict) else bool(v)
            if k == 2 and "第一句" in e:
                ok = False
            res[k] = {"item": name, "pass": ok, "by": "审稿 agent" if k in m or str(k) in m else "未审（按不通过）",
                      "note": v.get("note", "") if isinstance(v, dict) else ""}
    total = sum(v["pass"] for v in res.values())
    return {"total": total, "items": res, "lint": lr, "passed": lr["ok"] and total >= PASS}


def decide(result: dict, attempt: int) -> str:
    """attempt：这是第几版（1 = 初稿）。返回 交付 / 退回重写 / 需人工处理。"""
    if result["passed"]:
        return "交付"
    return "退回重写" if attempt <= MAX_REWRITES else "需人工处理"
