import argparse
import collections
import fcntl
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from life import *

G = frozenset(read_rle("bo$2bo$3o!"))
ROOT = Path(__file__).resolve().parent
BOUND = (2048,512)


def shift(cells,x,y):
    return frozenset((a+x,b+y) for a,b in cells)


def oracle(cells):
    counts=collections.Counter((x+a,y+b) for x,y in cells
                               for a in (-1,0,1) for b in (-1,0,1) if a or b)
    return frozenset(p for p,n in counts.items() if n==3 or n==2 and p in cells)


def advance(cells,n=1):
    return frozenset(get_backend("portable")(cells,n)) if cells else frozenset()


def bounded(cells):
    if len(cells)>BOUND[0]:
        raise ValueError("population limit")
    if cells:
        a,b,c,d=box(cells)
        if max(c-a,d-b)>BOUND[1]:
            raise ValueError("spatial limit")


def cycle(cells,limit=64):
    frames=[]
    if not cells:
        return None
    shape=normalize(cells)
    a,b,_,_=box(cells)
    for _ in range(limit):
        frames.append(cells)
        cells=oracle(cells)
        if not cells or len(cells)>512:
            return None
        if normalize(cells)==shape:
            x,y,_,_=box(cells)
            return frames,(x-a,y-b)
    return None


def at(proof,t):
    frames,(x,y)=proof
    k,r=divmod(t,len(frames))
    return shift(frames[r],k*x,k*y)


GLIDERS={}
for v in variants(G):
    c=frozenset(v)
    p=cycle(c,4)
    GLIDERS[p[1]]=p
SHAPES={normalize(f): (d,i) for d,p in GLIDERS.items() for i,f in enumerate(p[0])}


def port(cells,t):
    d,phase=SHAPES[normalize(cells)]
    p=cycle(cells,4)
    delta=(-phase)%4
    a,b,_,_=box(at(p,delta))
    x,y,_,_=box(cells)
    return dict(direction=d,phase=phase,position=[x,y],generation=t,
                lane=d[1]*a-d[0]*b,clock=4*d[0]*a-t-delta)


def near(a,b):
    return any((x+u,y+v) in b for x,y in a for u in range(-2,3) for v in range(-2,3))


def key(parts):
    options=[]
    for swap,sx,sy in itertools.product((False,True),(1,-1),(1,-1)):
        transformed=[[(sx*(y if swap else x),sy*(x if swap else y)) for x,y in p] for p in parts]
        x,y,_,_=box(set().union(*map(set,transformed)))
        options.append([sorted(shift(p,-x,-y)) for p in transformed])
    return hashlib.sha256(repr(min(options)).encode()).hexdigest()


def arrangements(stock,reach=24):
    proof=cycle(stock)
    if not proof or proof[1]!=(0,0):
        return
    a,b,c,d=box(set().union(*proof[0]))
    cx,cy=(a+c)//2,(b+d)//2
    lead=max(c-a,d-b)//2+8
    for off in sorted(range(-reach,reach+1),key=lambda v:(abs(v),v)):
        for direction,gp in sorted(GLIDERS.items()):
            for phase,gl in enumerate(gp[0]):
                for sp,base in enumerate(proof[0]):
                    dx,dy=direction
                    yield base,shift(gl,cx-dx*lead+off,cy-dy*lead),dict(offset=off,phase=phase,substrate_phase=sp)


def collisions(radius=5):
    for x in range(-radius,radius+1):
        for y in range(-radius,radius+1):
            for d,p in sorted(GLIDERS.items()):
                if d==(1,1):
                    continue
                for phase,gl in enumerate(p[0]):
                    yield shift(G,-8,-8),shift(gl,x-d[0]*8,y-d[1]*8),dict(offset=[x,y],phase=phase)


def arrangement_plan(stock, reach=24):
    """Return (total, item_at) preserving arrangements() order with O(1) resume."""
    proof=cycle(stock)
    if not proof or proof[1]!=(0,0):
        return 0, lambda index: None
    a,b,c,d=box(set().union(*proof[0]))
    cx,cy=(a+c)//2,(b+d)//2
    lead=max(c-a,d-b)//2+8
    offsets=sorted(range(-reach,reach+1),key=lambda v:(abs(v),v))
    directions=sorted(GLIDERS.items())
    period=len(proof[0])
    per_direction=4*period
    per_offset=len(directions)*per_direction
    total=len(offsets)*per_offset

    def item_at(index):
        if index<0 or index>=total:
            return None
        oi,rem=divmod(index,per_offset)
        di,rem=divmod(rem,per_direction)
        phase,sp=divmod(rem,period)
        direction,gp=directions[di]
        dx,dy=direction
        base=proof[0][sp]
        glider=gp[0][phase]
        return (base,shift(glider,cx-dx*lead+offsets[oi],cy-dy*lead),
                dict(offset=offsets[oi],phase=phase,substrate_phase=sp))
    return total,item_at


