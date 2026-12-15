"""The worker is the sole writer. Inputs are offline, read-only legacy snapshots."""
from audit import legacy, objects as classify, reaction, split, proof
from collision import *
import secrets
DATA=ROOT/'data'
DB=DATA/'lab.sqlite'
SCHEMA="""
CREATE TABLE IF NOT EXISTS run(id INTEGER PRIMARY KEY,seed TEXT,next INTEGER,seconds REAL);
CREATE TABLE IF NOT EXISTS objects(code TEXT PRIMARY KEY,period INTEGER,hits INTEGER,pattern TEXT,metadata TEXT);
CREATE TABLE IF NOT EXISTS parts(code TEXT PRIMARY KEY, components TEXT);
CREATE TABLE IF NOT EXISTS material(code TEXT PRIMARY KEY,rle TEXT,origin TEXT,cursor INTEGER DEFAULT 0,done INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS queue ON material(done,cursor,code);
CREATE TABLE IF NOT EXISTS seen(id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS reactions(id TEXT PRIMARY KEY,record TEXT);
CREATE TABLE IF NOT EXISTS chains(id TEXT PRIMARY KEY,record TEXT);
CREATE TABLE IF NOT EXISTS candidates(id TEXT PRIMARY KEY,record TEXT);
CREATE TABLE IF NOT EXISTS candidate_state(id TEXT PRIMARY KEY,status TEXT,attempts INTEGER,updated INTEGER,last_error TEXT);
CREATE INDEX IF NOT EXISTS pending ON candidate_state(status,attempts,updated);
CREATE TABLE IF NOT EXISTS soup_candidates(id INTEGER PRIMARY KEY,pattern TEXT,metadata TEXT);
CREATE TABLE IF NOT EXISTS stats(k TEXT PRIMARY KEY,v INTEGER);
CREATE TABLE IF NOT EXISTS edges(id TEXT PRIMARY KEY,src TEXT,dst TEXT,kind TEXT,gen INTEGER,core TEXT,ok INTEGER);
CREATE INDEX IF NOT EXISTS edges_src ON edges(src,ok);
CREATE INDEX IF NOT EXISTS edges_dst ON edges(dst,ok);
CREATE INDEX IF NOT EXISTS edges_ok ON edges(ok);
CREATE INDEX IF NOT EXISTS edges_core ON edges(core);
CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY,product TEXT,depth INTEGER,cursor INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS todo ON plans(cursor);
CREATE INDEX IF NOT EXISTS plan_dest ON plans(product,cursor);
CREATE TABLE IF NOT EXISTS pairs(id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS history(ts INTEGER PRIMARY KEY,soups INTEGER,reactions INTEGER,objects INTEGER);
CREATE VIEW IF NOT EXISTS relations AS SELECT src substrate_id,dst product_id,kind,count(*) count,
 min(gen) min_generation,max(gen) max_generation FROM edges WHERE ok=1 GROUP BY src,dst,kind;
"""
def open_db():
    DATA.mkdir(exist_ok=True)
    c=sqlite3.connect(DB,timeout=20)
    c.execute('pragma journal_mode=wal')
    c.executescript(SCHEMA)
    with c:
        c.execute('insert or ignore into run values(1,?,0,0)',(secrets.token_hex(16),))
        c.execute("insert or ignore into material values('fusion','','enumeration',0,0)")
    return c

def add(c,k,v=1):
    c.execute('insert into stats values(?,?) on conflict(k) do update set v=v+excluded.v',(k,v))

def obj(c,code,pattern,meta,hits=0):
    if c.execute('select 1 from parts where code=?',(code,)).fetchone():
        if hits:c.execute('update objects set hits=hits+? where code=?',(hits,code))
        return
    p=proof(frozenset(read_rle(pattern)))
    if not p or canonical(p)[0]!=code:raise ValueError('invalid object '+code)
    pieces=split(p)
    info=[canonical(proof(x)) for x in pieces]
    c.execute('insert into objects values(?,?,?,?,?)',(code,len(p[0]),hits,pattern,meta))
    c.execute('insert into parts values(?,?)',(code,' '.join(sorted(x[0] for x in info))))
    if p[1]==(0,0):
        c.execute("insert or ignore into material(code,rle,origin) values(?,?,'LifeLab')",(code,pattern))
    if len(info)>1:
        for child,_,raw in info:obj(c,child,raw,json.dumps(dict(component_of=code)))

def edge(c,rid,rec,ok=None,core=None):
    result=rec['result']
    src=rec['substrate_id']
    dst=result.get('apgcode',src)
    c.execute('insert or replace into edges values(?,?,?,?,?,?,?)',(rid,src,dst,result['kind'],result['generation'],core,ok))
    if ok and result['kind']=='synthesis':
        c.execute("update plans set cursor=0 where product=? and cursor=-1",(src,))
        obj(c,dst,rle(set(map(tuple,result['product']))),json.dumps(dict(reaction=rid)))
        c.execute('insert or ignore into plans(id,product,depth) values(?,?,1)',(rid,dst))

def index_one(c):
    row=c.execute('select id,record from edges join reactions using(id) where ok is null limit 1').fetchone()
    if not row:return False
    rid,_,ok,_,core,_=reaction(row)
    edge(c,rid,json.loads(row[1]),ok,core)
    return True

def migrate(c,root):
    if c.execute("select next from run").fetchone()[0] or any(c.execute('select 1 from '+t+' limit 1').fetchone() for t in ['stats','objects','reactions']):
        raise ValueError('请在空数据库中导入，已有成果不会被覆盖')
    s,b,a=legacy(root)
    with c:
        c.execute('delete from run')
        c.execute('insert into run values(?,?,?,?)',s.execute('select id,seed,next,seconds from run').fetchone())
        c.executemany('insert into soup_candidates values(?,?,?)',s.execute('select id,pattern,metadata from candidates'))
        for table,cols in [('material','code,rle,origin,cursor,done'),('reactions','id,record'),('seen','id'),('candidates','id,record'),('candidate_state','id,status,attempts,updated,last_error'),('stats','k,v'),('chains','id,record')]:
            print('Import',table,flush=True)
            c.executemany('insert or replace into '+table+' values('+','.join('?' for _ in cols.split(','))+')',b.execute('select '+cols+' from '+table))
        for code,hits,pattern,metadata in s.execute('select code,hits,pattern,metadata from objects'):
            obj(c,code,pattern,metadata,hits)
            c.execute('update objects set metadata=? where code=?',(metadata,code))
        for code,raw in b.execute("select code,rle from material where code!='fusion'"):
            obj(c,code,raw,'{"source":"LifeChem"}')
        for rid,raw in c.execute('select id,record from reactions'):edge(c,rid,json.loads(raw))
        c.executemany('insert into history values(?,NULL,?,NULL)',a.execute('select ts,reactions from history'))
        add(c,'imported',1)
    print('导入完成，旧反应等待后台复验')
