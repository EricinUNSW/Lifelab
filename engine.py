"""Deterministic transaction boundaries shared by foreground and daemon modes."""
import shutil
from store import *
from chain import combine
from functools import lru_cache
CFG={'backend':'portable','max_span':384,'max_cells':8000,'max_period':32,'checkpoints':[64,128,256,512,1024]}
ARM=(16,'none',128)

def scout(c):
    seed,i=c.execute('select seed,next from run').fetchone()
    start=time.monotonic()
    t,found,raw,status=search(seed,i,ARM,CFG)
    meta=json.dumps(dict(seed=seed,index=i,arm=ARM,generation=t,outcome=status,config=CFG))
    for code,_,pattern in found:obj(c,code,pattern,meta,1)
    if raw and c.execute('select count(*) from soup_candidates').fetchone()[0]<500:
        c.execute('insert into soup_candidates(pattern,metadata) values(?,?)',(raw,meta))
    c.execute('update run set next=next+1,seconds=seconds+?',(time.monotonic()-start,))
    add(c,'soup_'+status)
    return True

@lru_cache(128)
def plan(code,raw):
    return collision_plan(5) if code=='fusion' else arrangement_plan(frozenset(read_rle(raw)),24)

def record(c,rid,result,origin,code):
    result.update(source=origin,substrate_id=code)
    raw=json.dumps(result)
    c.execute('insert or ignore into reactions values(?,?)',(rid,raw))
    edge(c,rid,result,1,reaction((rid,raw))[4])

def collide(c):
    row=c.execute('select code,rle,origin,cursor from material where done=0 order by cursor,code limit 1').fetchone()
    if not row:return False
    code,raw,origin,i=row
    total,get=plan(code,raw)
    c.execute('update material set cursor=?,done=? where code=?',(min(i+1,total),i+1>=total,code))
    if i>=total:return True
    add(c,'enumerated')
    rid,job=experiment(*get(i))
    if not rid:return True
    if not c.execute('insert or ignore into seen values(?)',(rid,)).rowcount:
        add(c,'duplicates')
        return True
    add(c,'effective')
    try:res=calculate(job,160)
    except ValueError:
        u,v,cond,t=job
        res=dict(candidate=True,substrate=sorted(u),input=sorted(v),contact=t,conditions=cond)
    if not res:return True
    if res.get('candidate'):
        res.update(substrate_id=code,source=origin)
        c.execute('insert into candidates values(?,?)',(rid,json.dumps(res)))
        c.execute("insert into candidate_state values(?,'pending',0,?,NULL)",(rid,int(time.time())))
    else:record(c,rid,res,origin,code)
    return True

def refine(c):
    row=c.execute("select id,attempts from candidate_state where status='pending' order by attempts,updated limit 1").fetchone()
    if not row:return False
    rid,k=row
    r=json.loads(c.execute('select record from candidates where id=?',(rid,)).fetchone()[0])
    u,v=[frozenset(map(tuple,r[key])) for key in ('substrate','input')]
    limits=(320,640,1024,4096)
    err=None
    try:
        res=calculate((u,v,r['conditions'],r['contact']),limits[min(k,len(limits)-1)])
    except ValueError as exc:
        status='resource_limited';err=str(exc)
    else:
        if not res:status='rejected_extinct'
        elif res.get('candidate'):status='pending' if k+1<len(limits) else 'inconclusive'
        else:
            record(c,rid,res,r.get('source'),r['substrate_id'])
            status='promoted'
    c.execute('update candidate_state set status=?,attempts=attempts+1,updated=?,last_error=? where id=?',(status,int(time.time()),err,rid))
    return True

def compose(c):
    row=c.execute("""select id,product,depth,cursor from plans where cursor>=0 order by cursor,rowid limit 1""").fetchone()
    if not row:return False
    fid,product,depth,cur=row
    second=c.execute("""select rowid,id from edges where src=? and ok=1 and kind='synthesis' and rowid>? order by rowid limit 1""",(product,cur)).fetchone()
    c.execute('update plans set cursor=? where id=?',(second[0] if second else -1,fid))
    if not second:return True
    sid=second[1]
    pid=hashlib.sha256((fid+':'+sid).encode()).hexdigest()
    if not c.execute('insert or ignore into pairs values(?)',(pid,)).rowcount:return True
    def read(table,ident):
        return json.loads(c.execute('select record from '+table+' where id=?',(ident,)).fetchone()[0])
    first=read('reactions' if depth==1 else 'chains',fid)
    nxt=read('reactions',sid)
    if depth>1:
        first=dict(initial=first['initial'],cost=first['cost'],substrate_id=first['start'],
                   result=dict(kind='synthesis',generation=first['duration'],product=first['final']))
    try:out=combine(first,nxt)
    except ValueError:
        add(c,'chain_limit');return True
    if out:
        dest=nxt['result']['apgcode']
        out.update(start=first['substrate_id'],end=dest,depth=depth+1,parent=fid,last=sid,
                   returns_code=dest==first['substrate_id'])
        if depth>1:out['kind']='multi_stage'
        c.execute('insert into chains values(?,?)',(pid,json.dumps(out)))
        if depth<3:c.execute('insert into plans values(?,?,?,0)',(pid,dest,depth+1))
    return True

TASKS=(scout,collide,index_one,refine,compose)
def run(c,cpu,limit,max_mib):
    if not 1<=cpu<=100 or limit<0 or max_mib<1:raise ValueError('bad resource settings')
    stopped=False
    def stop(*_):
        nonlocal stopped
        stopped=True
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    os.nice(10)
    used={f:0 for f in TASKS}
    last=0
    i=0
    while not stopped and (not limit or i<limit):
        if shutil.disk_usage(DATA).free<512*1024**2 or sum(x.stat().st_size for x in DATA.glob('lab.sqlite*'))>=max_mib*1024**2:
            print('已停止，磁盘或数据库容量限制',flush=True);break
        start=time.monotonic();tick=time.process_time()
        with c:
            task=min(TASKS,key=used.get)
            if not task(c):scout(c)
            add(c,'jobs')
            if start-last>=60:
                c.execute('insert or replace into history select ?,next,(select count(*) from reactions),(select count(*) from objects) from run',(int(time.time()),))
                last=start
        elapsed=time.process_time()-tick
        used[task]+=max(.001,elapsed)
        i+=1
        end=start+elapsed*100/cpu
        while not stopped and time.monotonic()<end:time.sleep(min(.2,max(0,end-time.monotonic())))
