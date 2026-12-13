"""每日外联清单（流水线 A 的规则部分 + 汇总）。

用法：
  python -m scripts.outreach.run            # 生成 $OUTREACH_PRIVATE_DIR/daily/<日期>.md
  python -m scripts.outreach.run --weekly   # 另外生成 daily/<日期>_weekly.md

对当天定向投递依次做：前置过滤 → 30 天去重 → 渠道判断 → JD–证据匹配。
撰写由 email-writer 在 Claude Code 里交互完成，必须通过 lint + 审稿后用 drafts.save 保存；本脚本只汇总，不发送任何东西。
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date

from ..common import DATA
from . import drafts, evidence, match, people, routing, tracker
from .config import private_path, profile

CH_ZH = {"email": "邮件草稿", "platform_greeting": "平台打招呼语", "official_apply": "官网投递",
         "linkedin_dm": "领英私信", "x_dm": "X 私信"}


def plan(today: date | None = None) -> dict:
    today = today or date.today()
    data = json.loads((DATA / "jobs.json").read_text(encoding="utf-8"))
    jobs = {j["id"]: j for j in data["jobs"]}
    items = evidence.load()
    rows, skipped = [], []
    for jid in data["stats"].get("top_picks", []):
        j = jobs.get(jid)
        if not j:
            continue
        name = j["company"]["name"]
        why = routing.prefilter(j) or tracker.recent_contact(name, today=today)
        if why:
            skipped.append({"job": j, "why": why})
            continue
        r = routing.route(j)
        m = match.match(j, items) if items else None
        rows.append({"job": j, "route": r, "match": m})
    return {"date": today, "rows": rows, "skipped": skipped, "evidence_n": len(items), "crawled_at": data.get("generated_at")}


def render(p: dict) -> str:
    today = p["date"]
    prof = profile()
    L = [f"# 外联清单 {today}", "", "只建草稿，全部由你审核后手动发送。", ""]
    todo = []
    if p["evidence_n"] == 0:
        todo.append("证据库里没有「已确认」的条目：请先打开私有目录的 evidence_bank.md，把属实的经历改成「已确认」。在此之前不生成任何草稿。")
    if not prof.get("name") or not prof.get("link"):
        todo.append("profile.md 里的署名（name、link）还没填。")
    saved = drafts.list_today(today)
    L += ["## 今天已保存的草稿", ""]
    if saved:
        for d in saved:
            where = "已在 Gmail 草稿箱" if d.get("gmail_draft_id") else "仅本地（dry-run）"
            score = (d.get("review") or {}).get("total", "?")
            L.append(f"- {d.get('company')}｜{CH_ZH.get(d.get('kind'), d.get('kind'))}｜审稿 {score}/11｜{where}｜`{d['_path']}`")
    else:
        L.append("- 暂无")
    L += ["", "## 定向投递：渠道与匹配", ""]
    for i, r in enumerate(p["rows"], 1):
        j, rt, m = r["job"], r["route"], r["match"]
        L.append(f"### {i}. {j['company']['name']}｜{j['title']}")
        L.append(f"- 链接：{j.get('apply_url')}")
        L.append(f"- 渠道：**{CH_ZH.get(rt['channel'], rt['channel'])}**（{rt['reason']}）")
        for e in rt["emails"]:
            L.append(f"  - 公开邮箱：{e['email']}（出处：{e['source']}）")
        for x in rt["extra"]:
            L.append(f"  - 另加：{x['reason']}（{x['email']}）")
        if m:
            L.append(f"- 选用证据：{', '.join(m['picks']) or '无'}")
            L.append(f"- 缺口：{'；'.join(m['gaps']) or '无'}")
        L.append("")
    L += ["## 跳过", ""]
    L += [f"- {s['job']['company']['name']}｜{s['job']['title']}：{s['why']}" for s in p["skipped"]] or ["- 无"]
    due = tracker.followups_due(today)
    L += ["", "## 待跟进（发出满 5 个工作日未回复，只跟进一次）", ""]
    L += [f"- {r['company']} {r['person']}｜{r['channel']}｜发出 {r['sent_date']}" for r in due] or ["- 无"]
    pp = [x for x in people.load() if x.get("created_at") == today.isoformat()]
    L += ["", "## 人物（流水线 B）", ""]
    L += [f"- {x['name']}｜{x['title']} @ {x['company']}｜{x['score']['total']} 分｜{x['contact']['channel']}" for x in pp] or ["- 今天没有新人物"]
    L += ["", "## 需要你决定", ""] + ([f"- {t}" for t in todo] or ["- 无"])
    return "\n".join(L) + "\n"


def weekly(today: date | None = None) -> str:
    today = today or date.today()
    rows = [r for r in tracker.read() if r.get("sent_date")]
    L = [f"# 外联周报 {today}", "", f"已发出 {len(rows)} 封 / 条。"]
    if len(rows) < 20:
        L.append("样本少于 20，只记录，不调整打分权重。")
    for dim, key in (("渠道", "channel"), ("人物类型", "target_type"), ("流水线", "pipeline"), ("简历版本", "cv_version")):
        c = Counter(r.get(key) or "未填" for r in rows)
        rep = Counter(r.get(key) or "未填" for r in rows if r.get("reply_date"))
        itv = Counter(r.get(key) or "未填" for r in rows if r.get("reply_type") == "面试" or r.get("status") == "面试")
        L += ["", f"## 按{dim}", "", "| 类别 | 发出 | 回复 | 回复率 | 面试 |", "|---|---|---|---|---|"]
        L += [f"| {k} | {n} | {rep[k]} | {rep[k] / n:.0%} | {itv[k]} |" for k, n in c.most_common()]
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--weekly", action="store_true")
    a = ap.parse_args()
    p = plan()
    f = private_path("daily", f"{p['date']}.md")
    f.write_text(render(p), encoding="utf-8")
    print(f"清单：{f}（{len(p['rows'])} 条待处理，{len(p['skipped'])} 条跳过，已确认证据 {p['evidence_n']} 条）")
    if a.weekly or p["date"].weekday() == 0:
        w = private_path("daily", f"{p['date']}_weekly.md")
        w.write_text(weekly(p["date"]), encoding="utf-8")
        print(f"周报：{w}")


if __name__ == "__main__":
    main()
