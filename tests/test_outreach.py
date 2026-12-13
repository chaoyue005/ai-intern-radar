"""外联模块的规则测试。全部用虚构数据，不读私有目录。"""
import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path

from scripts.outreach import lint, review, routing, tracker, people

ITEMS = [
    {"id": "E1", "title": "社团外联", "detail": "联系 120 家公司，拿到 15 家赞助", "status": "已确认"},
    {"id": "E2", "title": "内容运营", "detail": "写了 30 篇推文，阅读量 5k", "status": "已确认"},
]
PROF = {"identity_en": "Business student, available to start remotely now"}
FACT = [{"id": "F1", "text": "Acme launched its agent builder in May", "url": "https://acme.example/blog", "accessed": "2026-12-13"}]


def good():
    body = ("Your agent builder launch in May looks like it is pulling in a lot of new teams. "
            "Business student, available to start remotely now. "
            "For a student society I contacted 120 companies and secured 15 sponsors, and I wrote 30 posts that reached 5k readers. "
            "That outreach and content work maps closely to your growth intern role, where you need someone to run outbound and write launch content for your users. "
            "Would you be open to a short chat about the growth intern role?")
    return {"kind": "email", "lang": "en", "to": "jobs@acme.example", "to_source": "https://acme.example/careers",
            "subject": "Acme agent builder growth", "body": body, "facts": FACT, "evidence_ids": ["E1", "E2"]}


class LintTest(unittest.TestCase):
    def check(self, d):
        return lint.lint(d, ITEMS, PROF)

    def test_good_passes(self):
        r = self.check(good())
        self.assertTrue(r["ok"], r["errors"])

    def test_bad_drafts(self):
        cases = {
            "字数": lambda d: d.update(body=d["body"] + " Extra words here." * 20),
            "禁用表达：passionate": lambda d: d.update(body=d["body"].replace("closely", "closely and I am passionate")),
            "禁用表达：—": lambda d: d.update(body=d["body"].replace(", and I wrote", " — and I wrote")),
            "问句": lambda d: d.update(body=d["body"] + " Any thoughts on timing?"),
            "不在证据库": lambda d: d.update(evidence_ids=["E1", "E9"]),
            "找不到": lambda d: d.update(body=d["body"].replace("120", "300")),
            "第一句": lambda d: d.update(body="I saw your launch. " + d["body"]),
            "缺来源": lambda d: d.update(facts=[{"id": "F1", "text": "x"}]),
            "公开出处": lambda d: d.update(to_source=""),
            "主题行": lambda d: d.update(subject="Hi"),
        }
        for key, mutate in cases.items():
            d = good(); mutate(d)
            r = self.check(d)
            self.assertFalse(r["ok"], key)
            self.assertTrue(any(key in e for e in r["errors"]), (key, r["errors"]))

    def test_greeting_length(self):
        d = {"kind": "greeting", "lang": "zh", "body": "做过社团外联" * 15}
        self.assertFalse(self.check(d)["ok"])


class ReviewTest(unittest.TestCase):
    MODEL_OK = {2: True, 4: True, 7: True, 10: True}

    def test_good_delivered(self):
        r = review.score(good(), self.MODEL_OK, ITEMS, PROF)
        self.assertEqual(r["total"], 11)
        self.assertEqual(review.decide(r, 1), "交付")

    def test_missing_model_review_fails(self):
        r = review.score(good(), None, ITEMS, PROF)
        self.assertLess(r["total"], 9)

    def test_rewrite_then_manual(self):
        d = good(); d["body"] += " I am passionate about this."
        r = review.score(d, self.MODEL_OK, ITEMS, PROF)
        self.assertEqual(review.decide(r, 1), "退回重写")
        self.assertEqual(review.decide(r, 3), "需人工处理")


