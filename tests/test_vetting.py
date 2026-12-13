"""靠谱度、中小厂分类、定向投递门槛的规则测试。"""
import unittest

from scripts import pipeline as P


def rec(name, **kw):
    c = {"name": name, "tier": "C", "big_tech": False, "chinese_team": True, "size": None, "funding_text": None,
         "one_liner": None, "site": None}
    c.update(kw.pop("company", {}))
    r = {"id": name + kw.get("title", "x"), "title": "增长运营实习生", "source": "shixiseng", "lane": "remote",
         "role_family": "growth", "sector": "ai", "china_city": None, "company_intro": "", "description": "",
         "pay": {}, "posted_at": None, "first_seen": "2026-12-12", "entry_level": False, "semi_technical": False,
         "company": c}
    r.update(kw)
    r["company"]["trust"] = P.trust_of(r)
    r["list"] = P.list_of(r)
    return r


class TrustTest(unittest.TestCase):
    def test_vetted_company_uses_dossier(self):
        r = rec("Meshy", source="ashby", company={"chinese_team": False})
        self.assertEqual(r["company"]["trust"]["level"], "high")
        self.assertTrue(r["company"]["trust"]["vetted"])
        self.assertTrue(r["company"]["trust"]["sources"])

    def test_unvetted_never_high(self):
        r = rec("某某智能", company={"funding_text": "B轮", "size": "50-150人"})
        self.assertIn(r["company"]["trust"]["level"], ("unverified", "mid"))

    def test_small_unfunded_is_low(self):
        r = rec("小工作室", company={"funding_text": "未融资", "size": "15-50人"})
        self.assertEqual(r["company"]["trust"]["level"], "low")

    def test_bigtech_remote_post_on_platform_is_unverified(self):
        r = rec("网易元气", company={"big_tech": True})
        self.assertEqual(r["company"]["trust"]["level"], "unverified")
        r = rec("网易", lane="china_onsite", china_city="北京", company={"big_tech": True})
        self.assertEqual(r["company"]["trust"]["level"], "high")

    def test_every_job_has_a_level(self):
        for r in (rec("无名公司"), rec("Meshy"), rec("字节跳动", company={"big_tech": True}, lane="china_onsite")):
            self.assertIn(r["company"]["trust"]["level"], P.RATING_ZH)


class ListTest(unittest.TestCase):
    def test_sme(self):
        self.assertEqual(rec("帆软软件")["list"], "sme")
        self.assertEqual(rec("某消费品牌", sector=None, company={"size": "150-500人"})["list"], "sme")
        self.assertEqual(rec("某 AI 公司", company={"size": "150-500人", "funding_text": "不需要融资"})["list"], "sme")
        self.assertEqual(rec("某 AI 初创", company={"size": "15-50人", "funding_text": "天使轮"})["list"], "startup")

    def test_large_is_bigtech(self):
        self.assertEqual(rec("某集团", company={"size": "2000人以上"})["list"], "bigtech")


class PicksTest(unittest.TestCase):
    def test_only_high_or_mid_and_relevant(self):
        rows = [rec("Meshy", source="ashby", company={"chinese_team": False}),
                rec("帆软软件"), rec("脉脉", lane="china_onsite", china_city="北京"),
                rec("HOTCOIN", sector="web3"), rec("啾啾科技"), rec("PicWiz AI"),
                rec("Amber Group", sector="web3", lane="china_onsite", china_city="香港"),
                rec("长桥证券", title="一级股权项目研究实习生", lane="china_onsite", china_city="深圳")]
        picks = P.top_picks(rows)
        names = [r["company"]["name"] for r in picks]
        for r in picks:
            self.assertIn(r["company"]["trust"]["level"], ("high", "mid"))
        for bad in ("HOTCOIN", "啾啾科技", "PicWiz AI", "长桥证券"):
            self.assertNotIn(bad, names)
        self.assertIn("Meshy", names)


if __name__ == "__main__":
    unittest.main()
