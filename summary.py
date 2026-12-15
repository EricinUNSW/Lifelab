"""Summarize audit outputs. Never coalesce or delete source records."""
import csv,sys,collections
from pathlib import Path

def summarize(root):
    def rows(name):
        with (Path(root)/(name+'.csv')).open() as f:return list(csv.DictReader(f))
    left,right=[{r['id']:r for r in rows(n)} for n in ('scout','material')]
    print('common',len(left.keys()&right.keys()))
    for title,data in [('scout',left),('material',right),('union',left|right)]:
        parts={v for r in data.values() for v in r['parts'].split()}
        print(title,'layouts',len(data),'mismatch',sum(r['id']!=r['code'] for r in data.values()),
              'separable',sum(' ' in r['parts'] for r in data.values()),'components',len(parts),
              'multisets',len({r['parts'] for r in data.values()}))
    reactions=rows('reactions');candidates=rows('candidates')
    for title,data in [('all',reactions),('candidates',candidates)]+[(k,[r for r in reactions if r['kind']==k]) for k in sorted({r['kind'] for r in reactions})]:
        print(title,len(data),'passed',sum(int(r['ok']) for r in data),'contacts',len({r['contact'] for r in data}),
              'cores',len({r['core'] for r in data}),'removed',sum(int(r['removed']) for r in data))
    print('candidate/reaction ID overlap',len({r['id'] for r in reactions}&{r['id'] for r in candidates}))
    if (Path(root)/'repeats.csv').exists():
        a=rows('repeats')
        for key in ['duration','exact_phase_return','three_round_spacing']:
            b=[r for r in a if int(r[key])]
            print(key,len(b),'pairs',len({tuple(sorted([r['src'],r['dst']])) for r in b}))
if __name__=='__main__':summarize(sys.argv[1])
