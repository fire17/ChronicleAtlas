import unittest
from memory import Atlas
from memory.patches import apply_speakers
from memory.streams import device_row


def source(i="s1"):
    return dict(sessionId="morning",id=i,start_ms=0,end_ms=500,startedAt=1000,
                text="שלום",speaker="speaker-1")


def item(i="s1", **edits):
    change=dict(sessionId="morning",id=i,baseRevision=0,startedAt=1000,
                expectedSpeaker="speaker-1",speaker="speaker-2",decision="correct")
    change.update(edits)
    return change


def patch(*changes):
    return dict(schema="atlas.speaker_patch.v1",changes=list(changes))


class SpeakerReview(unittest.TestCase):
    def setUp(self):
        self.g=Atlas()
        self.addCleanup(self.g.close)
        self.uid=self.g.ingest(source())

    def test_preview_commit_and_replay(self):
        entry=self.g.propose([self.uid],kind="note",summary="A note",topics=[["Life"]],producer="example")
        before=self.g.position()
        doc=patch(item())
        self.g.db.execute("PRAGMA query_only=ON")
        self.assertFalse(apply_speakers(self.g,doc)["applied"])
        self.assertEqual(self.g.position(),before)
        self.g.db.execute("PRAGMA query_only=OFF")
        self.assertEqual(apply_speakers(self.g,doc,apply=True)["corrected"],1)
        row=self.g.source(self.uid)
        self.assertEqual(row["speaker"],"speaker-2")
        self.assertEqual(row["original_speaker"],"speaker-1")
        self.assertEqual(row["text"],"שלום")
        self.assertFalse(row["verified"])
        self.assertTrue(self.g.entry(entry)["stale"])
        with self.assertRaises(ValueError):
            apply_speakers(self.g,doc,apply=True)

    def test_all_or_nothing(self):
        self.g.ingest(source("s2"))
        for bad in (item(),item("s2",baseRevision=True),item("s2",startedAt=999),
                    item("s2",expectedSpeaker=None),item("s2",decision="confirm"),
                    item("s2",text="new"),item("s2",speaker="\u202eabc")):
            with self.assertRaises(ValueError):
                apply_speakers(self.g,patch(item(),bad),apply=True)
            self.assertEqual(self.g.source(self.uid)["speaker"],"speaker-1")

    def test_device_revision(self):
        row=source("phone")
        uid,_=device_row(self.g,row)
        with self.assertRaises(ValueError):
            device_row(self.g,dict(row,revision=2,text="amended"))
        device_row(self.g,dict(row,revision=2,text="amended",originalText=row["text"]))
        with self.assertRaises(ValueError):
            apply_speakers(self.g,patch(item("phone")),apply=True)
        change=item("phone",baseRevision=2,speaker="speaker-1",decision="confirm")
        self.assertEqual(apply_speakers(self.g,patch(change),apply=True)["confirmed"],1)
        self.assertEqual(self.g.source(uid)["text"],"amended")
        with self.assertRaises(ValueError):
            apply_speakers(self.g,patch(change),apply=True)

    def test_intervening_local_review_blocks(self):
        self.g.review(self.uid,base=self.g.source(self.uid)["revision"],actor="local",verified=True)
        with self.assertRaises(ValueError):
            apply_speakers(self.g,patch(item()),apply=True)
        self.assertTrue(self.g.source(self.uid)["verified"])
