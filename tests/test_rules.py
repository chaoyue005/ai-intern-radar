"""用交接文档第 11 节的「已失效」例子和种子岗位测试过滤逻辑。运行：python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.common import classify, company_index  # noqa: E402
from scripts.pipeline import _company, _lane, company_reject, freshness_status  # noqa: E402


def job(title, desc="", loc="", company="X", **kw):
    return {"title": title, "description": desc, "location": loc, "company": company, **kw}


class FilterOut(unittest.TestCase):
    def test_meshy_us_only(self):
        c = classify(job("Community Intern", "Remote (US). Must be authorized to work in the United States.", "Remote - US"))
        self.assertFalse(c["keep"])
        self.assertIn("us_only", c["reasons"])

    def test_openart_bay_area_onsite(self):
        c = classify(job("Early Adopter Intern", "This role is on-site in our Bay Area office.", "San Francisco"))
        self.assertFalse(c["keep"])

    def test_clay_unpaid_ambassador(self):
        c = classify(job("Clay Ambassador", "This is an unpaid volunteer ambassador program."))
        self.assertIn("unpaid", c["reasons"])

    def test_blocked_companies(self):
        idx = company_index()
        for name in ["冰创未来", "LockedIn AI"]:
            self.assertTrue(_company(job("运营实习", company=name), idx)["blocked"], name)

    def test_big_tech_kept_but_tagged(self):
        # 2026-12-01 起不限于 AI 初创：大厂照样收，只打标签、排序靠后
        idx = company_index()
        for name in ["字节跳动", "百度", "小红书"]:
            comp = _company(job("运营实习", company=name), idx)
            self.assertTrue(comp["big_tech"], name)
            self.assertNotIn("big_tech", company_reject(comp), name)
        self.assertEqual(company_reject(_company(job("运营实习", company="FORMAS.AI"), idx)), [])

    def test_part_time_not_intern(self):
        c = classify(job("月薪3000起｜招聘海外短视频运营的兼职伙伴（AI短剧·远程兼职）", "在校生可", "远程"))
        self.assertFalse(c["keep"])
        self.assertTrue(classify(job("AI 内容运营实习生（可兼职）", "远程", "远程"))["keep"])

    def test_eleduck_anonymous_skipped(self):
        from scripts.fetchers.eleduck import ANON, _poster
        self.assertEqual(_poster({"user": {"nickname": "138****1234"}}), ANON)

    def test_30_day_rule(self):
        from datetime import date, timedelta
        old = str(date.today() - timedelta(days=40))
        # 超过 30 天：即使今天在原渠道还能看到，也不展示
        self.assertNotEqual(freshness_status(old, None, None, str(date.today())), "open")
        self.assertEqual(freshness_status(str(date.today() - timedelta(days=29)), None, None, str(date.today())), "open")

    def test_rally_zombie(self):
        self.assertEqual(freshness_status("2020-01-01", None, None, "2020-01-01"), "zombie")

    def test_deadline_passed_closed(self):  # 石墨文档、极群
        self.assertEqual(freshness_status("2026-10-01", None, "2026-11-01", "2026-11-01"), "closed")

    def test_technical_titles(self):
        for t in ["Software Engineer Intern", "Research Intern", "SWE Fellow", "算法实习生", "Applied Researcher Intern"]:
            self.assertIn("technical", classify(job(t))["reasons"], t)

    def test_fulltime_not_intern(self):
        self.assertIn("not_intern", classify(job("Growth Marketing Manager"))["reasons"])

    def test_international_not_intern(self):
        self.assertIn("not_intern", classify(job("International Growth Lead"))["reasons"])

    def test_web3_now_its_own_list(self):
        c = classify(job("Community Intern", "Join our web3 crypto community. Remote anywhere."))
        self.assertTrue(c["keep"])
        self.assertEqual(c["sector"], "web3")

    def test_web3_only_intern_or_part_time(self):
        # 2026-12-03 用户要求：Web3 只收实习或兼职
        c = classify(job("Business Development（兼职）", "crypto exchange, remote", "Remote", company="Bridge", sector="web3"))
        self.assertTrue(c["keep"]); self.assertTrue(c["entry_level"])
        for t in ["Operations Specialist", "Fund Review Specialist", "Operations Associate", "Junior Marketing Executive"]:
            self.assertFalse(classify(job(t, "crypto exchange, remote", "Remote", sector="web3"))["keep"], t)
        self.assertFalse(classify(job("Senior Product Designer", "web3 remote", "Remote", sector="web3"))["keep"])
        self.assertFalse(classify(job("Junior Backend Engineer", "web3 remote", "Remote", sector="web3"))["keep"])

    def test_slash_title_with_rank(self):
        c = classify(job("Governance Intern / Business Manager", "crypto, remote", "Remote", company="Bybit", sector="web3"))
        self.assertIn("rank_in_title", c["reasons"])
        self.assertTrue(classify(job("Product Manager Intern / 产品经理实习", "AI 远程", "远程"))["keep"])
        self.assertTrue(classify(job("海外内容运营实习生｜AIGC", "远程", "远程"))["keep"])

    def test_phd_only(self):
        self.assertFalse(classify(job("行业研究实习生（博士）", "", "深圳", company="前海方舟"))["keep"])
        self.assertFalse(classify(job("战略研究实习生", "要求：博士研究生在读", "上海"))["keep"])
        self.assertTrue(classify(job("战略研究实习生", "硕士及以上，博士优先", "上海"))["keep"])

    def test_web3_not_from_passing_mention(self):
        c = classify(job("消费投资实习生", "关注消费、科技等赛道，偶尔涉及区块链项目", "上海", company="贝塔斯曼"))
        self.assertNotEqual(c["sector"], "web3")

    def test_hong_kong_onsite_allowed(self):
        c = classify(job("Marketing Intern", "Hong Kong office", "Hong Kong SAR"))
        self.assertTrue(c["keep"]); self.assertEqual(c["china_city"], "Hong Kong")

    def test_mba(self):
        self.assertFalse(classify(job("Investment Banking - AI Research (MBA Intern)", "Remote"))["keep"])


class KeepIn(unittest.TestCase):
    def test_remote_gtm(self):
        c = classify(job("GTM Growth Ops Intern", "Fully remote, work from anywhere.", "Remote"))
        self.assertTrue(c["keep"], c)
        self.assertEqual(_lane(c), "remote")
        self.assertEqual(c["role_family"], "growth")

    def test_chinese_remote(self):
        c = classify(job("海外社媒运营实习生", "全远程，每周 4 天", "北京 远程"))
        self.assertTrue(c["keep"], c)
        self.assertEqual(_lane(c), "remote")

    def test_china_onsite(self):
        c = classify(job("AI 产品运营实习生", "坐班，每周 5 天", "上海"))
        self.assertTrue(c["keep"], c)
        self.assertEqual(_lane(c), "china_onsite")

    def test_hr_roles_removed(self):
        for t in ["HR实习生", "招聘实习生", "Recruiting Intern", "HR Operations Specialist", "人力资源实习"]:
            self.assertIn("hr_role", classify(job(t, "", "上海"))["reasons"], t)
        self.assertNotIn("hr_role", classify(job("达人招募实习", "", "上海"))["reasons"])
        self.assertNotIn("hr_role", classify(job("Influencer Recruitment Intern", "Remote anywhere", "Remote"))["reasons"])

    def test_allowance_counts_as_paid(self):
        c = classify(job("Web3 社区运营实习", "远程。提供有竞争力的实习补贴，可开实习证明。", "远程", sector="web3"))
        self.assertNotIn("unpaid", c["reasons"])
        self.assertIn("unpaid", classify(job("运营实习", "无补贴，可开实习证明", "上海"))["reasons"])

    def test_market_bd_not_technical(self):
        self.assertNotIn("technical", classify(job("市场开发实习生", "", "深圳"))["reasons"])

    def test_devrel_semi_technical(self):
        c = classify(job("DevRel Intern", "remote anywhere", "Remote"))
        self.assertTrue(c["semi_technical"])
        self.assertTrue(c["keep"], c)

    def test_seed_tiers(self):
        idx = company_index()
        self.assertEqual(_company(job("x", company="Simular"), idx)["tier"], "A")
        self.assertEqual(_company(job("x", company="词擎聚联"), idx)["tier"], "B")
        self.assertEqual(_company(job("x", company="麦汐"), idx)["tier"], "C")


if __name__ == "__main__":
    unittest.main()


class Dedup(unittest.TestCase):
    def test_query_id_urls_not_merged(self):
        import re as _re
        clean = lambda u: _re.sub(r"[?&](utm_[a-z]+|ref|source|gh_src|lever-source)=[^&]*", "", u).rstrip("/?&")
        self.assertNotEqual(clean("https://dejob.ai/jobDetail?id=1"), clean("https://dejob.ai/jobDetail?id=2"))
        self.assertEqual(clean("https://x.com/job/1?utm_source=a"), clean("https://x.com/job/1"))
