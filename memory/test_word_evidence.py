import unittest
from memory.agent import query
from memory.core import Atlas,canonical


class TestWordEvidence(unittest.TestCase):
    def setUp(self):
        self.g=Atlas()
        self.addCleanup(self.g.close)
        self.row=dict(id="sample",session="one",text=" One  Two",speaker="A",startedAt=1000,start_ms=0,
                      end_ms=1000,words=[dict(text=" One",speaker="A",start_ms=0,end_ms=500,verified=True,
                                             probabilities=[0],secret="do not return"),dict(text="  Two")])
        self.uid=self.g.ingest(self.row)

    def test_overlap_scope(self):
        def get(**fields):
            return query(self.g,"overlaps",dict(uid=self.uid,model="split",**fields))
        self.assertFalse(get()["available"])
        self.g.db.executescript("""
            CREATE TABLE audio_parts(segment TEXT,part INTEGER,digest TEXT);
            CREATE TABLE overlap_hypotheses(part_source TEXT,pass TEXT,start_ms INTEGER,end_ms INTEGER,
                draft INTEGER,details TEXT);
        """)
        two=self.g.ingest(dict(self.row,session="other"))
        for uid in [two,self.uid]:
            self.g.db.execute("INSERT INTO audio_parts VALUES(?,1,'test')",(uid,))
            for i,mode in enumerate(["abstain","draft","draft"]):
                data=dict(sha256="test",part=1,startMs=500*i,endMs=500*i+500,status=mode,
                          channels=[dict(voice=-1,text="speech",feature="hidden"),dict(voice=1,text="talk")])
                self.g.db.execute("INSERT INTO overlap_hypotheses VALUES(?,?,?,?,?,?)",
                    (uid,"split",500*i,500*i+500,int(i>0),canonical(data)))
        page=get(limit=1)
        self.assertEqual(page["cursor"],1)
        self.assertNotIn("channels",page["items"][0])
        answer=get(offset=1)
        self.assertEqual(len(answer["items"]),1)
        self.assertIsNone(answer["items"][0]["channels"][0]["candidate"])
        self.assertFalse(answer["verified"])
        self.assertNotIn("hidden",canonical(answer))
        self.g.db.execute("UPDATE audio_parts SET digest='mismatch'")
        with self.assertRaises(ValueError):
            get()

    def test_slices(self):
        p=query(self.g,"words",dict(uid=self.uid,limit=1))
        self.assertEqual(p["cursor"],1)
        self.assertEqual(p["items"],[dict(ordinal=0,text=" One",speaker="A",start_ms=0,end_ms=500)])
        self.assertFalse(p["verified"])
        self.assertIsNone(query(self.g,"words",dict(uid=self.uid,offset=1))["cursor"])
        self.assertFalse(p["source_edited"])
        self.assertFalse(query(self.g,"drafts",dict(uid=self.uid,model="alt"))["available"])
        self.assertFalse(self.g.db.in_transaction)
        self.g.review(self.uid,base=p["original_revision"],actor="reader",text="Changed",verified=True)
        later=query(self.g,"words",dict(uid=self.uid))
        self.assertTrue(later["source_edited"])
        self.assertFalse(later["verified"])
        self.assertEqual("".join(t["text"] for t in later["items"]),self.row["text"])
        with self.assertRaises(ValueError):
            query(self.g,"words",dict(uid=self.uid,offset=-2))
        self.g.forget("one")
        with self.assertRaises(KeyError):
            query(self.g,"words",dict(uid=self.uid))

    def test_mismatch_and_budget(self):
        bad=self.g.ingest(dict(self.row,id="other",text="wrong"))
        with self.assertRaises(ValueError):
            query(self.g,"words",dict(uid=bad))
        t="כ"*9000
        big=self.g.ingest(dict(self.row,id="long",text=t,words=[dict(text=t)]))
        p=query(self.g,"words",dict(uid=big,budget=2048))
        self.assertTrue(p["items"][0]["expand_source"])
        self.assertLessEqual(len(canonical(p).encode()),2048)

    def test_attached_pass_does_not_cross_sessions(self):
        other=self.g.ingest(dict(self.row,session="two"))
        db=self.g.db
        db.executescript("""
        CREATE TABLE audio_parts(segment TEXT PRIMARY KEY,part INTEGER);
        CREATE TABLE transcript_passes(part_source TEXT,ordinal INTEGER,pass TEXT,start_ms INTEGER,end_ms INTEGER,
                                        text TEXT,revision TEXT);
        CREATE TABLE word_checks(segment TEXT,ordinal INTEGER,pass TEXT,prior TEXT,proposed TEXT,reason TEXT,
            agree_ticks INTEGER,risk_ticks INTEGER,total_ticks INTEGER,original_revision INTEGER);
        """)
        for idx,uid in enumerate([self.uid,other]):
            db.execute("INSERT INTO audio_parts VALUES(?,1)",(uid,))
            for j in range(3):
                db.execute("INSERT INTO transcript_passes VALUES(?,?,'alt',?,?,?,'v')",
                           (uid,j,j*500,(j+1)*500,f"track-{idx}"))
        db.execute("INSERT INTO word_checks VALUES(?,0,'review-v1','A',NULL,'conflict',4,0,50,1)",(self.uid,))
        p=query(self.g,"words",dict(uid=self.uid))
        self.assertEqual(p["items"][0]["voice_check"]["reason"],"conflict")
        self.assertIsNone(p["items"][0]["voice_check"]["proposed"])
        self.assertNotIn("voice_check",p["items"][1])
        d=query(self.g,"drafts",dict(uid=self.uid,model="alt",limit=1))
        self.assertEqual(d["cursor"],1)
        second=query(self.g,"drafts",dict(uid=self.uid,model="alt",offset=d["cursor"]))
        self.assertIsNone(second["cursor"])
        self.assertEqual([i["text"] for i in second["items"]],["track-0"])
        self.assertEqual(second["items"][0]["start_ms"],500)