class RoutingTest(unittest.TestCase):
    base = {"sector": "ai", "role_family": "growth", "lane": "remote", "remote": "remote_ok", "title": "增长实习生", "location": "远程"}

    def test_email_platform_ats(self):
        self.assertEqual(routing.route({**self.base, "source": "x", "description": "简历投递：hr@a.com"})["channel"], "email")
        self.assertEqual(routing.route({**self.base, "source": "shixiseng", "description": "x"})["channel"], "platform_greeting")
        self.assertEqual(routing.route({**self.base, "source": "boss", "description": "联系 hr@a.com"})["channel"], "email")
        self.assertEqual(routing.route({**self.base, "source": "ashby", "description": "x"})["channel"], "official_apply")
        self.assertEqual(routing.route({**self.base, "source": "x", "description": "请勿发送邮件 hr@a.com"})["channel"], "platform_greeting")

    def test_prefilter(self):
        self.assertIsNone(routing.prefilter(self.base))
        self.assertIn("远程", routing.prefilter({**self.base, "lane": "onsite", "remote": "onsite"}))
        self.assertIn("限定地区", routing.prefilter({**self.base, "location": "Pakistan - Remote"}))
        self.assertIsNone(routing.prefilter({**self.base, "location": "Remote (Germany, United Kingdom)"}))


class TrackerTest(unittest.TestCase):
    def test_dedupe_and_followup(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "log.csv"
            tracker.append({"date": "2026-12-01", "pipeline": "A", "company": "Acme", "person": "",
                            "channel": "email", "status": "已发送", "sent_date": "2026-12-01"}, f)
            why = tracker.recent_contact("acme", "", today=date(2026, 12, 13), path=f)
            self.assertIn("30 天内", why)
            self.assertIsNone(tracker.recent_contact("Acme", "", today=date(2027, 1, 5), path=f))
            due = tracker.followups_due(today=date(2026, 12, 13), path=f)
            self.assertEqual([r["company"] for r in due], ["Acme"])
            with f.open() as fh:
                self.assertEqual(next(csv.reader(fh))[0], "date")


class PeopleTest(unittest.TestCase):
    def person(self):
        s = lambda u: {"url": u, "accessed": "2026-12-13"}
        return {"id": "p1", "name": "A", "title": "Founder", "company": "Acme",
                "company_evidence": {"type": "funding", "detail": "Seed", "sources": [s("https://a")]},
                "ai_achievements": [{"claim": "Launched agent", "sources": [s("https://b"), s("https://c")]}],
                "signals": [s("https://d")], "fit_reason": "growth", "evidence_ids": ["E1"],
                "score": {"ai_achievement": 20, "company": 15, "signals": 15, "direction_fit": 10, "evidence_fit": 5, "contactability": 5, "total": 70},
                "contact": {"channel": "linkedin_dm"}, "status": "待确认", "created_at": "2026-12-13"}

    def test_valid(self):
        self.assertEqual(people.validate(self.person()), [])

    def test_invalid(self):
        p = self.person(); p["ai_achievements"][0]["sources"].pop()
        self.assertTrue(any("2 个" in e for e in people.validate(p)))
        p = self.person(); p["score"]["total"] = 60
        self.assertTrue(any("65" in e for e in people.validate(p)))
        p = self.person(); p["score"]["total"] = 90
        self.assertTrue(any("分项" in e for e in people.validate(p)))
        p = self.person(); p["contact"] = {"channel": "email", "email": "a@b.com"}
        self.assertTrue(any("出处" in e for e in people.validate(p)))


class DraftsTest(unittest.TestCase):
    def test_dry_run_saves_only_valid(self):
        import os
        from scripts.outreach import drafts
        with tempfile.TemporaryDirectory() as t:
            old = os.environ.get("OUTREACH_PRIVATE_DIR"); os.environ["OUTREACH_PRIVATE_DIR"] = t
            try:
                d = {**good(), "company": "Acme"}
                f = drafts.save(d, today=date(2026, 12, 13), items=ITEMS, prof=PROF)
                self.assertTrue(f.exists() and f.with_suffix(".eml").exists())
                self.assertTrue(str(f).startswith(str(Path(t).resolve())))
                bad = {**d, "body": d["body"] + " So passionate!"}
                with self.assertRaises(drafts.DraftRejected):
                    drafts.save(bad, items=ITEMS, prof=PROF)
            finally:
                os.environ.pop("OUTREACH_PRIVATE_DIR") if old is None else os.environ.update(OUTREACH_PRIVATE_DIR=old)


if __name__ == "__main__":
    unittest.main()
