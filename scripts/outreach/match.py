"""JD–证据匹配（skill jd-evidence-match）的规则部分：
1. 从 JD 抽出必须项和加分项；
2. 每一项按「能力主题」和证据库「已确认」条目对应，标 强匹配 / 部分匹配 / 无；
3. 选出 2 条匹配度最高、带数字的证据；
4. 列出缺口（没有证据对应的必须项），只写进每日清单，不写进邮件。

只读取证据库里「已确认」的条目，不引用证据库以外的任何经历。
在 Claude Code 里交互运行时，jd-evidence-matcher 子 agent 可以在此结果上复核、调整，但不能加入证据库以外的内容。
"""
from __future__ import annotations

import re

from . import evidence as ev

TOPICS = {
    "外联/BD": r"外联|触达|\bBD\b|商务|合作|partner|outreach|\bleads?\b|线索|CRM|渠道|KOL|达人|influencer|sales|销售|拓展",
    "社区/活动": r"社区|社群|community|discord|telegram|活动|events?\b|meetup|大使|ambassador",
    "内容/社媒": r"内容|文案|content|写作|撰写|公众号|视频|剪辑|social media|社媒|twitter|\bX\b|小红书|抖音|tiktok|copywrit",
    "增长": r"增长|growth|转化|拉新|回复率|报名|user acquisition|campaign|获客|投放|funnel",
    "调研/竞品": r"调研|研究|竞品|访谈|用户测试|interview|research|competit|洞察|insight|对标",
    "产品": r"产品|product|需求|PRD|测试网|testnet|白皮书|feedback|反馈|用户体验",
    "AI 工具": r"\bAI\b|Grok|GPT|ChatGPT|LLM|大模型|AIGC|智能体|agent|prompt|提示词",
    "Web3": r"web3|crypto|DeFi|区块链|钱包|wallet|\bDAO\b|ETH|链上|加密",
    "数据分析": r"数据|\bdata\b|分析|analytics|复盘|指标|SQL|dashboard|打标签",
    "办公/设计工具": r"Excel|PPT|Word|Canva|\bPS\b|Photoshop|Figma|Notion|透视表",
    "英语/双语": r"英语|英文|English|bilingual|双语|native|fluent",
    "GTM/市场": r"\bGTM\b|go-to-market|市场|marketing|上线|launch|品牌|brand|go to market",
}

MUST_HEAD = re.compile(r"任职要求|岗位要求|职位要求|任职资格|我们希望你|你需要|要求[:：]|requirements|qualifications|what you('ll| will) (need|bring)|you (have|are|bring)|about you|who you are", re.I)
PLUS_HEAD = re.compile(r"加分|优先|更有优势|plus|preferred|nice to have|bonus", re.I)
# 工作方式、薪资、投递方式、联系方式这类信息行不算要求
META = re.compile(r"^(工作方式|工作地点|薪资|待遇|申请对象|简历投递|投递|联系|telegram|微信|邮箱|@|信息来自|地点|base|salary|location|compensation|apply|how to apply)", re.I)
DUTY_HEAD = re.compile(r"岗位职责|工作内容|职位描述|你要做|你将|responsibilit|what you('ll| will) do|the role", re.I)


def topics_of(text: str) -> set[str]:
    return {t for t, pat in TOPICS.items() if re.search(pat, text, re.I)}


def split_jd(desc: str) -> tuple[list[str], list[str]]:
    """把 JD 拆成 (必须项, 加分项)。找不到「要求」段落时，用职责段落代替必须项。"""
    lines = [l.strip(" •·-*\t") for l in re.split(r"[\n；;]|(?<=[。])", desc or "") if l.strip()]
    must, plus, duties, mode = [], [], [], None
    for l in lines:
        if len(l) < 40 and MUST_HEAD.search(l) and not PLUS_HEAD.search(l):
            mode = "must"; continue
        if len(l) < 40 and DUTY_HEAD.search(l):
            mode = "duty"; continue
        if PLUS_HEAD.search(l):
            plus.append(l); continue
        if len(l) < 6 or META.search(l):
            continue
        if mode == "must":
            must.append(l)
        elif mode == "duty":
            duties.append(l)
    if not must:
        must = duties
    return must[:12], plus[:6]


def match(job: dict, items: list[dict] | None = None) -> dict:
    items = ev.load() if items is None else items
    ev_topics = {e["id"]: topics_of(f"{e['title']} {e['detail']}") for e in items}
    must, plus = split_jd(f"{job.get('description') or ''}")
    rows, score = [], {e["id"]: 0 for e in items}
    for kind, lst in (("必须", must), ("加分", plus)):
        for text in lst:
            t = topics_of(text)
            hits = sorted(((len(t & ev_topics[e]), e) for e in ev_topics if t & ev_topics[e]), key=lambda x: -x[0])
            best = hits[0][0] if hits else 0
            ids = [e for n, e in hits if n == best][:2] if hits else []
            for n, e in hits:
                score[e] += n * (2 if kind == "必须" else 1)
            covered = set().union(*(ev_topics[e] for e in ev_topics)) if ev_topics else set()
            rows.append({"jd": text[:120], "type": kind, "topics": sorted(t), "evidence_ids": ids,
                         "missing": sorted(t - covered),
                         "strength": "强匹配" if best >= 2 else ("部分匹配" if best == 1 else "无")})
    by = {e["id"]: e for e in items}
    has_num = lambda e: bool(re.search(r"\d", by[e]["detail"]))
    ranked = sorted((e for e in score if score[e] > 0), key=lambda e: (-score[e], not has_num(e)))
    picks = [e for e in ranked if has_num(e)][:2] or ranked[:2]
    # 缺口：必须项里，整个证据库都覆盖不到的能力主题
    gaps = [f"{r['jd'][:40]}（缺：{'、'.join(r['missing'])}）" for r in rows if r["type"] == "必须" and r["missing"]]
    return {"rows": rows, "picks": picks, "gaps": gaps, "evidence_used": {e: by[e] for e in picks}}


def table(m: dict) -> str:
    out = ["| JD 项 | 类型 | 证据编号 | 匹配度 | 备注 |", "|---|---|---|---|---|"]
    for r in m["rows"]:
        out.append(f"| {r['jd'].replace('|', '/')} | {r['type']} | {','.join(r['evidence_ids']) or '-'} | {r['strength']} | {'、'.join(r['topics'])}{'；缺：' + '、'.join(r['missing']) if r['missing'] else ''} |")
    out.append(f"\n选用证据：{', '.join(m['picks']) or '无（证据库没有已确认条目，或都对不上）'}")
    out.append(f"缺口：{'；'.join(m['gaps']) or '无'}")
    return "\n".join(out)
