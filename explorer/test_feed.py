from pathlib import Path
import tempfile
import unittest
import json

from .__main__ import Feed
from .data import snapshot, page
from .fixture import build, update

class TestFeed(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.graph=Path(tmp.name)/"sample.db"
        build(self.graph,6)

    def test_revision_and_offline(self):
        obj=snapshot(self.graph,"UTC")
        self.assertTrue(any(e[10] for e in obj["entries"]))
        self.assertEqual(len(obj["sources"]),60)
        self.assertFalse(any(row[9] for row in obj["sources"]))
        out,csp=page(obj)
        self.assertIn("connect-src 'none'",csp)
        self.assertNotIn(b'<script>throw 1',out)
        self.assertNotIn(b'@@',out)

    def test_refresh(self):
        feed=Feed(self.graph,"UTC",{})
        self.addCleanup(feed.close)
        tag,first=feed.refresh()
        self.assertIs(feed.refresh()[1],first)
        update(self.graph)
        tag2,new=feed.refresh()
        self.assertNotEqual(tag,tag2)
        self.assertEqual(len(json.loads(new)['sources']),61)
        with self.assertRaises(ValueError):
            feed.select(dict(uid='old',revision=1,tag=tag))
