"""流水线 A 的前置过滤 + 渠道判断（skill channel-routing），全部是确定的规则，不靠模型。"""
from __future__ import annotations

import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
NO_EMAIL = re.compile(
    r"请勿(发送?|投递)?(邮件|邮箱)|不接受邮件|仅(通过|在).{0,12}(平台|系统|官网)投递|只.{0,6}(平台|系统|官网).{0,4}投递"
    r"|do not (e-?mail|send emails?)|no (direct )?e-?mails?|apply only (through|via)|applications? (are )?only accepted (through|via)", re.I)

PLATFORM = {"shixiseng": "实习僧", "boss": "Boss 直聘", "nowcoder": "牛客", "jike": "即刻", "maimai": "脉脉",
            "dejob": "Dejob", "jobsdb": "JobsDB", "eleduck": "电鸭"}
ATS = {"ashby", "greenhouse", "lever", "workable", "smartrecruiters", "recruitee", "yc", "hashkey"}
SOCIAL = {"linkedin": "领英", "x": "X"}
TARGET_FAMILIES = {"growth", "gtm", "pmm", "marketing", "content", "social", "community", "ops", "bd",
                   "founders_office", "pm", "strategy"}
# 「推荐不准」样本：方向不对的（股权研究、投资研究、行政等）
OFF_TARGET = re.compile(r"股权|投资研究|投研|行业研究|证券|基金|行政|前台|财务|会计|审计|法务|equity research|investment research|admin", re.I)


def _job_text(j: dict) -> str:
    return f"{j.get('title','')}\n{j.get('description') or ''}\n{j.get('company_intro') or ''}"


def public_emails(j: dict) -> list[str]:
    """只用 JD、公司介绍或公司档案里公开写出的邮箱；绝不猜测。"""
    found = []
    for e in [j.get("contact_email"), *EMAIL.findall(_job_text(j))]:
        if e and e.lower() not in {x.lower() for x in found} and not e.lower().endswith((".png", ".jpg")):
            found.append(e)
    return found


def prefilter(j: dict) -> str | None:
    """不合格就返回原因（写进每日清单），合格返回 None。"""
    if j.get("sector") not in ("ai", "web3"):
        return "推荐不准：不是 AI 相关公司"
    if j.get("role_family") not in TARGET_FAMILIES or OFF_TARGET.search(j.get("title", "")):
        return f"推荐不准：方向不是目标方向（{j.get('role_family')}）"
    if j.get("lane") != "remote" or j.get("remote") != "remote_ok":
        return "不支持远程（只接受远程）"
    loc = j.get("location") or ""
    # 远程但写了地区：括号里的地区列表，或「国家 - Remote」。不含英国 / 中国 / 全球的，说明用户所在地不在范围内
    ok_region = r"worldwide|anywhere|global|united kingdom|\buk\b|europe|emea|china|hong kong|asia|apac|远程|全国"
    region = loc[loc.index("(") + 1:] if "(" in loc else (loc.split(" - ")[0] if re.search(r"\s-\s*remote", loc, re.I) else "")
    if region and not re.search(ok_region, region, re.I):
        return f"远程但限定地区（{region.strip(' )')[:30]}）"
    if j.get("work_auth") == "us_only" or re.search(r"\bUS only\b|Remote \(US\)|authorized to work in the (US|United States)", _job_text(j), re.I):
        return "要求当地工作许可"
    if re.search(r"\bunpaid\b|无薪|不提供薪资|无补贴", _job_text(j), re.I):
        return "无薪"
    return None


def route(j: dict) -> dict:
    """按顺序匹配，命中即停。返回 channel、reason、emails（每个邮箱都写明出处）、extra。"""
    src = j.get("source") or ""
    text = _job_text(j)
    emails = public_emails(j)
    company_email = (j.get("company") or {}).get("apply_email")
    if NO_EMAIL.search(text):
        return {"channel": "platform_greeting", "reason": "JD 写明不要发邮件 / 只通过平台投递", "emails": [], "extra": []}
    if emails:
        return {"channel": "email", "reason": "JD 或公司介绍里公开了邮箱",
                "emails": [{"email": e, "source": j.get("apply_url")} for e in emails], "extra": []}
    if src in PLATFORM:
        extra = [{"channel": "email", "reason": "官网公开了创始人或招聘负责人邮箱", "email": company_email}] if company_email else []
        return {"channel": "platform_greeting", "reason": f"{PLATFORM[src]} 平台岗位，用平台打招呼", "emails": [], "extra": extra}
    if src in ATS:
        extra = [{"channel": "email", "reason": "官网公开了联系邮箱，加一封补充邮件", "email": company_email}] if company_email else []
        return {"channel": "official_apply", "reason": "招聘系统岗位：请在官方页面投递", "emails": [], "extra": extra}
    if src in SOCIAL:
        return {"channel": f"{src}_dm", "reason": f"{SOCIAL[src]} 招聘帖：准备私信或评论区回复草稿，由你手动发", "emails": [], "extra": []}
    return {"channel": "official_apply", "reason": f"来源 {src}：请在原帖页面投递", "emails": [], "extra": []}
