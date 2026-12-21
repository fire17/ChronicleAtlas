"""Materialize a bounded, revision-consistent graph without media paths or biometric vectors."""
from collections import defaultdict
from contextlib import closing
from pathlib import Path
import base64
import json
import sqlite3
from memory.agent import readonly
from memory.word_evidence import read_frame
from portable.atlas_html import safe_json, hash_source
from portable.review_server import media_key, MAX_MS

HERE = Path(__file__).parent
LIMIT = 60_000


def pack(db, media=None, *, zone="UTC"):
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert db.in_transaction
    if db.execute("SELECT count(*) FROM sources").fetchone()[0] > LIMIT:
        raise ValueError("Select a smaller archive for the desktop viewer")
    sources, idx, clips = [], {}, {}
    sessions = {}
    voices = defaultdict(list)
    if 'word_checks' in tables:
        for r in db.execute("""SELECT segment,original_revision,proposed,reason,count(*) FROM word_checks
                              WHERE pass='review-v2' GROUP BY 1,2,3,4"""):
            voices[r[0], r[1]].append([r[2],r[3],r[4]])
    anchors = dict(db.execute("SELECT segment,ordinal FROM anchors")) if 'anchors' in tables else {}
    for uid, wall, a, b, sid, rev, wording, checked, speaker, raw in db.execute("""
        SELECT s.uid,s.wall,s.start_ms,s.end_ms,s.session,r.seq,r.original_review,r.verified,r.speaker,s.payload
        FROM sources s JOIN revisions r ON r.seq=(SELECT max(seq) FROM revisions WHERE source=s.uid)
        ORDER BY s.wall,s.created"""):
        idx[uid] = len(sources)
        ses = sessions.setdefault(sid,len(sessions)+1)
        fields = json.loads(raw)
        if media and "part" in fields:
            part = media.get((sid,str(fields["part"])))
            offset = fields.get('partOffsetMs')
            if (part and part["sha256"] == fields.get("audioSha256")
                and type(offset) is int and 0<=offset<86_400_000 and b>a):
                clips[uid] = (rev, (part,offset,min(MAX_MS,b-a)))
        sources.append([uid,wall,b-a,wording,rev,bool(checked),anchors.get(uid),ses,
                        voices.get((uid,rev),[]),uid in clips,speaker])
    paths = []
    ids = {}
    for key,label,parent in db.execute("SELECT id,label,parent FROM paths ORDER BY id"):
        ids[key] = len(paths)
        paths.append([key,label,parent])
    for row in paths:
        row[2] = ids.get(row[2],-1)
    topics, references, history = defaultdict(list),defaultdict(list),{}
    for entry,path in db.execute("SELECT entry,path FROM topics WHERE leaf=1 ORDER BY entry,path"):
        topics[entry].append(ids[path])
    for entry,source,revision in db.execute("SELECT entry,source,revision FROM citations ORDER BY entry,revision"):
        i = idx[source]
        references[entry].append(i)
        if revision != sources[i][4]:
            history.setdefault(entry,{})[i] = [revision,db.execute(
                "SELECT original_review FROM revisions WHERE source=? AND seq=?",(source,revision)).fetchone()[0]]
    headlines = dict(db.execute("SELECT entry,headline FROM briefing")) if 'briefing' in tables else {}
    evidence = defaultdict(list)
    if 'proof_spans' in tables:
        for entry,s,revision,a,n in db.execute("SELECT entry,source,revision,offset,size FROM proof_spans"):
            i = idx[s]
            line = history.get(entry,{}).get(i,[revision,sources[i][3]])[1]
            if 0<=a<a+n<=len(line):
                evidence[entry].append([i,revision,line[a:a+n]])
    entries,by_id = [],{}
    for k,kind,desc,who,project,relevance,status in db.execute(
            "SELECT id,kind,summary,producer,project,relevance,status FROM entries ORDER BY seq"):
        h = headlines.get(k,'')
        if h and desc.startswith(h+' · '):
            desc = desc[len(h)+3:]
        by_id[k] = len(entries)
        entries.append([k,kind,h,desc,project,relevance,status,who.startswith('navigation:'),
                        topics[k],sorted(references[k]),history.get(k,{}),evidence[k]])
    edges = [[by_id[a],r,by_id[b]] for a,r,b in db.execute("SELECT src,rel,dst FROM links ORDER BY src,dst")]
    # Optional text similarities stay separate from graph edges and speaker evidence.
    vectors = []
    if {'passages','passage_sources'} <= tables:
        model = db.execute("SELECT model FROM passages GROUP BY model ORDER BY count(*) DESC,model LIMIT 1").fetchone()
        if model:
            members = defaultdict(list)
            for pid,uid in db.execute("SELECT pid,source FROM passage_sources WHERE model=? ORDER BY pid,ordinal",model):
                members[pid].append(idx[uid])
            if len(members)<=8192:
                for pid,v in db.execute("SELECT pid,vector FROM passages WHERE model=? ORDER BY pid",model):
                    vectors.append([members[pid],base64.b64encode(v).decode('ascii')])
    return dict(paths=paths,entries=entries,sources=sources,edges=edges,vectors=vectors,zone=zone),clips


def snapshot(path, zone):
    with closing(readonly(path)) as g,read_frame(g.db):
        return pack(g.db,zone=zone)[0]


def page(payload=None):
    live = payload is None
    css = (HERE/'map.css').read_text('utf8')
    js = '\n'.join((HERE/name).read_text('utf8') for name in ('model.js','layout.js','plot.js','reader.js','time.js','lenses.js','folio.js','app.js'))
    if '</script' in js.lower() or '</style' in css.lower():
        raise ValueError('Invalid asset')
    policy = ("default-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; "
              "media-src blob:; connect-src "+("'self'" if live else "'none'")+"; style-src "+hash_source(css)
              +"; script-src "+hash_source(js))
    shell=(HERE/'map.html').read_text('utf8')
    return (shell.replace('@@POLICY@@',policy).replace('@@CSS@@',css).replace('@@JS@@',js)
            .replace('@@GRAPH@@',safe_json(payload)).encode('utf8'),policy+"; frame-ancestors 'none'")
