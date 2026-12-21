"""Revision-bound turn labels on unchanged source text. Never infer temporal splits."""
from contextlib import nullcontext
import re
import unicodedata
from .word_evidence import has_table,read_frame
from .core import MAX,ms,string

OPEN=frozenset("\"'([{«‹‘“‚„׳״")
BIDI=frozenset("\u061c\u200e\u200f\ufeff\u2028\u2029\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def width(text):
    return len(text.encode("utf-16-le"))//2


def _space(char):
    return char.isspace() and char not in "\x1c\x1d\x1e\x1f"


def _token(s):
    j=0
    while j<len(s) and s[j] in OPEN:
        j+=1
    return j<len(s) and unicodedata.category(s[j])[0] in "LNS"


def _require(ok):
    if not ok:raise ValueError("Invalid turn labels or UTF-16 boundary")


def validate(text,turns):
    _require(type(turns) is list and 2<=len(turns)<=16)
    _require(1<=width(text)<=8192)
    coords={0:0}
    units=0
    for i,c in enumerate(text):
        units+=1+int(ord(c)>0xffff)
        coords[units]=i+1
    result=[]
    previous=None
    for turn in turns:
        _require(type(turn) is dict and set(turn)=={"start","speaker"})
        a=turn["start"]
        name=string(turn["speaker"],80)
        _require(type(a) is int and a in coords and a<units)
        _require(name==name.strip() and width(name)<=80 and
                 any(unicodedata.category(c)[0] in "LNS" for c in name) and
                 not re.fullmatch(r"unknown|s[0-9]{3,6}",name,re.I|re.ASCII) and
                 not any(c in BIDI or unicodedata.category(c)=="Cc" for c in name))
        _require(previous!=name)
        pos=coords[a]
        if result:
            _require(pos>result[-1][0] and _space(text[pos-1]) and _token(text[pos:]))
        else:
            _require(pos==0)
        previous=name
        result.append((pos,a,name))
    _require(any(_token(token) for token in text[:result[1][0]].split()))
    return result


def device(row):
    if "speakerTurns" not in row:return []
    _require(row.get("attribution") in ("user_turns","imported_turns") and row.get("speaker")=="unknown")
    validate(row["text"],row["speakerTurns"])
    return row["speakerTurns"]


def labels(db,revision):
    if not has_table(db,"turn_labels"):return []
    return [dict(start=r[0],speaker=r[1]) for r in db.execute(
        "SELECT start_utf16,speaker FROM turn_labels WHERE revision=? ORDER BY start_utf16",(revision,))]


def record(db,revision,text,speaker,turns):
    if turns==[]:return
    _require(speaker=="unknown")
    rows=validate(text,turns)
    db.executemany("INSERT INTO turn_labels VALUES(?,?,?)",[(revision,a,n) for _,a,n in rows])


def inspect(g,uid,*,known=MAX-1,offset=0,length=2500):
    """Page the exact original characters with absolute UTF-16 and code point ranges."""
    with nullcontext() if g.db.in_transaction else read_frame(g.db):
        s=g.source(string(uid,128),known=ms(known))
        text=s["text"]
        data=labels(g.db,s["revision"])
        start=ms(offset)
        stop=min(len(text),start+max(1,min(length,4000)))
        result=dict(uid=uid,revision=s["revision"],type="speaker_annotations",time_scope="source",
                    speaker_verified=False,text_verified=s["verified"],actor=s["actor"],
                    start_ms=s["start_ms"],end_ms=s["end_ms"],offset=start,
                    next=stop if data and stop<len(text) else None,items=[])
        if not data:return result
        positions=validate(text,data)+[(len(text),width(text),None)]
        for (a,u,speaker),(b,v,_) in zip(positions,positions[1:]):
            i,j=max(a,start),min(b,stop)
            if i<j:
                result["items"].append(dict(speaker=speaker,start=a,end=b,start_utf16=u,end_utf16=v,
                                            offset=i,quote=text[i:j],partial=(a,b)!=(i,j)))
        return result
