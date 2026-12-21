"""Pause-aware PCM slicing and crash-safe, opt-in processing for a single original file.

The caller authenticates the compressed source and supplies a *new* deterministic
decoded PCM stream for each pass. Only checksums and completed draft text persist.
"""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import struct
from contextlib import AsyncExitStack, contextmanager
from dataclasses import dataclass
from time import monotonic

from .realtime import RATE, MODEL, PROMPT, Draft, open_pinned, endpoint, expected_route, require

FRAME = RATE // 50
TARGET = RATE * 24
MINIMUM = RATE // 10
WINDOW = 15 * FRAME
LOOKBACK = RATE * 2
VERSION = "pcm-pause-1"


def _digest(s):
    require(isinstance(s,str) and re.fullmatch("[a-f0-9]{64}",s),"invalid_digest")
    return s


def _cut(data):
    """Find a low-energy 300 ms window. Resolve ties toward the end."""
    region=memoryview(data)[(TARGET-LOOKBACK)*2:TARGET*2]
    values=struct.unpack("<%dh"%LOOKBACK,region)
    power=[sum(v*v for v in values[i:i+FRAME]) for i in range(0,LOOKBACK,FRAME)]
    n=WINDOW//FRAME
    cost,negative=min((sum(power[i:i+n]),-i) for i in range(len(power)-n+1))
    # A 12 dB trough relative to adjacent audio or very soft absolute level.
    if cost>WINDOW*100**2 and cost*len(power)*16>sum(power)*n:
        return TARGET
    return TARGET-LOOKBACK-negative*FRAME+WINDOW//2


def split(stream):
    """Read at most 24.1 s ahead. Emit every sample exactly once, including the last."""
    buf=bytearray()
    limit=2*(TARGET+MINIMUM)
    while True:
        block=stream.read(limit-len(buf))
        require(isinstance(block,bytes) and len(block)<=limit-len(buf),"invalid_reader")
        if not block:
            require(2*MINIMUM<=len(buf)<limit and len(buf)%2==0,"invalid_tail")
            yield bytes(buf)
            return
        buf.extend(block)
        if len(buf)==limit:
            n=2*_cut(buf)
            yield bytes(buf[:n])
            del buf[:n]


@dataclass(frozen=True)
class Span:
    start: int
    samples: int
    digest: str

    @classmethod
    def of(cls,start,pcm):
        return cls(start,len(pcm)//2,hashlib.sha256(pcm).hexdigest())


@dataclass(frozen=True)
class Plan:
    source: str
    spans: tuple[Span,...]

    @classmethod
    def inspect(cls,source,stream):
        _digest(source)
        start=0
        spans=[]
        for pcm in split(stream):
            item=Span.of(start,pcm)
            spans.append(item)
            start+=item.samples
        return cls(source,tuple(spans))

    def binding(self,origin,account):
        _digest(self.source)
        expected_route("0"*32,account)
        head="|".join([VERSION,MODEL,PROMPT,endpoint(origin),account,self.source])
        h=hashlib.sha256(head.encode())
        expected=0
        require(0<len(self.spans)<=100_000,"plan_size")
        for span in self.spans:
            require(span.start==expected and MINIMUM<=span.samples<=TARGET+MINIMUM,"invalid_span")
            h.update(struct.pack("<QQ",expected,span.samples))
            h.update(bytes.fromhex(_digest(span.digest)))
            expected+=span.samples
        return h.hexdigest()


@contextmanager
def journal(path):
    """Use a private directory. Do not share the journal across users."""
    fd=os.open(path,os.O_RDWR|os.O_CREAT|getattr(os,"O_NOFOLLOW",0),0o600)
    try:
        require(os.fstat(fd).st_mode & 0o077==0,"journal_permissions")
    finally:
        os.close(fd)
    db=sqlite3.connect(path,isolation_level=None,timeout=10)
    try:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA secure_delete=ON")
        db.execute("""CREATE TABLE IF NOT EXISTS realtime_parts (
            source TEXT NOT NULL,binding TEXT NOT NULL,ordinal INTEGER NOT NULL,
            start INTEGER NOT NULL,samples INTEGER NOT NULL,digest TEXT NOT NULL,
            draft TEXT,PRIMARY KEY(source,ordinal)) WITHOUT ROWID""")
        yield db
    finally:
        db.close()


def _completed(db,source,binding):
    n,wrong,pending,last=db.execute("""SELECT COUNT(*),SUM(binding<>?),SUM(draft IS NULL),MAX(ordinal)
        FROM realtime_parts WHERE source=?""",(binding,source)).fetchone()
    require(not wrong and (not n or last==n-1),"plan_changed")
    require(not pending,"delivery_unconfirmed")
    return n


def _reserve(db,source,binding,ordinal,span):
    db.execute("BEGIN IMMEDIATE")
    try:
        require(_completed(db,source,binding)==ordinal,"concurrent_sender")
        db.execute("INSERT INTO realtime_parts VALUES(?,?,?,?,?,?,NULL)",
                   (source,binding,ordinal,span.start,span.samples,span.digest))
        db.execute("COMMIT")
    except BaseException:
        db.rollback()
        raise


async def process(db,plan,stream,*,origin,account,token,permitted):
    """Run sequentially with fresh route verification on reconnect. Never retry ambiguous delivery."""
    require(db.isolation_level is None and not db.in_transaction,"journal_transaction")
    binding=plan.binding(origin,account)
    done=_completed(db,plan.source,binding)
    require(done<=len(plan.spans),"plan_changed")
    n=0
    async with AsyncExitStack() as session:
        client=None
        for i,pcm in enumerate(split(stream)):
            require(i<len(plan.spans),"unexpected_pcm")
            span=plan.spans[i]
            require(Span.of(span.start,pcm)==span,"pcm_changed")
            n+=1
            if i<done:
                continue
            require(permitted(plan.source) is True,"permission_required")
            if not client or left==0 or monotonic()>=renew:
                await session.aclose()
                client=await session.enter_async_context(open_pinned(origin,account,token))
                left,renew=12,monotonic()+240
            require(permitted(plan.source) is True,"permission_required")
            _reserve(db,plan.source,binding,i,span)
            reply=await client.transcribe(pcm)
            require(isinstance(reply,Draft) and reply.model==MODEL and reply.status=="machine_proposal"
                    and reply.samples==span.samples and reply.digest==span.digest
                    and isinstance(reply.text,str) and 0<len(reply.text)<=16384 and "\x00" not in reply.text,
                    "draft_mismatch")
            require(permitted(plan.source) is True,"permission_changed")
            saved=db.execute("""UPDATE realtime_parts SET draft=?
                WHERE source=? AND binding=? AND ordinal=? AND draft IS NULL AND digest=?""",
                (reply.text,plan.source,binding,i,span.digest)).rowcount
            require(saved==1,"journal_changed")
            left-=1
    require(n==len(plan.spans),"missing_pcm")
    return dict(total=n,reused=done,completed=n-done)
