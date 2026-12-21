"""Synthetic, public river-restoration project for testing and demos."""
from memory.core import Atlas
from pathlib import Path
from contextlib import closing
import sys

ROOTS = ['Restoration','Wildlife','Community','Flood risk','Field notes','Funding','ארכיון','الحدائق']
BRANCHES = ['Wetlands','Flow','Sampling','Volunteers','Walkways','Permits','Silt removal']
EPOCH = 1778158800000

def add(g,i,text):
    return g.ingest(dict(session='rivers',id=str(i),start_ms=i*15000,end_ms=i*15000+12800,
                         wall_start_ms=EPOCH+i*15000,text=text))

def build(path, total=200):
    with closing(Atlas(path)) as g:
        g.db.execute('CREATE TABLE word_checks (segment, original_revision, proposed, reason, pass)')
        previous=None
        for i in range(total):
            title=ROOTS[0 if i%2==0 else 1+((i//2)%7)]
            branch=BRANCHES[(i//2)%len(BRANCHES)] if title==ROOTS[0] else 'Area '+str(i%5+1)
            ids=[]
            for j in range(10):
                v=10*i+j
                text='Will the wetlands hold water in summer?' if not v else (
                    'מים קרים <script>throw 1</script>' if v==12 else
                    'We revisited '+branch+' near station '+str(v)+'.')
                r=add(g,v,text)
                ids.append(r)
                g.db.execute('INSERT INTO word_checks VALUES(?,?,?,?,?)',
                             (r,g.source(r)['revision'],None if j%4==0 else 'Voice '+str(1+j%3),
                              'overlap' if j%4==0 else 'match','review-v2'))
            topics=[[title,branch,'Reach '+str(i%4+1)]]
            g.propose(ids,kind='note',summary=branch+' survey '+str(i),topics=topics,producer='navigation:mock')
            if i%3!=2:
                previous=g.propose(ids[:2],kind=['action','idea','note','question'][i%4],
                    summary='Check '+branch+' after the next rain at site '+str(i+1)+'.',topics=topics,
                    producer='fixture',project='River survey',links=[('related',previous)] if previous else [])
        g.review(ids[0],base=g.source(ids[0])['revision'],text='Revised field notes.',actor='editor')

def update(path):
    with closing(Atlas(path)) as g:
        last=add(g,3000,'Fresh tributary')
        g.propose([last],kind='note',summary='A new branch appears',topics=[['Tributary']],producer='fixture')

if __name__=='__main__':
    path=Path(sys.argv[1])
    if sys.argv[2:]==['--append'] and path.is_file():
        update(path)
    elif not path.exists() and not sys.argv[2:]:
        build(path)
    else:
        raise SystemExit("Choose a new path for the synthetic demo.")
