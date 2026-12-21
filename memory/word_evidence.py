"""Bounded read-only access to original token attribution and optional local comparison layers."""
from __future__ import annotations
import json
import math
from .core import canonical, ms, string


def has_table(db,name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name=? AND type='table'",(name,)).fetchone() is not None


def page(g,uid,*,offset=0,limit=24,budget=12000,comparison="review-v1"):
    """Original machine tokenization, with any current human edits signposted separately."""
    from contextlib import nullcontext
    with nullcontext() if g.db.in_transaction else read_frame(g.db):
        return _words(g,uid,ms(offset),max(1,min(limit,64)),
                      max(2048,min(48000,budget)),string(comparison,64,blank=True))


class read_frame:
    def __init__(self,db):
        self.db=db

    def __enter__(self):
        self.db.execute("BEGIN")

    def __exit__(self,*args):
        self.db.rollback()


def _words(g,uid,start,limit,budget,comparison):
    s=g.source(string(uid,128),full=True)
    raw=s["raw"]
    original=raw.get("words",[])
    if not isinstance(original,list) or any(not isinstance(w,dict) or type(w.get("text")) is not str
                                             for w in original):
        raise ValueError("Invalid source tokens")
    if original and "".join(w["text"] for w in original)!=s["original"]:
        raise ValueError("Token text does not match original")
    created=g.db.execute("SELECT created FROM sources WHERE uid=?",(uid,)).fetchone()[0]
    stale=s["revision"]!=created
    result=dict(uid=uid,session=s["session"],type="original_automatic_words",verified=False,
                original_revision=created,current_revision=s["revision"],source_edited=stale,
                size=len(original),offset=start,items=[],cursor=None)
    end=min(start+limit,len(original))
    checks={}
    if comparison and start<end and has_table(g.db,"word_checks"):
        for row in g.db.execute("""SELECT ordinal,prior,proposed,reason,agree_ticks,risk_ticks,total_ticks
              FROM word_checks WHERE segment=? AND pass=? AND ordinal>=? AND ordinal<? AND original_revision=?
              ORDER BY ordinal""",(uid,comparison,start,end,created)):
            idx,prior,proposal,reason,a,r,n=row
            if not 0<=a<=n or not 0<=r<=n:
                raise ValueError("Invalid voice check")
            checks[idx]=dict(pass_name=comparison,initial=prior,proposed=proposal,reason=reason,
                             support_bins=a,risk_bins=r,window_bins=n,bin_ms=10)
    left=budget-120-len(canonical(result).encode())
    for i in range(start,end):
        v=original[i]
        item={"ordinal":i,"text":v["text"]}
        for name in ["speaker","attribution","cross_check","lexical","method"]:
            value=v.get(name)
            if type(value) is str and len(value)<=128:
                item[name]=value
        a,b=v.get("start_ms"),v.get("end_ms")
        if type(a) is int and type(b) is int and a>=0 and b>a:
            item.update(start_ms=a,end_ms=b)
        p=v.get("probability")
        if type(p) in (int,float) and 0<=p<=1 and math.isfinite(p):
            item["token_probability"]=p
        if i in checks:
            item["voice_check"]=checks[i]
        size=len(canonical(item).encode())+2
        if size>left:
            if result["items"]:
                result["cursor"]=i
                break
            item=dict(ordinal=i,expand_source=True,
                      character_offset=sum(len(x["text"]) for x in original[:i]),length=len(v["text"]))
            size=len(canonical(item).encode())+2
        left-=size
        result["items"].append(item)
    if end<len(original) and result["cursor"] is None:
        result["cursor"]=end
    return result


def drafts(g,uid,*,model,offset=0,limit=10,budget=12000):
    """Alternate transcript segments overlapping a source in cumulative media time."""
    from contextlib import nullcontext
    with nullcontext() if g.db.in_transaction else read_frame(g.db):
        string(model,64)
        offset=ms(offset)
        s=g.source(string(uid,128))
        result=dict(uid=uid,session=s["session"],model=model,type="alternate_machine_transcript",
                    verified=False,items=[],cursor=None)
        if not has_table(g.db,"transcript_passes"):
            result["available"]=False
            return result
        left=max(2048,min(48000,budget))-len(canonical(result).encode())-200
        limit=min(32,max(1,limit))
        result["available"]=True
        rows=g.db.execute("""SELECT a.part,p.ordinal,p.start_ms,p.end_ms,p.text,p.revision
            FROM transcript_passes p JOIN audio_parts a ON a.segment=p.part_source
            JOIN sources s ON s.uid=a.segment
            WHERE s.session=? AND p.pass=? AND p.start_ms<? AND p.end_ms>?
            ORDER BY p.start_ms,a.part,p.ordinal LIMIT ? OFFSET ?""",
            (s["session"],model,s["end_ms"],s["start_ms"],limit+1,offset))
        for row in rows:
            item=dict(row)
            size=len(canonical(item).encode())+2
            if len(result["items"])>=limit or (left<size and result["items"]):
                result["cursor"]=offset+len(result["items"])
                break
            if size>left:
                item["text_length"]=len(item["text"])
                item["text_truncated"]=True
                item["text"]=item["text"][:max(1,(left-400)//6)]
                size=len(canonical(item).encode())+2
                if size>left:
                    raise ValueError("Draft metadata exceeds budget")
            left-=size
            result["items"].append(item)
        return result


def overlaps(g,uid,*,model,offset=0,limit=8,budget=8000):
    """Read optional two-voice hypotheses overlapping a source, without exposing audio or embeddings."""
    from contextlib import nullcontext
    with nullcontext() if g.db.in_transaction else read_frame(g.db):
        string(model,64)
        offset=ms(offset)
        source=g.source(string(uid,128))
        result=dict(uid=uid,session=source["session"],model=model,type="separated_channel_hypotheses",
                    verified=False,voice_ids="session_local_candidates",items=[],cursor=None)
        if not has_table(g.db,"overlap_hypotheses"):
            result["available"]=False
            return result
        result["available"]=True
        left=max(2048,min(48000,budget))-len(canonical(result).encode())-80
        limit=max(1,min(32,limit))
        rows=g.db.execute("""SELECT a.part,a.digest,h.start_ms,h.end_ms,h.draft,h.details
            FROM overlap_hypotheses h JOIN audio_parts a ON a.segment=h.part_source
            JOIN sources s ON s.uid=a.segment
            WHERE s.session=? AND h.pass=? AND h.start_ms<? AND h.end_ms>?
            ORDER BY h.start_ms,a.part LIMIT ? OFFSET ?""",
            (source["session"],model,source["end_ms"],source["start_ms"],limit+1,offset))
        for part,digest,start,end,draft,details in rows:
            if len(details)>524288:
                raise ValueError("Invalid separation hypothesis")
            data=json.loads(details)
            status="draft" if draft else "abstain"
            if (data["sha256"]!=digest or data["part"]!=part or data["status"]!=status or
                not ms(start)<ms(end) or ms(data["endMs"])-ms(data["startMs"])!=end-start):
                raise ValueError("Invalid media pointer")
            flags=data.get("flags",[])
            if type(flags) is not list or len(flags)>32:
                raise ValueError("Invalid flags")
            item=dict(part=part,start_ms=start,end_ms=end,status=status,flags=[string(f,128) for f in flags])
            if draft:
                a,b=data["channels"]
                item["channels"]=[]
                for channel in (a,b):
                    voice=channel["voice"]
                    if type(voice) is not int or not -1<=voice<128:
                        raise ValueError("Invalid voice hypothesis")
                    text=string(channel["text"],32768,blank=True)
                    item["channels"].append(dict(candidate=voice if voice>=0 else None,text=text))
            size=len(canonical(item).encode())+2
            if len(result["items"])>=limit or (size>left and result["items"]):
                result["cursor"]=offset+len(result["items"])
                break
            if size>left:
                item=dict(part=part,start_ms=start,end_ms=end,status=status,omitted_for_budget=True)
                size=len(canonical(item).encode())+2
            result["items"].append(item)
            left-=size
        return result
