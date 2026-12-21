"""Build a local ASR comparison from a sibling Atlas snapshot and aligned draft alternatives.

Input is UTF-8 JSONL, one segment per line, with sessionId, model, text, start_ms
and end_ms in cumulative media time. Use one recording per export. The model field
must identify the specific pass including language/segmentation policy.
"""
from __future__ import annotations

from collections import Counter
import argparse
import itertools
import json
import os
from pathlib import Path
import re
import tempfile
import unicodedata
from urllib.parse import quote

if __package__:
    from . import atlas_html as atlas
    from .review_server import records, DATA, SETTINGS
else:
    import atlas_html as atlas
    from review_server import records, DATA, SETTINGS

MAX_TOTAL = 96_000_000
MAX_WINDOWS = 25_000
NEGATION = set("no never not don't cannot none without nothing לא לעולם בלי אין אינו איני אינה אינם לאו אל ולא שאין לאף איננו ليس لم لا بدون ما لن مش".split())


def need(valid):
    if not valid:
        raise ValueError("Invalid source, time or limit for comparison")


def tokens(text):
    text=unicodedata.normalize("NFKC",text).casefold().replace("’","'")
    return re.findall(r"[^\W_]+(?:'[^\W_]+)?",text)


def features(text):
    words=tokens(text)
    numbers=tuple(re.findall(r"\d+(?:[./:,\-]\d+)*",text))
    negative=tuple(sorted(w for w in words if w in NEGATION))
    pairs=Counter(zip(words,words[1:])) if len(words)>1 else Counter(words)
    return numbers,negative,pairs


def delta(a,b):
    n1,u1,x=features(a)
    n2,u2,y=features(b)
    common=sum((x&y).values())
    total=sum(x.values())+sum(y.values())
    return {"numbers":n1!=n2,"negation":u1!=u2,
            "difference":round(1-2*common/total,3) if total else 0.}


def alternatives(path,session):
    need(path.is_file() and 0<path.stat().st_size<=48_000_000)
    names={}
    with path.open("rb") as stream:
        for i,line in enumerate(stream,1):
            need(i<=200_000 and len(line)<=160_000)
            row=json.loads(line)
            need(isinstance(row,dict) and row.get("sessionId")==session)
            name=row["model"]
            need(isinstance(name,str) and 0<len(name)<=120 and name.strip() and "\x00" not in name)
            k=names.setdefault(name,len(names)+1)
            need(k<=4)
            a,b=row["start_ms"],row["end_ms"]
            text=row["text"]
            need(type(a) is int and type(b) is int and 0<=a<=b<2**50)
            need(isinstance(text,str) and len(text)<=32768 and "\x00" not in text)
            yield k,name,a,b,text


def collect(snapshot,other,seconds=24):
    need(5<=seconds<=120)
    width=seconds*1000
    stream=records(snapshot)
    tag,_=next(stream)
    need(tag==SETTINGS)
    groups={}
    session=None
    count=0
    clock=None
    labels=[]
    def put(k,a,b,text,anchor=None,flags=None):
        tick=(a+b)//(2*width)
        bucket=groups.setdefault(tick,dict(at=tick*width,passes={}))
        need(len(groups)<=MAX_WINDOWS)
        value=dict(a=a,b=b,t=text)
        if anchor:
            value.update(id=anchor,**flags)
        bucket["passes"].setdefault(k,[]).append(value)
    for tag,chunk in stream:
        need(tag==DATA and isinstance(chunk,list))
        for raw in chunk:
            count+=1
            row=atlas.validate(raw)
            need(count<=atlas.MAX_ROWS and (session is None or session==row["sessionId"]))
            session=row["sessionId"]
            a=row["offsetMs"]
            b=a+row["endAt"]-row["startedAt"]
            need(type(a) is int and type(b) is int and 0<=a<=b<2**50)
            if clock is None:clock=row["startedAt"]-a
            put(0,a,b,row["text"],count,dict(speaker=row.get("speaker") or "unknown",
                overlap=bool(row.get("overlap")),verified=bool(row.get("verified"))))
    need(count>0)
    for k,name,a,b,text in alternatives(other,session):
        if k>len(labels):labels.append(name)
        put(k,a,b,text)
    need(labels)
    buckets=[]
    for _,g in sorted(groups.items()):
        layers=[sorted(g["passes"].get(i,[]),key=lambda s:s["a"]) for i in range(len(labels)+1)]
        texts=[" ".join(seg["t"] for seg in items) for items in layers]
        comparisons=[delta(a,b) for a,b in itertools.combinations(texts,2) if a.strip() and b.strip()]
        buckets.append(dict(at=g["at"],layers=layers,gap=any(not t.strip() for t in texts),
            numbers=any(c["numbers"] for c in comparisons),negation=any(c["negation"] for c in comparisons),
            overlap=any(r["overlap"] for r in layers[0]),
            difference=max((c["difference"] for c in comparisons),default=0.)))
    return dict(atlas=quote(snapshot.name,safe="._-"),width=width,models=labels,buckets=buckets,
                sources=count)


def build(snapshot,alternatives_file,output,*,seconds=24,force=False):
    source,drafts,out=map(Path,(snapshot,alternatives_file,output))
    need(source.parent.resolve()==out.parent.resolve() and out.suffix.lower()==".html"
         and source.suffix.lower()==".html" and out.resolve() not in {source.resolve(),drafts.resolve()})
    if out.exists() and not force:raise FileExistsError()
    here=Path(__file__).resolve().parent
    js=(here/"variants.js").read_text(encoding="utf8")
    css=(here/"variants.css").read_text(encoding="utf8")
    need("</script" not in js.lower() and "</style" not in css.lower())
    payload=collect(source,drafts,seconds)
    encoded=atlas.safe_json(payload)
    need(len(encoded.encode())<=MAX_TOTAL)
    csp=("default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; "
         "style-src "+atlas.hash_source(css)+"; script-src "+atlas.hash_source(js))
    header=f"""<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><meta http-equiv="Content-Security-Policy" content="{csp}">
<title>Atlas · השוואת תמלולים</title><style>{css}</style></head>
<body><header id="header"></header><main><section id="controls"></section>
<div id="layout"><aside id="queue"></aside><section id="sheets"></section></div></main>
<noscript>JavaScript is required.</noscript><script type="application/json" id="drafts">"""
    temp=None
    try:
        with tempfile.NamedTemporaryFile("w",dir=out.parent,encoding="utf8",delete=False) as tmp:
            temp=Path(tmp.name)
            tmp.writelines([header,encoded,"</script><script>",js,"</script></body></html>"])
            tmp.flush()
            os.fsync(tmp.fileno())
        if force:os.replace(temp,out)
        else:os.link(temp,out)
    finally:
        if temp:temp.unlink(missing_ok=True)
    return len(payload["buckets"])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("snapshot")
    p.add_argument("drafts")
    p.add_argument("output")
    p.add_argument("--seconds",type=int,default=24)
    p.add_argument("--force",action="store_true")
    args=p.parse_args()
    try:
        count=build(args.snapshot,args.drafts,args.output,seconds=args.seconds,force=args.force)
        print(f"{count} private comparison windows")
    except (OSError,ValueError,KeyError,TypeError,StopIteration,OverflowError,RecursionError):
        p.error("Check input, output location, time alignment and size limits.")


if __name__=="__main__":
    main()
