"""Synthetic capacity check. All results are aggregate timing and resource measurements."""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import resource
import sqlite3
import statistics
import tempfile
import time
from memory import Atlas, canonical
from memory.agent import query, readonly

DAY=86_400_000
EPOCH=1_735_689_600_000
ITEMS=DAY//30_000


def populate(g, day):
    sid=f"sim-{day}"
    wall=EPOCH+day*DAY
    for base in range(0,ITEMS,120):
        with g.atomic():
            citations=[]
            for i in range(base,base+120):
                q=day*ITEMS+i
                subject=(q//10)%19
                label=("work","life","learning")[subject%3]
                body=f"בדיקת תיעוד שלום يوم حوار conversation {label} project{subject} sample{q}"
                citations.append(g.ingest(dict(sessionId=sid,id=str(q),start_ms=i*30000,
                    end_ms=(i+1)*30000,startedAt=wall+i*30000,speaker=f"S{i%3+1:03}",text=body)))
                if (i+1)%10==0:
                    g.propose(citations,kind=("action","idea","question")[(q//10)%3],
                              summary=f"proposal {q}",producer="synthetic",relevance=(q%37)/36,
                              topics=[[label,f"Project {subject}"],["Daily",f"Part {i//120}"]],
                              project=f"project{subject}",perspective="multiple")
                    citations=[]


def timings(g, d):
    start=EPOCH+(d-1)*DAY
    number=d*ITEMS
    requests={
        "latest":("wiki",dict(topic=["Daily"],limit=12)),
        "branch":("wiki",dict(topic=["Daily","Part 23"],start=start,limit=12)),
        "priority":("wiki",dict(topic=["work"],order="priority",limit=12)),
        "recent_sources":("search",dict(start=start,limit=12)),
        "specific":("search",dict(query=f"sample{number-1}",limit=12)),
        "date_and_topic":("browse",dict(start=start,topic=["work"],limit=5)),
        "current_state":("browse",dict(project="project7",valid=start+DAY,limit=5)),
        "changes":("changes",dict(since=g.position()-100,limit=12))}
    for name,(operation,args) in requests.items():
        times=[]
        for _ in range(4):
            t=time.perf_counter()
            result=query(g,operation,args)
            size=len(canonical(result).encode())
            times.append(round((time.perf_counter()-t)*1000,3))
            assert result["items"] and size<=24000, name
            if name=="latest":
                assert result["items"][0]["last_wall"]==start+DAY-30000
        print(json.dumps(dict(days=d,operation=name,bytes=size,first_ms=times[0],
            repeat_median_ms=statistics.median(times[1:]))),flush=True)


def main(days):
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"sim.sqlite"
        with closing(Atlas(path)) as g:
            t=time.perf_counter()
            for day in range(days):
                populate(g,day)
                if day+1 in (1,30,90,180,365,days):
                    hrs=(day+1)*24
                    g.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    print(json.dumps(dict(days=day+1,observations=g.position(),sources=(day+1)*ITEMS,
                        database_bytes=path.stat().st_size,bytes_per_hour=round(path.stat().st_size/hrs),
                        elapsed_s=round(time.perf_counter()-t,2),
                        peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                        sqlite=sqlite3.sqlite_version)),flush=True)
                    with closing(readonly(path)) as reader:
                        timings(reader,day+1)
            assert g.db.execute("SELECT count(*) FROM sources").fetchone()[0]==days*ITEMS
            assert g.db.execute("SELECT count(*) FROM entries").fetchone()[0]==days*ITEMS//10
            assert g.db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
            assert not g.db.execute("PRAGMA foreign_key_check").fetchone()


if __name__=="__main__":
    parse=argparse.ArgumentParser()
    parse.add_argument("--days",type=int,choices=[1,30,365],default=1)
    main(parse.parse_args().days)
