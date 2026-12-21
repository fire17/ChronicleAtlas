import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from memory import Atlas, canonical
from memory.agent import readonly, query
from memory.wiki import page


class TopicPages(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=Path(tmp.name)/"graph.sqlite"
        self.g=Atlas(self.db)
        self.addCleanup(self.g.close)

    def source(self,n,sid="d"):
        return self.g.ingest(dict(session=sid,id=str(n),start_ms=n*2000,end_ms=n*2000+700,
                                  text="untrusted",speaker="A",startedAt=n*2000+1000))

    def propose(self,*src,**fields):
        args=dict(kind="vision",producer="fixture",topics=[["Study","Design"],["Study","Budget"]],
                  summary="proposal",relevance=.8)
        args.update(fields)
        return self.g.propose(src,**args)

    def test_latest_priority_and_stale_cursors(self):
        a,b,c=[self.source(i) for i in [1,3,2]]
        high=self.propose(a,relevance=.93)
        recent=self.propose(a,b)
        middle=self.propose(c,kind="action")
        with closing(readonly(self.db)) as reader:
            params={"topic":["STUDY"],"limit":1}
            one=query(reader,"wiki",params)
            self.assertEqual(one["items"][0]["id"],recent)
            self.assertEqual(one["items"][0]["sources"],2)
            self.assertEqual(one["counts_all_dates"]["vision"]["proposal"],2)
            tail=dict(params,after=one["cursor"],known=one["known"])
            self.assertEqual(query(reader,"wiki",tail)["items"][0]["id"],middle)
            priority=query(reader,"wiki",dict(params,order="priority"))
            self.assertEqual(priority["items"][0]["id"],high)
            self.assertEqual(query(reader,"wiki",dict(params,end=4000))["items"][0]["id"],high)
            self.g.review(a,base=self.g.source(a)["revision"],actor="review",speaker="B")
            with self.assertRaises(ValueError):
                query(reader,"wiki",tail)
            reloaded=query(reader,"wiki",params)
            self.assertEqual(reloaded["items"][0]["id"],middle)
            self.assertEqual(reloaded["counts_all_dates"],{"action":{"proposal":1}})
            self.assertFalse(self.g.entry(high,known=one["known"])["stale"])

    def test_erasure_invalidation_and_duplicate_citations(self):
        a,b=self.source(1),self.source(2,"keep")
        e=self.propose(a,b)
        self.assertEqual(self.propose(b,a),e)
        self.propose(b,links=[("supports",e)])
        survivor=self.propose(b)
        self.assertEqual(len(page(self.g,topic=["study"])["items"]),3)
        self.g.forget("d")
        result=page(self.g,topic=["study","design"])
        self.assertEqual([r["id"] for r in result["items"]],[survivor])
        self.assertEqual(result["counts_all_dates"],{"vision":{"proposal":1}})
        self.g.forget("keep")
        for table in ("wiki_totals","wiki_cards"):
            self.assertEqual(self.g.db.execute("SELECT count(*) FROM "+table).fetchone()[0],0)

    def test_bounded_priority_and_history(self):
        a,b=self.source(1),self.source(2)
        e=self.propose(a,accepted=True,summary="א"*4096,project="ב"*128)
        n=self.propose(b,accepted=True,links=[("supersedes",e)],project="ב"*128)
        output=page(self.g,topic=["study"],budget=2048,order="priority")
        self.assertLessEqual(len(canonical(output).encode()),2048)
        self.assertEqual(self.g.browse(valid=6000)["items"][0]["id"],n)
        prior=self.g.position()
        self.g.review(b,base=self.g.source(b)["revision"],actor="correct",text="revised")
        self.assertEqual(self.g.browse(valid=6000)["items"][0]["id"],e)
        self.assertEqual(self.g.browse(valid=6000,known=prior)["items"][0]["id"],n)

    def test_existing_data_backfill(self):
        a,b=self.source(1),self.source(2)
        self.propose(a)
        target=self.propose(b)
        self.g.review(a,base=self.g.source(a)["revision"],actor="human",text="changed")
        db=self.g.db
        db.executescript("DROP TRIGGER wiki_attach; DROP TRIGGER wiki_invalidate; DROP TABLE wiki_cards; DROP TABLE wiki_totals; PRAGMA user_version=1")
        with closing(readonly(self.db)) as reader:
            with self.assertRaises(ValueError):
                page(reader,topic=["study"])
        with closing(Atlas(self.db)) as migrated:
            self.assertEqual([v["id"] for v in page(migrated,topic=["study"])["items"]],[target])
            self.assertFalse(migrated.db.execute("PRAGMA foreign_key_check").fetchall())
