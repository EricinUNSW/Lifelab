"""Replay every reciprocal substrate pair with two incident gliders."""
from chain import *
import csv
def repeat(base,first,second,duration):
    # Three two-glider packets, all six gliders present from generation zero.
    period=math.lcm(len(cycle(base)[0]),4)
    span=math.ceil((duration+24)/period)*period
    shots=[cycle(first),cycle(second)]
    if not all(p and p[1]!=(0,0) for p in shots):return 0
    world=base
    for k in range(3):
        for p in shots:
            g=at(p,-k*span)
            if g&world:return 0
            world=world|g
    for i in range(1,3*span+1):
        world=oracle(world)
        if i%span==0:
            expect=base
            for k in range(i//span,3):
                for p in shots:expect=expect|at(p,i-k*span)
            if world!=expect:return 0
    return span

def study(db,out):
    c=sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro',uri=True)
    refs=collections.defaultdict(list)
    for rid,src,dst in c.execute("select id,json_extract(record,'$.substrate_id'),json_extract(record,'$.result.apgcode') from reactions where json_extract(record,'$.result.kind')='synthesis'"):
        if src!=dst:refs[src,dst].append(rid)
    def fetch(rid):
        return json.loads(c.execute('select record from reactions where id=?',(rid,)).fetchone()[0])
    with open(out,'x') as f:
        w=csv.writer(f);w.writerow(['src','dst','first','second','duration','exact_phase_return','translation_only','three_round_spacing'])
        for (x,y),ids in refs.items():
            for a,b in itertools.product(ids,refs.get((y,x),[])):
                hit=combine(fetch(a),fetch(b))
                exact=translated=False;spacing=0
                if hit:
                    # Reconstruct placement from second-stage target and first product.
                    r=hit['first'];t=r['result']['generation']+hit['wait']
                    prod=at(cycle(frozenset(map(tuple,r['result']['product']))),hit['wait'])
                    target=frozenset(map(tuple,hit['second']['substrate']))
                    start=frozenset(map(tuple,r['initial']))
                    base=frozenset(map(tuple,r['substrate']))
                    final=frozenset(map(tuple,hit['final']))
                    incoming=at(cycle(frozenset(map(tuple,hit['second']['input']))),-t)
                    for swap,sx,sy in itertools.product((False,True),(1,-1),(1,-1)):
                        def trans(q):return frozenset((sx*(j if swap else i),sy*(i if swap else j)) for i,j in q)
                        l,m,*_=box(trans(prod));u,v,*_=box(target)
                        def place(q):return shift(trans(q),u-l,v-m)
                        if place(prod)!=target or place(start)|incoming!=frozenset(map(tuple,hit['initial'])):continue
                        expected=at(cycle(place(base)),hit['duration'])
                        if expected==final:spacing=repeat(place(base),place(start)-place(base),incoming,hit["duration"])
                        exact |= expected==final
                        translated |= normalize(expected)==normalize(final)
                w.writerow([x,y,a,b,hit['duration'] if hit else 0,int(exact),int(translated and not exact),spacing])
if __name__=='__main__':study(*sys.argv[1:])
