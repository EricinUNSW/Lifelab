#!/usr/bin/env python3
"""One CLI, one writer, independent read-only local viewer."""
from engine import *
import webbrowser
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs
from contextlib import closing
from socket import socket
PORT=8796
URL=f'http://127.0.0.1:{PORT}/'
def readonly():
    return sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True,timeout=5)

def pid(role):
    try:
        n=int((DATA/(role+'.pid')).read_text())
        cmd=Path('/proc',str(n),'cmdline').read_bytes().split(b'\0')
        if cmd[1:3]==[os.fsencode(Path(__file__).resolve()),role.encode()]:return n
    except (OSError,ValueError):pass

def status(c):
    row=c.execute('select next from run').fetchone()
    out=dict(worker=pid('run'),viewer=pid('serve'),soups=row[0])
    for name in ['objects','reactions','chains','seen']:
        out[name]=c.execute('select count(*) from '+name).fetchone()[0]
    for name,query in [('verified','edges where ok=1'),('waiting','edges where ok is null'),('invalid','edges where ok=0'),('pending',"candidate_state where status='pending'"),('units',"parts where instr(components,' ')=0")]:
        out[name]=c.execute('select count(*) from '+query).fetchone()[0]
    out['stats']=dict(c.execute('select k,v from stats'))
    return out

def page(c,q):
    group=q.get('group','reactions')
    pattern='%'+q.get('q','')[:120]+'%'
    offset=max(0,int(q.get('offset','0')))
    if group in ['objects','units']:
        where="and instr(components,' ')=0" if group=='units' else ''
        return [dict(id=code,title=code,detail=parts,initial=sorted(read_rle(raw)),steps=max(period*4,12))
                for code,parts,raw,period in c.execute(f"select code,components,pattern,period from objects o join parts using(code) where code like ? {where} order by o.rowid desc limit 16 offset ?",(pattern,offset))]
    if group=='chains':
        rows=c.execute("select id,record,'chain' from chains where id like ? order by rowid desc limit 16 offset ?",(pattern,offset))
    elif group=='candidates':
        rows=c.execute("select id,record,status from candidates c join candidate_state using(id) where id like ? order by c.rowid desc limit 16 offset ?",(pattern,offset))
    else:
        clause={"absorbers":"and kind='absorber'","loops":"and src=dst and kind='synthesis'","reactions":""}[group]
        rows=c.execute(f"""select id,record,case ok when 1 then 'verified' when 0 then 'failed' else 'legacy' end
           from edges e join reactions using(id) where (src like ? or dst like ? or id like ?) {clause}
           order by e.rowid desc limit 16 offset ?""",(pattern,pattern,pattern,offset))
    items=[]
    for rid,raw,state in rows:
        r=json.loads(raw);result=r.get('result',{})
        start=r.get('initial') or r['substrate']+r['input']
        src=r.get('substrate_id',r.get('start','fusion'))
        dst=result.get('apgcode',r.get('end',result.get('kind',state)))
        items.append(dict(id=rid,title=src+' → '+dst,detail=state+' · '+rid[:12],initial=start,
                          steps=r.get('duration',result.get('generation',160))))
    return items

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get('Host') not in (f'127.0.0.1:{PORT}',f'localhost:{PORT}'):return self.send_error(403)
        u=urlsplit(self.path)
        if u.path=='/':
            body=(ROOT/'index.html').read_bytes();mime='text/html'
        elif u.path in ('/status','/items'):
            try:
                with closing(readonly()) as c:
                    c.execute('begin')
                    obj=status(c) if u.path=='/status' else page(c,dict((k,v[0]) for k,v in parse_qs(u.query).items()))
                body=json.dumps(obj).encode();mime='application/json'
            except (KeyError,ValueError,OverflowError):return self.send_error(400)
        else:return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers();self.wfile.write(body)
    def log_message(self,*args):pass

def launch(role,a):
    if pid(role):return
    with (DATA/(role+'.log')).open('ab') as f:
        p=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),role,'--cpu',str(a.cpu),'--max-mib',str(a.max_mib)],stdout=f,stderr=f,stdin=subprocess.DEVNULL,start_new_session=True)
    for _ in range(100):
        if p.poll()!=None:break
        if pid(role)==p.pid:return
        time.sleep(.05)
    raise SystemExit('启动失败，查看 data/'+role+'.log')

def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('cmd',choices=['start','run','stop','status','open','serve','close','import','verify','network'])
    parser.add_argument('source',nargs='?')
    parser.add_argument('--cpu',type=int,default=35)
    parser.add_argument('--max-mib',type=int,default=4096)
    parser.add_argument('--limit',type=int,default=0)
    a=parser.parse_args();cmd=a.cmd
    DATA.mkdir(exist_ok=True)
    if cmd in ('stop','close'):
        role='run' if cmd=='stop' else 'serve'
        n=pid(role)
        if n:
            os.kill(n,signal.SIGTERM)
            for _ in range(300):
                if pid(role)!=n:break
                time.sleep(.1)
            else:raise SystemExit('仍在收尾，请稍后检查 status')
        print('已停止',role);return
    if cmd=='network':
        from network import network
        with closing(readonly()) as c: print(json.dumps(network(c),indent=2))
        return
    if cmd=='status':
        if not DB.exists():print('尚未初始化');return
        with closing(readonly()) as c:print(json.dumps(status(c),indent=2))
        return
    if not DB.exists() and cmd in ('open','serve'):open_db().close()
    if cmd in ('start','open'):
        launch('run' if cmd=='start' else 'serve',a)
        if cmd=='open':print(URL);webbrowser.open(URL)
        else:print('Worker PID',pid('run'))
        return
    role='serve' if cmd=='serve' else 'run'
    lock=(DATA/(role+'.lock')).open('a')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise SystemExit('进程已在运行')
    if cmd=='serve':server=ThreadingHTTPServer(('127.0.0.1',PORT),Handler)
    with closing(open_db()) as c:
        if cmd=='import':
            if not a.source:parser.error('import 需要 ComputationalLab 路径')
            migrate(c,a.source);return
        if cmd=='verify':
            while True:
                with c:
                    if not index_one(c):break
            print(status(c));return
        path=DATA/(role+'.pid')
        path.write_text(str(os.getpid()))
        try:
            if cmd=='serve':server.serve_forever()
            else:run(c,a.cpu,a.limit,a.max_mib)
        finally:path.unlink(missing_ok=True)
if __name__=='__main__':main()
