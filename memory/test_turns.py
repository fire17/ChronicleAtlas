import unittest
from memory import Atlas
from memory.agent import query
from memory.turns import width
from memory.streams import device_row


class TurnTests(unittest.TestCase):
    def setUp(self):
        self.g=Atlas()
        self.addCleanup(self.g.close)
        self.a='🙂 הַי, '
        self.b='“مرحبا” Hello!'
        self.row=dict(start_ms=5,end_ms=205,id="1",sessionId="demo",startedAt=4000,
                      speaker="unknown",text=self.a+self.b,revision=1,attribution="user_turns",
                      speakerTurns=[dict(start=0,speaker="אב"),dict(start=width(self.a),speaker="ג")])

    def test_exact_text_and_permissions(self):
        uid,_=device_row(self.g,self.row)
        record=query(self.g,"source",dict(uid=uid))
        self.assertEqual(record["speaker_annotation_tool"],"atlas_turns")
        self.assertFalse(record["verified"])
        observed=query(self.g,"turns",dict(uid=uid))
        self.assertEqual([s["quote"] for s in observed["items"]],[self.a,self.b])
        self.assertEqual(observed["items"][1]["start"],len(self.a))
        self.assertEqual(observed["items"][1]["start_utf16"],width(self.a))
        self.assertNotIn("start_ms",observed["items"][0])
        self.assertEqual(observed["time_scope"],"source")
        excerpt=query(self.g,"turns",dict(uid=uid,length=2,offset=len(self.a)-1))
        self.assertEqual("".join(r["quote"] for r in excerpt["items"]),' “')
        self.assertEqual(excerpt["next"],len(self.a)+1)
        self.assertTrue(all(i["partial"] for i in excerpt["items"]))
        self.assertFalse(query(self.g,"turns",dict(uid=uid,known=1))["items"])
        revised=dict(self.row,revision=2,speaker="Someone",originalSpeaker="unknown",attribution="user")
        revised.pop("speakerTurns")
        device_row(self.g,revised)
        self.assertFalse(query(self.g,"turns",dict(uid=uid))["items"])
        self.assertEqual(query(self.g,"turns",dict(uid=uid,known=observed["revision"])),observed)
        self.g.forget("demo")
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM turn_labels").fetchone()[0],0)

    def test_local_revision(self):
        row=dict(self.row,speaker="S001",attribution="machine")
        annotations=row.pop("speakerTurns")
        uid=self.g.ingest(row)
        v=self.g.review(uid,actor="editor",base=1,speaker_turns=annotations)
        self.assertEqual(self.g.source(uid)["speaker"],"unknown")
        self.assertEqual(self.g.source(uid)["original_speaker"],"S001")
        for patch in [dict(text="changed"),dict(speaker="abc"),dict(speaker_turns=False)]:
            with self.assertRaises(ValueError):self.g.review(uid,base=v,actor="editor",**patch)
        n=self.g.review(uid,base=v,actor="editor",verified=True)
        status=query(self.g,"turns",dict(uid=uid))
        self.assertFalse(status["speaker_verified"])
        self.assertTrue(status["text_verified"])
        self.assertEqual(len(status["items"]),2)
        self.g.review(uid,base=n,actor="editor",text="changed",speaker_turns=[])
        self.assertFalse(query(self.g,"turns",dict(uid=uid))["items"])

    def test_no_corrupt_offsets_or_aliases(self):
        left,right=self.row["speakerTurns"]
        for bad in [dict(start=1),dict(start=4),dict(start=width(self.a)-1),
                    dict(start=True),dict(start=0),dict(extra=1),dict(speaker="אב"),
                    dict(speaker="unknown"),dict(speaker="s005"),dict(speaker="🙂"*41),
                    dict(speaker=" name"),dict(speaker="abc\u202e"),dict(speaker=".."),
                    dict(speaker="a\u2028b"),dict(speaker="\ufeffb")]:
            with self.assertRaises(ValueError):
                self.g.ingest(dict(self.row,speakerTurns=[left,dict(right,**bad)]))
        with self.assertRaises(ValueError):self.g.ingest(dict(self.row,speaker="person"))
        self.assertEqual(self.g.position(),0)