def collision_plan(radius=5):
    """Return (total, item_at) preserving collisions() order with O(1) resume."""
    directions=[(d,p) for d,p in sorted(GLIDERS.items()) if d!=(1,1)]
    side=2*radius+1
    per_y=len(directions)*4
    per_x=side*per_y
    total=side*per_x

    def item_at(index):
        if index<0 or index>=total:
            return None
        xi,rem=divmod(index,per_x)
        yi,rem=divmod(rem,per_y)
        di,phase=divmod(rem,4)
        x,y=-radius+xi,-radius+yi
        direction,proof=directions[di]
        dx,dy=direction
        glider=proof[0][phase]
        return (shift(G,-8,-8),shift(glider,x-dx*8,y-dy*8),
                dict(offset=[x,y],phase=phase))
    return total,item_at


def observe(cells,base,p,t,inp):
    expected=at(p,t) if p[1]==(0,0) else None
    if expected and expected<=cells:
        extra=cells-expected
        if not extra:
            return dict(kind="absorber",generation=t,output=[],input_port=port(inp,0))
        if normalize(extra) in SHAPES:
            q=cycle(extra,4)
            if separated(([at(p,t+i) for i in range(len(p[0]))],(0,0)),q):
                ip,op=port(inp,0),port(extra,t)
                kind="reflector" if ip["direction"]!=op["direction"] else "converter"
                if ip["direction"]==op["direction"] and ip["lane"]==op["lane"]:
                    kind="delay" if op["clock"]<ip["clock"] else "converter"
                return dict(kind=kind,generation=t,output=sorted(extra),input_port=ip,output_port=op)
    if t%8==0 and cells and len(cells)<=160 and len(list(components(cells)))==1:
        q=cycle(cells,16)
        if q and q[1]==(0,0) and (not expected or normalize(cells)!=normalize(expected)):
            code=canonical(q)
            if code:
                return dict(kind="synthesis",generation=t,product=sorted(cells),apgcode=code[0],period=code[1])
    return None


def verify(record):
    a,b=(frozenset(map(tuple,record[k])) for k in ("substrate","input"))
    if near(a,b):
        return False
    p,q=cycle(a),cycle(b,4)
    result=record["result"]
    cells=a|b
    changed=False
    frames=[cells]
    for t in range(1,result["generation"]+1):
        cells=oracle(cells)
        bounded(cells)
        changed |= cells!=(at(p,t)|at(q,t))
        frames.append(cells)
    if not changed:
        return False
    observation=observe(cells,a,p,result["generation"],b)
    if json.dumps(observation,sort_keys=True)!=json.dumps(result,sort_keys=True):
        return False
    if result["kind"]=="synthesis":
        cp=cycle(cells,result["period"])
        return bool(cp and cp[1]==(0,0) and len(cp[0])==result["period"])
    period=record["spacing"]
    end=result["generation"]
    output=cycle(cells-at(p,end),4) if cells-at(p,end) else None
    incoming=[at(q,-period*i) for i in range(3)]
    initial=a.union(*incoming)
    if len(initial)!=len(a)+15:
        return False
    train=initial
    for t in range(2*period+end+13):
        n=min(t//period,2)
        age=t-n*period
        if age<end:
            expected=frames[age]
            emitted=n
        else:
            expected=at(p,t)
            emitted=n+1
        if output:
            expected=expected.union(*(at(output,t-i*period-end) for i in range(emitted)))
        expected=expected.union(*(at(q,t-i*period) for i in range(n+1,3)))
        if train!=expected:
            return False
        train=oracle(train)
        bounded(train)
    return True


def experiment(a,b,conditions,limit=160):
    p,q=cycle(a),cycle(b,4)
    if not p or not q or near(a,b):
        return None,None
    contact=None
    for t in range(min(128,limit)):
        aa,bb=at(p,t),at(q,t)
        if near(aa,bb) and advance(aa|bb)!=(at(p,t+1)|at(q,t+1)):
            contact=t
            break
    if contact is None:
        return None,None
    signature=key((at(p,contact),at(q,contact)))
    return signature,(a,b,conditions,contact)


def calculate(job,limit):
    a,b,conditions,contact=job
    p,q=cycle(a),cycle(b,4)
    cells=at(p,contact)|at(q,contact)
    for t in range(contact+1,limit+1):
        cells=advance(cells)
        bounded(cells)
        if not cells:
            return None
        result=observe(cells,a,p,t,b)
        if result:
            unit=math.lcm(4,len(p[0]))
            record=dict(version=1,substrate=sorted(a),input=sorted(b),initial=sorted(a|b),
                        initial_rle=rle(a|b),conditions=conditions,contact=contact,result=result,
                        spacing=math.ceil((t+20)/unit)*unit,
                        cost=2 if p[1]!=(0,0) and result["kind"]=="synthesis" else None,
                        comparison="local discovery; external cost unknown",
                        verification="independent sparse oracle; exact terminal cycle; finite 3-pulse test")
            if verify(record):
                return record
    return dict(candidate=True,substrate=sorted(a),input=sorted(b),conditions=conditions,contact=contact)


