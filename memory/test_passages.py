import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from memory.agent import query, readonly
from memory.core import Atlas
from memory.passages import put, quantize


def vec(a,b=0):
    return [a,b]+[0]*30


class PassageIndex(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path=Path(folder.name)/"local.sqlite"
        self.g=Atlas(path)
        self.addCleanup(self.g.close)
        self.r=readonly(path)
        self.addCleanup(self.r.close)
        self.a,self.b,self.c,self.d,self.e,self.f=[
            self.capture(*args) for args in [
                ("walk",0),("walk",900),("walk",9000),("walk",60000),("park",0),("park",40000)]]

    def capture(self,session,t):
        uid=self.g.ingest(dict(session=session,id=str(t),start_ms=t,end_ms=t+800,
                               text="Air from the orchard.",wall_start_ms=t+86400000))
        return {"uid":uid,"revision":self.g.source(uid)["revision"]}

    def put(self,refs,v=None,name="orchard"):
        return put(self.g,model=name,vector=v if v is not None else vec(1),sources=refs)

    def find(self,ref=None,**kw):
        return query(self.r,"related",dict(uid=(ref or self.a)["uid"],**kw))

    def test_cosine_filters_and_pointer_provenance(self):
        self.assertFalse(self.find()["indexed"])
        self.assertTrue(self.put([self.a,self.b])["created"])
        self.assertFalse(self.put([self.a,self.b],vec(2))["created"])
        self.put([self.c])
        self.put([self.d],vec(-1))
        self.put([self.e],vec(1,1))
        self.put([self.f],vec(1,-2))
        reply=self.find(self.b,day="1970-01-02",zone="UTC")
        self.assertEqual(reply["seed"]["sources"],[self.a,self.b])
        self.assertEqual([x["sources"][0] for x in reply["items"]],[self.e,self.f,self.d])
        self.assertAlmostEqual(reply["items"][0]["cosine"],2**-.5)
        self.assertEqual(reply["items"][-1]["cosine"],-1)
        self.assertNotIn("Air",str(reply))
        self.assertEqual(self.find(limit=1,gap_ms=0)["items"][0]["sources"],[self.c])
        self.assertEqual(self.find(session="walk")["scored"],1)
        self.assertEqual(self.find(end=86400000+799)["items"],[])
        self.assertEqual(self.find(start=86400000+1,session="park")["scored"],1)
        self.assertFalse(self.find(model="other")["indexed"])
        self.put([self.a],vec(-1),"other")
        with self.assertRaises(ValueError):
            self.find()
        self.assertTrue(self.find(model="orchard")["indexed"])

    def test_reject_mixed_policy_and_overwrites(self):
        self.put([self.a,self.b])
        for refs in ([],[self.a],[self.c,self.d,self.b],[self.e,self.e],[self.d,self.c],[self.d,self.f],
                     [dict(self.d,revision=0)],[dict(self.d,text="extra")],[self.a]*13):
            with self.assertRaises(ValueError):
                self.put(refs)
        for values in ([],[0]*32,[0.0]*2049,[False]*32,[None]*32,vec(float("nan")),vec(float("inf"))):
            with self.assertRaises(ValueError):
                quantize(values)
        with self.assertRaises(ValueError):
            self.put([self.e],vec(1)+[2])
        with self.assertRaises(ValueError):
            self.put([self.a,self.b],vec(-1))
        self.assertEqual(self.find()["scanned"],1)

    def test_revised_and_erased_text_leaves_no_vectors(self):
        self.put([self.a,self.b])
        self.put([self.b],vec(-1),"two")
        self.put([self.d])
        self.put([self.f])
        new=self.g.review(self.b["uid"],actor="editor",text="New line",base=self.b["revision"])
        self.assertFalse(self.find()["indexed"])
        self.assertFalse(self.find(self.b)["indexed"])
        with self.assertRaises(ValueError):
            self.put([self.a,self.b])
        self.put([self.a,dict(self.b,revision=new)])
        self.assertEqual(self.find(self.f)["scored"],2)
        self.g.forget("walk")
        self.assertEqual(self.find(self.f)["scored"],0)
        for table in ("passages","passage_sources"):
            self.assertEqual(self.g.db.execute("SELECT count(*) FROM "+table).fetchone()[0],1)
        self.g.forget("park")
        self.assertFalse(list(self.g.db.execute("SELECT * FROM passages")))
        self.assertFalse(list(self.g.db.execute("PRAGMA foreign_key_check")))

    @patch("memory.passages.PAGE",2)
    def test_cursor_same_time_and_concurrent_index_change(self):
        for ref in [self.a,self.b,self.c,self.d,self.e]:
            self.put([ref])
        result=self.find(gap_ms=0)
        pos=result["cursor"]
        collected=result["items"]
        self.assertEqual(result["scanned"],2)
        while result["cursor"]:
            result=self.find(gap_ms=0,after=result["cursor"])
            collected+=result["items"]
        self.assertCountEqual([r["sources"][0] for r in collected],[self.b,self.c,self.d,self.e])
        self.put([self.f])
        for cursor in (pos, [], [0,0,0,True]):
            with self.assertRaises(ValueError):
                self.find(after=cursor)
