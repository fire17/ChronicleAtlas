import hashlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from contextlib import asynccontextmanager
from unittest.mock import patch

from bridge.batch import journal, process, split, Plan, TARGET, MINIMUM, RATE
from bridge.realtime import Refused, Draft


class Tiny(io.BytesIO):
    def read(self,n):
        return super().read(min(n,311))


class SliceTests(unittest.TestCase):
    def test_tail_and_odd_read_sizes(self):
        for count in (MINIMUM, TARGET, TARGET+MINIMUM-1, TARGET+MINIMUM, 3*TARGET+1):
            data=b"\x80\x0f"*count
            pieces=list(split(Tiny(data)))
            self.assertEqual(b"".join(pieces),data)
            self.assertTrue(all(MINIMUM<=len(p)//2<TARGET+MINIMUM for p in pieces))
            if count>=TARGET+MINIMUM:self.assertEqual(len(pieces[0]),2*TARGET)
        for bad in (b"",bytes(2*MINIMUM-2),bytes(2*TARGET+1)):
            with self.assertRaises(Refused):list(split(io.BytesIO(bad)))

    def test_quiet_cut_without_skipping_silence(self):
        data=b"\x80\x0f"*(23*RATE)+bytes(RATE)+b"\x80\x0f"*RATE
        pieces=list(split(io.BytesIO(data)))
        self.assertEqual(b"".join(pieces),data)
        self.assertTrue(23*RATE<len(pieces[0])//2<23.5*RATE)


class BatchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path=Path(d.name)/"drafts.db"
        self.src="a"*64
        self.wave=b"\x08\x04"*(TARGET+2*RATE)
        self.plan=Plan.inspect(self.src,io.BytesIO(self.wave))
        self.args=dict(origin="wss://example.invalid",account="demo",token="x"*37,permitted=lambda d:d==self.src)
        self.connections=0
        self.fail=0
        self.calls=0
        self.corrupt=False
        @asynccontextmanager
        async def connect(origin,account,token):
            self.assertEqual(account,"demo")
            self.connections+=1
            yield self
        m=patch("bridge.batch.open_pinned",connect)
        m.start()
        self.addCleanup(m.stop)

    async def transcribe(self,pcm):
        self.calls+=1
        if self.fail==self.calls:raise TimeoutError()
        return Draft("דוגמה",len(pcm)//2,"f"*64 if self.corrupt else hashlib.sha256(pcm).hexdigest())

    async def apply(self,wave=None,**options):
        with journal(self.path) as db:
            return await process(db,self.plan,io.BytesIO(wave or self.wave),**(self.args|options))

    async def test_replay_no_second_connection_and_no_token_in_db(self):
        self.assertEqual((await self.apply())["completed"],2)
        self.assertEqual((await self.apply())["reused"],2)
        self.assertEqual((self.connections,self.calls),(1,2))
        self.assertNotIn(self.args["token"].encode(),self.path.read_bytes())
        self.assertEqual(os.stat(self.path).st_mode & 0o077,0)
        with self.assertRaisesRegex(Refused,"plan_changed"):await self.apply(account="other")
        with self.assertRaisesRegex(Refused,"pcm_changed"):await self.apply(bytes(len(self.wave)))

    async def test_ambiguous_timeout_commits_only_the_first_and_blocks_replay(self):
        self.fail=2
        with self.assertRaises(TimeoutError):await self.apply()
        with journal(self.path) as db:
            self.assertEqual(db.execute("SELECT count(draft),count(*) FROM realtime_parts").fetchone(),(1,2))
        with self.assertRaisesRegex(Refused,"delivery_unconfirmed"):await self.apply()
        self.assertEqual((self.connections,self.calls),(1,2))

    async def test_refusal_and_race(self):
        with self.assertRaisesRegex(Refused,"permission_required"):await self.apply(permitted=lambda _:False)
        self.assertEqual(self.connections,0)
        votes=iter([True,False])
        with self.assertRaisesRegex(Refused,"permission_required"):await self.apply(permitted=lambda _:next(votes))
        self.assertEqual(self.calls,0)
        self.corrupt=True
        with self.assertRaisesRegex(Refused,"draft_mismatch"):await self.apply()
        with self.assertRaisesRegex(Refused,"delivery_unconfirmed"):await self.apply()
        self.assertEqual(self.calls,1)

    async def test_resume_after_local_interruption(self):
        votes=iter([True,True,True,False])
        with self.assertRaisesRegex(Refused,"permission_required"):await self.apply(permitted=lambda _:next(votes))
        self.assertEqual((await self.apply())["reused"],1)
        self.assertEqual((self.connections,self.calls),(2,2))

    async def test_rotate_connections(self):
        self.wave=b"\x08\x04"*(13*TARGET)
        self.plan=Plan.inspect(self.src,io.BytesIO(self.wave))
        self.assertEqual((await self.apply())["completed"],13)
        self.assertEqual(self.connections,2)
