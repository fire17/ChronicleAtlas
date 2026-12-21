"""Compare word-level voice hypotheses with a source-bound, private Atlas snapshot."""
from __future__ import annotations

import argparse
import hashlib
import gzip
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import quote

if __package__:
    from . import atlas_html as atlas
    from .review_server import records, DATA, SETTINGS
else:
    import atlas_html as atlas
    from review_server import records, DATA, SETTINGS

CHECKS = ("consistent","additional","overlap","conflict","boundary","weak","timing")
MAX_WORDS=200_000


def need(ok):
    if not ok:
        raise ValueError("Invalid or misaligned review data")


def signature(row):
    """Bind checks to a specific source, session, revision, timing and word list."""
    payload=[row["sessionId"],row["id"],row.get("revision",0),row["text"],row["offsetMs"],
             [[w["text"],w.get("start_ms"),w.get("end_ms"),w.get("speaker")] for w in row["words"]]]
    return hashlib.sha256(atlas.safe_json(payload).encode("utf8")).hexdigest()


def assemble(snapshot,checks):
    source=records(snapshot)
    tag,_=next(source)
    need(tag==SETTINGS)
    need(0<checks.stat().st_size<=48_000_000)
    samples=[]
    total=0
    remaining=48_000_000
    with (gzip.open(checks,"rb") if checks.suffix==".gz" else checks.open("rb")) as rows:
        meta=json.loads(rows.readline(20001))
        need(meta["schema"]=="atlas-voice-map/1")
        voices=atlas.speaker_list(meta["voices"])
        need(0<len(voices)<=16 and len(set(voices))==len(voices)
             and all(v.strip() and v!="unknown" for v in voices))
        indexes={v:i for i,v in enumerate(voices)}
        for tag,block in source:
            need(tag==DATA)
            for raw in block:
                item=atlas.validate(raw,include_words=True)
                need(item["sessionId"]==meta["sessionId"] and len(samples)<atlas.MAX_ROWS)
                line=rows.readline(524289)
                remaining-=len(line)
                need(remaining>=0)
                row=json.loads(line)
                need(len(row["checks"])==len(item["words"]) and signature(item)==row["signature"])
                need("".join(w["text"] for w in item["words"])==item["text"])
                line=[]
                for w,v in zip(item["words"],row["checks"],strict=True):
                    new,reason,agree,risk,bins,other=v
                    old=indexes.get(w.get("speaker"),-1)
                    need(all(type(x) is int for x in (new,agree,risk,bins))
                         and 0<=agree<=bins<=2**40 and 0<=risk<=bins
                         and reason in CHECKS and -2<=new<len(voices))
                    need((new>=0)==(reason in CHECKS[:2]) and (new==-2)==(reason=="overlap"))
                    need(reason!="consistent" or old==new)
                    need(reason!="additional" or old==-1)
                    need(isinstance(other,list) and len(other)<=len(voices)
                         and all(type(k) is int and 0<=k<len(voices) for k in other))
                    a,b=w.get("start_ms"),w.get("end_ms")
                    need((a is not None and b is not None and b>a) or reason=="timing")
                    line.append([w["text"],a,b,old,new,CHECKS.index(reason),agree,risk,bins,other])
                    total+=1
                need(total<=MAX_WORDS)
                samples.append([item["offsetMs"],item.get("part"),line])
        need(not rows.read(1) and total)
    return dict(atlas=quote(snapshot.name,safe="._-"),voices=voices,rows=samples,
                local_confirmation=meta.get("local_confirmation") is True)


def render(payload,*,clips=False):
    here=Path(__file__).resolve().parent
    css=(here/"voice_map.css").read_text("utf8")
    js=(here/"voice_map.js").read_text("utf8")
    if clips:
        js=(here/"clip_client.js").read_text("utf8")+"\n"+js
    need("</script" not in js.casefold() and "</style" not in css.casefold())
    encoded=atlas.safe_json(payload)
    need(len(encoded.encode())<=48_000_000)
    csp=("default-src 'none'; base-uri 'none'; form-action 'none'; "
         +("connect-src 'self'; media-src blob:; " if clips else "connect-src 'none'; ")+
         "style-src "+atlas.hash_source(css)+"; script-src "+atlas.hash_source(js))
    head=f"""<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><meta http-equiv="Content-Security-Policy" content="{csp}">
<title>Atlas · מפת הקולות</title><style>{css}</style></head>
<body><header></header><main><section id="explore"></section>
<div id="review"><section id="context"></section><aside id="details"></aside></div>
<footer></footer></main><noscript>JavaScript is required.</noscript>
<script type="application/json" id="source">"""
    return (head,encoded,"</script><script>",js,"</script></body></html>"),csp


def listening_page(snapshot,checks,eligible):
    payload=assemble(snapshot,checks)
    payload["atlas"]="./"
    # Clip IDs are issued from validated host rows. No caller controls a pathname or seek range.
    payload["clips"]={str(k):sorted(v[2]) for k,v in eligible.items()}
    chunks,policy=render(payload,clips=True)
    return [x.encode() for x in chunks],policy+"; frame-ancestors 'none'"


def build(snapshot,checks,dest,*,force=False):
    src,checks,out=map(Path,(snapshot,checks,dest))
    need(src.parent.resolve()==out.parent.resolve() and src.suffix.lower()==out.suffix.lower()==".html"
         and out.resolve() not in (src.resolve(),checks.resolve()))
    if out.exists() and not force:
        raise FileExistsError
    chunks,_=render(assemble(src,checks))
    temp=None
    try:
        with tempfile.NamedTemporaryFile("w",dir=out.parent,encoding="utf8",delete=False) as f:
            temp=Path(f.name)
            f.writelines(chunks)
            f.flush()
            os.fsync(f.fileno())
        if force:
            os.replace(temp,out)
        else:
            os.link(temp,out)
    finally:
        if temp:temp.unlink(missing_ok=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("snapshot")
    p.add_argument("checks")
    p.add_argument("destination")
    p.add_argument("--force",action="store_true")
    a=p.parse_args()
    build(a.snapshot,a.checks,a.destination,force=a.force)
