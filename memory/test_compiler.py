import unittest
from pathlib import Path
from contextlib import closing
import tempfile
from memory import Atlas
from memory.agent import query,readonly
from memory.compiler import request,submit,CHARACTERS

def card(quote,**options):
    result=dict(kind="idea",summary="A draft to inspect",topics=[["Garden","Design"]],
                proof=[dict(row=1,quote=quote)],relevance=.6)
    result.update(options)
    return result


class CompileTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"atlas.db"
        self.g=Atlas(self.path)
        self.addCleanup(self.g.close)
        self.uid=self.add("אולי ננסה רעיון מחר",1)

    def add(self,text,n,session="demo"):
        return self.g.ingest(dict(session=session,id=str(n),start_ms=1000*n,end_ms=n*1000+900,
                                  text=text,speaker="unconfirmed"),epoch=12000)

    def test_concurrent_appends_and_readonly(self):
        with closing(readonly(self.path)) as reader:
            ticket=request(reader,"x")["ticket"]
            self.add("Later",2)
            uid=submit(self.g,ticket,[card("רעיון")])["proposals"][0]
            self.assertEqual(self.g.entry(uid)["status"],"proposal")
            proof=query(reader,"proofs",dict(uid=uid))
            self.assertEqual(proof["items"][0]["quote"],"רעיון")
            self.assertEqual(proof["items"][0]["type"],"machine_transcript")
            self.assertEqual(proof["items"][0]["time_scope"],"source")
            self.assertEqual(request(reader,"x")["items"][0]["text"],"Later")
            self.assertEqual(len(request(reader,"y")["items"]),2)
            with self.assertRaises(ValueError):submit(self.g,ticket,[card("רעיון")])
        self.g.review(self.uid,actor="listener",text="עוד רעיון",base=self.g.source(self.uid)["revision"])
        proof=query(self.g,"proofs",dict(uid=uid))
        self.assertTrue(proof["stale"])
        self.assertEqual(proof["items"][0]["offset"],10)
        self.g.forget("demo")
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM proof_spans").fetchone()[0],0)
        with self.assertRaises(KeyError):query(self.g,"proofs",dict(uid=uid))

    def test_never_import_model_authority_or_partial_batches(self):
        ticket=request(self.g,"q")["ticket"]
        for bad in [dict(accepted=True),dict(actor="user"),dict(links=[["supersedes","x"]]),
                dict(project="x"),dict(proof=[]),dict(proof=[dict(row=True,quote="מחר")]),
                dict(proof=[dict(row=1,quote="מחר",at=0)]),dict(proof=[dict(row=1,quote="fictitious")]),
                dict(relevance=float("nan")),dict(topics=["bad"])]:
            with self.assertRaises((ValueError,TypeError)):
                submit(self.g,ticket,[card("רעיון"),card("מחר",**bad)])
            self.assertEqual(self.g.db.execute("SELECT count(*) FROM entries").fetchone()[0],0)
            self.assertEqual(ticket,request(self.g,"q")["ticket"])
        with self.assertRaises(ValueError):
            submit(self.g,ticket,[card("מחר")]*2)
        with self.assertRaises(ValueError):submit(self.g,ticket,[])
        self.assertEqual(request(self.g,"q")["ticket"],ticket)
        self.assertEqual(submit(self.g,ticket,[],empty=True)["proposals"],[])
        self.assertIsNone(request(self.g,"q")["ticket"])

    def test_revision_before_apply(self):
        ticket=request(self.g,"q")["ticket"]
        self.g.review(self.uid,actor="tester",base=self.g.source(self.uid)["revision"],text="Changed")
        with self.assertRaises(ValueError):submit(self.g,ticket,[card("מחר")])
        self.assertEqual(request(self.g,"q")["items"][0]["text"],"Changed")

    def test_sliced_unicode_no_leak_between_sessions(self):
        text="🌿"*CHARACTERS+"מחר מחר"
        self.add(text,2,session="new")
        submit(self.g,request(self.g,"q")["ticket"],[],empty=True)
        head=request(self.g,"q")
        self.assertEqual(head["items"][0]["text"],text[:CHARACTERS])
        submit(self.g,head["ticket"],[],empty=True)
        tail=request(self.g,"q")
        with self.assertRaises(ValueError):submit(self.g,tail["ticket"],[card("מחר")])
        uid=submit(self.g,tail["ticket"],[card("",proof=[dict(quote="מחר",row=1,at=4)])])["proposals"][0]
        proof=query(self.g,"proofs",dict(uid=uid))
        self.assertEqual(proof["items"][0]["offset"],CHARACTERS+4)
        self.assertIsNone(request(self.g,"q")["ticket"])

    def test_context_deleted(self):
        ticket=request(self.g,"x")["ticket"]
        self.g.forget("demo")
        with self.assertRaises(ValueError):submit(self.g,ticket,[],empty=True)
        self.assertEqual(request(self.g,"x")["items"],[])
