"""Read-only LifeScout / LifeChem audit. Use an offline copy with WAL."""
from chain import *
from multiprocessing import Pool
from functools import lru_cache
import csv

def split(p):
    """Connect each live cell to all live parents, including periodic wrap.
    Accept a partition only after exact B3/S23 replay, including dead space."""
    frames,(dx,dy)=p
    n=len(frames)
    remaining={(i,x,y) for i,f in enumerate(frames) for x,y in f}
    pieces=[]
    while remaining:
        queue=[remaining.pop()]
        for i,x,y in queue:
            for j in (i-1,i+1):
                q,r=divmod(j,n)
                for u,v in itertools.product(range(-1,2),repeat=2):
                    k=r,x+u-q*dx,y+v-q*dy
                    if k in remaining:
                        remaining.remove(k)
                        queue.append(k)
        stack=[set() for _ in frames]
        for i,x,y in queue: stack[i].add((x,y))
        pieces.append(stack)
    if len(pieces)==1:return [frames[0]]
    def valid(s):
        return s[0] and all(step(f)==(s[i+1] if i+1<n else shift(s[0],dx,dy)) for i,f in enumerate(s))
    good=[]; rest=[set() for _ in frames]
    for s in pieces:
        if valid(s):good.append(frozenset(s[0]))
        else:
            for f,g in zip(rest,s):f.update(g)
    if any(rest):
        if not valid(rest):return [frames[0]]
        good.append(frozenset(rest[0]))
    return sorted(good,key=sorted)

@lru_cache(50000)
def proof(c):return cycle(c)

def objects(row):
    code,raw=row
    p=proof(frozenset(read_rle(raw)))
    if not p:return code,'invalid',''
    actual=canonical(p)[0]
    return code,actual,' '.join(sorted(canonical(proof(s))[0] for s in split(p)))

def reaction(row):
    rid,raw=row
    rec=json.loads(raw)
    a,b=[frozenset(map(tuple,rec[k])) for k in ('substrate','input')]
    t=rec['contact']
    u,v=at(proof(a),t),at(proof(b),t)
    sig=key((u,v))
    valid=sig==rid and oracle(u|v)!=at(proof(a),t+1)|at(proof(b),t+1)
    kind=rec.get('result',{}).get('kind','candidate')
    if kind!='candidate':valid=valid and verify(rec)
    core=u
    if kind!='candidate' and proof(a)[1]==(0,0) and len(split(proof(a)))>1:
        # Remove a component only when the complete trajectory factorizes.
        for part in split(proof(a)):
            if part==a:continue
            whole=a|b; reduced=(a-part)|b; side=part
            for _ in range(rec['result']['generation']+1):
                if reduced & side or whole!=reduced|side:break
                whole,reduced,side=map(oracle,(whole,reduced,side))
            else:
                a=a-part
                core=at(proof(a),t)
    return rid,kind,int(valid),key((u|v,)),key((core|v,)) if core!=u else key((u|v,)),int(core!=u)

def legacy(root):
    for path in ['LifeScout/data/search.sqlite','LifeChem/data/chem.sqlite','LifeChem/data/atlas/atlas.sqlite']:
        c=sqlite3.connect((Path(root)/path).resolve().as_uri()+'?mode=ro',uri=True,check_same_thread=False)
        if c.execute('pragma integrity_check').fetchall()!=[('ok',)]:raise ValueError(path)
        yield c

def main(root,out,n):
    s,c,a=legacy(root)
    out=Path(out);out.mkdir(exist_ok=False)
    with Pool(n) as pool:
        for name,fn,rows,header in [
            ('scout',objects,s.execute('select code,pattern from objects'),'id,code,parts'),
            ('material',objects,c.execute("select code,rle from material where code!='fusion'"),'id,code,parts'),
            ('reactions',reaction,c.execute('select id,record from reactions'),'id,kind,ok,contact,core,removed'),
            ('candidates',reaction,c.execute('select id,record from candidates'),'id,kind,ok,contact,core,removed')]:
            with (out/(name+'.csv')).open('w') as f:
                w=csv.writer(f);w.writerow(header.split(','))
                for i,r in enumerate(pool.imap(fn,rows,128),1):
                    w.writerow(r)
                    if i%5000==0:print(name,i,flush=True)
            print(name,"done",flush=True)
    print('chains',collections.Counter(verify_chain(json.loads(x)) for x, in c.execute('select record from chains')))
    print('Atlas ID differences',len(set(x for x, in a.execute('select id from reactions'))^set(x for x, in c.execute('select id from reactions'))))
if __name__=='__main__':main(sys.argv[1],sys.argv[2],int(sys.argv[3]) if len(sys.argv)>3 else 1)
