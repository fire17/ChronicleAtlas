import sqlite3
import tempfile
import unittest
from pathlib import Path
from memory.core import Atlas,canonical
from memory.agent import query,readonly


class RecallTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file=Path(tmp.name)/"sample.sqlite"
        self.g=Atlas(self.file)
        self.addCleanup(self.g.close)

    def add(self,session,text,t=0):
        return self.g.ingest(dict(sessionId=session,id=str(t),speaker="S001",text=text,
                                  start_ms=t,end_ms=t+800,startedAt=1700000000000+t))

    def find(self,words,scope="evidence",**args):
        return query(self.g,"recall",dict(query=words,scope=scope,**args))

    def test_time_and_morphology(self):
        self.add("tea","  היום נבקר בגינה ")
        self.add("tea","הגינה",800)
        self.add("tea","הגינה",30000)
        self.add("other","גינה",800)
        found=self.find("גינה")
        self.assertEqual(len(found["items"]),3)
        early=self.find("גינה",session="tea",end=1700000000800)["items"]
        self.assertEqual(early[0]["text"],"  היום נבקר בגינה ")
        self.assertFalse(early[0]["verified"])
        self.add("walk","نتجه إلى الحديقة")
        self.assertEqual(len(self.find("حديقة")["items"]),1)
        self.assertTrue(self.find("גינה",limit=1)["limited"])
        with self.assertRaises(ValueError):
            self.find("גינה",known=found["known"])
        with self.assertRaises(ValueError):
            self.find("💬 *")
        self.assertFalse(self.find('" OR * - : source')["items"])

    def test_corrections_and_erasure(self):
        x=self.add("one","Very amber.")
        y=self.add("two","Clear water.",25000)
        e=self.g.propose([x,y],topics=[["Hue","Amber"]],summary="A proposed hue",producer="test",
                         kind="note",project="Rivulet")
        with self.assertRaises(ValueError):
            self.g.propose([y],topics=[["Nope"]],summary="Roll back",producer="test",kind="note",
                           links=[("bad",e)])
        self.assertFalse(self.find("Nope","cards")["items"])
        for token in ("hue","proposed","Rivulet"):
            info=self.find(token,"cards")["items"][0]
            self.assertEqual(info["id"],e)
            self.assertEqual(info["type"],"interpretation")
            self.assertEqual(info["status"],"proposal")
        self.assertFalse(self.find("proposed","cards",start=1700000005000,end=1700000020000)["items"])
        self.g.review(x,actor="listener",base=self.g.source(x)["revision"],text="Yellow",verified=True)
        self.assertFalse(self.find("amber")["items"])
        self.assertTrue(self.find("Yellow")["items"][0]["verified"])
        self.assertFalse(self.find("hue","cards")["items"])
        self.assertTrue(self.g.forget("one"))
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM recall_entries").fetchone()[0],0)
        self.assertFalse(self.find("Yellow")["items"])

    def test_upgrade_and_small_budget(self):
        x=self.add("one","term"*6000)
        self.g.propose([x],topics=[["Colors"]],kind="idea",producer="test",summary="violet "*510)
        self.g.db.executescript("DROP TRIGGER recall_erased; DROP TABLE recall_ready; DROP TABLE recall_entries;")
        upgrade=Atlas(self.file)
        upgrade.close()
        reader=readonly(self.file)
        self.addCleanup(reader.close)
        for term,scope in [("term","evidence"),("violet","cards")]:
            result=query(reader,"recall",dict(query=term,scope=scope,budget=2048))
            self.assertLessEqual(len(canonical(result).encode()),2048)
            self.assertEqual(len(result["items"]),1)
            self.assertTrue(any(k.startswith("expand_") for k in result["items"][0]))
