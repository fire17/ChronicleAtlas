import json
import tempfile
import unittest
from pathlib import Path

from memory.core import Atlas, canonical, local_day

class TestGraph(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.TemporaryDirectory()
        self.addCleanup(self.data.cleanup)
        self.tick = 10_000
        self.path = Path(self.data.name)/"private.sqlite"
        self.g = Atlas(self.path, clock=lambda: self.tick)
        self.addCleanup(self.g.close)

    def src(self, n=1, sid="morning", text="  קצב,  עבודה\n", speaker="S001", **extras):
        return dict(session=sid, id=str(n), start_ms=n*1000, end_ms=n*1000+650, speaker=speaker,
                    text=text, startedAt=1_000_000+n*1000, **extras)

    def propose(self, *sources, **opts):
        return self.g.propose(list(sources), **dict(dict(summary="Try a new irrigation schedule",
            kind="idea",topics=[["Life","Garden"],["Research","Garden"]],producer="fixture-v1",
            relevance=.65,project="Sunrise"),**opts))

    def test_original_and_verified_are_distinct(self):
        row = self.src(verified=True)
        a = self.g.ingest(row)
        old = self.g.source(a)
        self.assertFalse(old["verified"])
        self.assertEqual(old["original"], row["text"])
        before = self.g.position()
        self.tick += 1
        self.g.review(a,actor="reviewer",base=old["revision"],text="  הצעה אחרת! ",verified=True)
        self.assertEqual(self.g.source(a)["original"],row["text"])
        self.assertEqual(self.g.source(a)["type"],"verified_transcript")
        self.assertEqual(self.g.position(10000),before)
        self.assertEqual(self.g.source(a, known=before),old)
        self.assertEqual(len(self.g.search("קצב")["items"]),0)
        self.assertEqual(len(self.g.search("קצב",known=before)["items"]),1)
        self.assertEqual(len(self.g.search("אחרת!",verified_only=True)["items"]),1)
        with self.assertRaises(ValueError):
            self.g.review(a,actor="other",base=old["revision"],text="race")
        self.assertEqual(len(self.g.history(a)),2)
        self.assertEqual(self.g.ingest(row),a)
        with self.assertRaises(ValueError):
            self.g.ingest(dict(row, text="altered"))

    def test_android_review_is_untrusted_import(self):
        a = self.g.ingest(self.src(originalText="First", originalSpeaker="unknown", verified=True))
        self.assertEqual(self.g.source(a)["original"],"First")
        self.assertEqual(self.g.source(a)["text"],"  קצב,  עבודה\n")
        self.assertFalse(self.g.source(a)["verified"])
        self.assertEqual(len(self.g.history(a)),2)

    def test_out_of_order_and_pagination(self):
        result = [self.g.ingest(self.src(i)) for i in [3,1,2,4,5]]
        p = self.g.search(limit=2)
        self.g.ingest(self.src(2,sid="other"))
        got = list(p["items"])
        while p["cursor"]:
            p = self.g.search(limit=2, known=p["known"], after=p["cursor"])
            got += p["items"]
        self.assertEqual([a["uid"] for a in got], [result[i] for i in (1,2,0,3,4)])
        self.assertEqual(len(self.g.search(speaker="S001",session="morning")["items"]),5)
        with self.assertRaises(ValueError):
            self.g.search(speaker="S001")

    def test_large_source_is_expandable(self):
        a=self.g.ingest(self.src(text="א"*16000))
        p=self.g.search(budget=1010)
        self.assertLessEqual(len(canonical(p).encode()),1010)
        self.assertTrue(p["items"][0]["expand_source"])
        self.assertEqual(len(self.g.source(a)["original"]),16000)

    def test_time_and_perspective(self):
        a,b,c = [self.g.ingest(self.src(n,speaker=s)) for n,s in [(1,"A"),(2,"B"),(3,"A")]]
        first = self.propose(a,accepted=True)
        opposing = self.propose(b,links=[("disputes",first)])
        with self.assertRaises(ValueError):
            self.propose(b,accepted=True,links=[("supersedes",first)])
        branch = self.propose(c,links=[("branch",first)])
        cutoff = self.g.position()
        later = self.propose(c,accepted=True,links=[("supersedes",first)])
        self.assertEqual(len(self.g.entry(first,known=cutoff)["links"]),2)
        self.assertEqual(len(self.g.entry(first)["links"]),3)
        def one(**params):
            return [v["id"] for v in self.g.browse(accepted_only=True,**params)["items"]]
        self.assertEqual(one(valid=1_003_000),[later])
        self.assertEqual(one(valid=1_002_999),[first])
        self.assertEqual(one(valid=1_004_000,known=cutoff),[first])
        self.assertEqual(one(topic=["LIFE"]),[first,later])
        self.assertEqual(one(topic=["research","garden"]),[first,later])
        self.assertEqual(one(project="unknown"),[])
        self.assertEqual(one(minimum=.8),[])
        self.assertEqual(self.g.browse(kind="idea",start=1_002_000,end=1_003_000)["items"][0]["id"],opposing)
        self.assertEqual(self.propose(c,links=[("branch",first)]),branch)

    def test_disjoint_time_uses_real_citations_and_unique_pages(self):
        a,b,c,d=[self.g.ingest(self.src(n,sid="evening" if n==9 else "morning")) for n in [1,2,3,9]]
        both=self.propose(a,b,d)
        single=self.propose(c)
        def matches(**kwargs):
            return [r["id"] for r in self.g.browse(topic=["life"],**kwargs)["items"]]
        self.assertEqual(matches(start=1004000,end=1009000),[])
        self.assertEqual(matches(start=1009000,session="morning"),[])
        self.assertEqual(matches(start=1009000,session="evening"),[both])
        self.assertEqual(matches(start=1001000,end=1004000),[both,single])
        page=self.g.browse(start=1001000,end=1004000,topic=["life"],limit=1)
        self.assertEqual(matches(start=1001000,end=1004000,after=page["cursor"]),[single])
        self.g.review(a,actor="A",base=self.g.source(a)["revision"],text="Correction")
        self.assertEqual(matches(start=1009000),[])
        self.assertEqual(matches(start=1009000,known=page["known"]),[both])

    def test_stale_citations(self):
        s=self.g.ingest(self.src())
        e=self.propose(s)
        snapshot=self.g.position()
        self.g.review(s,base=self.g.source(s)["revision"],actor="A",text="Corrected")
        self.assertTrue(self.g.entry(e)["stale"])
        self.assertFalse(self.g.entry(e,known=snapshot)["stale"])
        self.assertEqual(len(self.g.browse()["items"]),0)
        self.assertEqual(len(self.g.browse(include_stale=True)["items"]),1)
        self.assertNotEqual(e, self.propose(s))

    def test_delete_propagates_and_prevents_replay(self):
        a=self.g.ingest(self.src(text="confidential"))
        b=self.g.ingest(self.src(sid="next",text="independent"))
        e=self.propose(a,b)
        self.propose(b,links=[("supports",e)])
        retained=self.propose(b,topics=[["independent"]])
        self.assertTrue(self.g.forget("morning"))
        self.assertFalse(self.g.forget("morning"))
        with self.assertRaises(KeyError): self.g.source(a,known=1)
        self.assertEqual(self.g.search("confidential")["items"],[])
        self.assertEqual([r["id"] for r in self.g.browse()["items"]],[retained])
        self.assertEqual(self.g.db.execute("SELECT label FROM paths").fetchall()[0][0],"independent")
        self.assertNotIn("morning",canonical(self.g.changes()))
        with self.assertRaises(ValueError): self.g.ingest(self.src())
        self.assertFalse(self.g.db.execute("PRAGMA foreign_key_check").fetchall())

    def test_transaction_rollback(self):
        with self.assertRaises(ValueError), self.g.atomic():
            a=self.g.ingest(self.src())
            self.propose(a,links=[("fabricated","ghost")])
        self.assertEqual(self.g.changes()["items"],[])
        self.assertEqual(self.g.search()["items"],[])

    def test_dst(self):
        a,b=local_day("2026-03-08","America/New_York")
        self.assertEqual(b-a,23*3600000)
        a,b=local_day("2026-11-01","America/New_York")
        self.assertEqual(b-a,25*3600000)

if __name__ == "__main__":
    unittest.main()
