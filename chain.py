"""Closed-world chain construction, including arbitrary synthesis substrates."""
from collision import *


def combine(first,second):
    result=first["result"]
    if result["kind"]!="synthesis":
        return None
    target=frozenset(map(tuple,second["substrate"]))
    product=frozenset(map(tuple,result["product"]))
    product_proof=cycle(product)
    q=cycle(frozenset(map(tuple,second["input"])),4)
    if not product_proof or not q:
        return None
    for wait in dict.fromkeys([0,4,8,16,32,*range(len(product_proof[0]))]):
        t=result["generation"]+wait
        phase=at(product_proof,wait)
        for swap,sx,sy in itertools.product((False,True),(1,-1),(1,-1)):
            def transform(c):
                return frozenset((sx*(y if swap else x),sy*(x if swap else y)) for x,y in c)
            formed=transform(phase)
            if normalize(formed)!=normalize(target):
                continue
            a,b,_,_=box(formed)
            x,y,_,_=box(target)
            def place(c):
                return shift(transform(c),x-a,y-b)
            old=place(first["initial"])
            new=at(q,-t)
            if near(old,new):
                continue
            initial=old|new
            world=initial
            solo=old
            for g in range(1,t+1):
                solo=oracle(solo)
                world=oracle(world)
                bounded(world)
                if world!=solo|at(q,g-t):
                    break
            else:
                expected=frozenset(map(tuple,second["initial"]))
                if world!=expected:
                    continue
                for _ in range(second["result"]["generation"]):
                    world=oracle(world)
                    bounded(world)
                if "product" in second["result"] and world!=frozenset(map(tuple,second["result"]["product"])):continue
                return dict(version=1,kind="two_stage",initial=sorted(initial),initial_rle=rle(initial),
                            first=first,second=second,wait=wait,
                            duration=t+second["result"]["generation"],final=sorted(world),
                            cost=(first["cost"]+1 if first["cost"] else None) if second["result"]["kind"]=="synthesis" else None,
                            verification="independent closed-world replay; single composed experiment")
    return None


def verify_chain(rec):
    if not verify(rec["first"]) or not verify(rec["second"]):
        return False
    rebuilt=combine(rec["first"],rec["second"])
    return rebuilt is not None and json.dumps(rebuilt,sort_keys=True)==json.dumps(rec,sort_keys=True)


