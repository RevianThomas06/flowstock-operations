"""FlowStock: transactional inventory and order operations demo."""
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import argparse, json, sqlite3

ROOT=Path(__file__).resolve().parent
DB=ROOT/'flowstock.db'
SCHEMA="""
CREATE TABLE IF NOT EXISTS product(sku TEXT PRIMARY KEY,name TEXT NOT NULL,minimum INTEGER NOT NULL CHECK(minimum>=0));
CREATE TABLE IF NOT EXISTS stock(sku TEXT REFERENCES product, site TEXT, on_hand INTEGER NOT NULL CHECK(on_hand>=0),
 reserved INTEGER NOT NULL DEFAULT 0 CHECK(reserved>=0 AND reserved<=on_hand),PRIMARY KEY(sku,site));
CREATE TABLE IF NOT EXISTS work(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, status TEXT NOT NULL, party TEXT NOT NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS line(work_id INTEGER REFERENCES work, sku TEXT REFERENCES product, site TEXT, qty INTEGER NOT NULL CHECK(qty>0),
 done INTEGER NOT NULL DEFAULT 0 CHECK(done>=0 AND done<=qty),PRIMARY KEY(work_id,sku,site),
 FOREIGN KEY(sku,site) REFERENCES stock(sku,site));
CREATE TABLE IF NOT EXISTS ledger(id INTEGER PRIMARY KEY, work_id INTEGER REFERENCES work, event TEXT NOT NULL,
 sku TEXT NOT NULL,site TEXT NOT NULL, on_hand_delta INTEGER NOT NULL, reserved_delta INTEGER NOT NULL,
 at TEXT NOT NULL, FOREIGN KEY(sku,site) REFERENCES stock(sku,site));
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, work_id INTEGER REFERENCES work, action TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS request(token TEXT PRIMARY KEY, signature TEXT NOT NULL, result TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS by_work_status ON work(kind,status);
CREATE INDEX IF NOT EXISTS by_event_work ON ledger(work_id);
"""
class BusinessError(Exception): pass
def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def demand(v,msg):
    if not v: raise BusinessError(msg)
def qty(v):
    demand(type(v) is int and 0<v<=100000,'Quantity must be an integer between 1 and 100,000.')
    return v
def label(v):
    demand(isinstance(v,str) and 0<len(v.strip())<=100,'Enter a name of 1 to 100 characters.')
    return v.strip()
def identifier(v):
    demand(type(v) is int and v>0,'Invalid work item ID.')
    return v
@contextmanager
def connect(path):
    db=sqlite3.connect(path,timeout=8)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    try:
        with db: yield db
    finally: db.close()
def rows(db, sql, args=()): return [dict(r) for r in db.execute(sql,args)]
def audit(db,w,event):
    db.execute('INSERT INTO audit(work_id,action,at) VALUES (?,?,?)',(w,event,now()))
def move(db,w,event,sku,site,h=0,r=0):
    s=db.execute('SELECT * FROM stock WHERE sku=? AND site=?',(sku,site)).fetchone()
    demand(s is not None,'Unknown item or warehouse.')
    new_h,new_r=s['on_hand']+h,s['reserved']+r
    demand(0<=new_r<=new_h,'Insufficient available stock for '+sku+' at '+site+'.')
    db.execute('UPDATE stock SET on_hand=?,reserved=? WHERE sku=? AND site=?',(new_h,new_r,sku,site))
    db.execute('INSERT INTO ledger(work_id,event,sku,site,on_hand_delta,reserved_delta,at) VALUES (?,?,?,?,?,?,?)',(w,event,sku,site,h,r,now()))
def find(db,w,kind,states):
    record=db.execute('SELECT * FROM work WHERE id=?',(w,)).fetchone()
    demand(record and record['kind']==kind and record['status'] in states,'That action is not available in the current status.')
    return record
def status(db,w,s):
    db.execute('UPDATE work SET status=?,updated_at=? WHERE id=?',(s,now(),w))
    audit(db,w,s)
def normalize_lines(db,items):
    demand(isinstance(items,list) and 0<len(items)<=20,'Add between 1 and 20 line items.')
    result={}
    for item in items:
        demand(isinstance(item,dict),'Invalid line item.')
        s,p=label(item.get('sku')),label(item.get('site'))
        key=(s,p); result[key]=qty(result.get(key,0)+qty(item.get('qty')))
        demand(db.execute('SELECT 1 FROM stock WHERE sku=? AND site=?',key).fetchone(),'Unknown item or warehouse.')
    return result
def create(db,kind,party,items):
    lines=normalize_lines(db,items)
    w=db.execute('INSERT INTO work(kind,status,party,created_at,updated_at) VALUES (?,?,?,?,?)',
        (kind,'open',label(party),now(),now())).lastrowid
    for (sku,site),amount in lines.items():
        db.execute('INSERT INTO line(work_id,sku,site,qty) VALUES (?,?,?,?)',(w,sku,site,amount))
        if kind=='order': move(db,w,'reserve',sku,site,r=amount)
    audit(db,w,'opened')
    return w
def getlines(db,w): return rows(db,'SELECT sku,site,qty,done FROM line WHERE work_id=? ORDER BY sku,site',(w,))
def receive(db,w,items):
    find(db,w,'purchase',('open','partial'))
    existing={(l['sku'],l['site']):l for l in getlines(db,w)}
    for (sku,site),n in normalize_lines(db,items).items():
        l=existing.get((sku,site))
        demand(l and n<=l['qty']-l['done'],'Receipt exceeds the outstanding ordered quantity.')
        move(db,w,'receive',sku,site,h=n)
        db.execute('UPDATE line SET done=done+? WHERE work_id=? AND sku=? AND site=?',(n,w,sku,site))
    status(db,w,'received' if all(l['done']==l['qty'] for l in getlines(db,w)) else 'partial')
def ship(db,w):
    find(db,w,'order',('open',))
    for l in getlines(db,w): move(db,w,'ship',l['sku'],l['site'],h=-l['qty'],r=-l['qty'])
    db.execute('UPDATE line SET done=qty WHERE work_id=?',(w,))
    status(db,w,'shipped')
def cancel(db,w):
    find(db,w,'order',('open',))
    for l in getlines(db,w): move(db,w,'release',l['sku'],l['site'],r=-l['qty'])
    status(db,w,'cancelled')
def returns(db,w,items,restock):
    find(db,w,'order',('shipped','part_return','returned'))
    demand(type(restock) is bool,'Select a return disposition.')
    existing={(l['sku'],l['site']):l for l in getlines(db,w)}
    for (sku,site),n in normalize_lines(db,items).items():
        l=existing.get((sku,site))
        demand(l and n<=l['done'],'Return exceeds the shipped quantity remaining.')
        move(db,w,'return_restock' if restock else 'return_damaged',sku,site,h=n if restock else 0)
        db.execute('UPDATE line SET done=done-? WHERE work_id=? AND sku=? AND site=?',(n,w,sku,site))
    status(db,w,'returned' if all(l['done']==0 for l in getlines(db,w)) else 'part_return')
def transfer(db,sku,source,dest,n):
    demand(source!=dest,'Choose different source and destination warehouses.')
    w=create(db,'transfer',source+' → '+dest,[dict(sku=sku,site=source,qty=n)])
    move(db,w,'transfer_out',sku,source,h=-n)
    move(db,w,'transfer_in',sku,dest,h=n)
    db.execute('UPDATE line SET done=qty WHERE work_id=?',(w,))
    status(db,w,'transferred')
    return w
def dispatch(path,b):
    demand(isinstance(b,dict),'Expected an action object.')
    token=b.get('token')
    demand(isinstance(token,str) and 8<=len(token)<=100,'Missing request ID.')
    signature=json.dumps({k:v for k,v in b.items() if k!='token'},sort_keys=True)
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        old=db.execute('SELECT * FROM request WHERE token=?',(token,)).fetchone()
        if old:
            demand(old['signature']==signature,'That request ID was already used for a different action.')
            return json.loads(old['result'])
        a=b.get('action')
        if a in ('purchase','order'): w=create(db,a,b.get('party'),b.get('lines'))
        elif a=='transfer': w=transfer(db,label(b.get('sku')),label(b.get('source')),label(b.get('dest')),qty(b.get('qty')))
        elif a in ('receive','ship','cancel','return'):
            w=identifier(b.get('id'))
            if a=='receive': receive(db,w,b.get('lines'))
            if a=='ship': ship(db,w)
            if a=='cancel': cancel(db,w)
            if a=='return': returns(db,w,b.get('lines'),b.get('restock'))
        else: raise BusinessError('Unknown action.')
        out=dict(id=w,status=db.execute('SELECT status FROM work WHERE id=?',(w,)).fetchone()[0])
        db.execute('INSERT INTO request VALUES (?,?,?)',(token,signature,json.dumps(out)))
        return out
def snapshot(path):
    with connect(path) as db:
        db.execute('BEGIN')
        stock=rows(db,'SELECT s.*,p.name,p.minimum,on_hand-reserved AS available FROM stock s JOIN product p USING(sku) ORDER BY site,sku')
        inbound={(r["site"],r["sku"]): r["units"] for r in rows(db, """
            SELECT site, sku, SUM(qty - done) AS units FROM line
            JOIN work ON work.id=line.work_id
            WHERE kind='purchase' AND status IN ('open','partial')
            GROUP BY site, sku""")}
        for row in stock:
            # Open orders are a projection only. Never promise these units at checkout.
            row['incoming']=inbound.get((row['site'],row['sku']),0)
            row['projected']=row['available']+row['incoming']
            row['gap']=max(0,row['minimum']-row['projected'])
        by_status=rows(db,'SELECT kind,status,COUNT(*) count FROM work GROUP BY kind,status ORDER BY kind,status')
        work=rows(db,'SELECT * FROM work ORDER BY id DESC LIMIT 100')
        for w in work: w['lines']=getlines(db,w['id'])
        ledger=rows(db,'SELECT * FROM ledger ORDER BY id DESC LIMIT 80')
        audit_log=rows(db,'SELECT * FROM audit ORDER BY id DESC LIMIT 80')
        recon=rows(db,"""SELECT sku,site,on_hand,reserved,COALESCE(SUM(on_hand_delta),0) ledger_hand,
          COALESCE(SUM(reserved_delta),0) ledger_reserved FROM stock LEFT JOIN ledger USING(sku,site)
          GROUP BY sku,site HAVING on_hand<>ledger_hand OR reserved<>ledger_reserved""")
        return dict(stock=stock,work=work,ledger=ledger,audit=audit_log,by_status=by_status,
            reconciliation=recon,kpis=dict(in_stock=sum(r['on_hand'] for r in stock),reserved=sum(r['reserved'] for r in stock),
            low=sum(r['available']<=r['minimum'] for r in stock),
            inbound=db.execute("""SELECT COALESCE(SUM(qty-done),0) FROM line JOIN work ON work.id=line.work_id
                WHERE kind='purchase' AND status IN ('open','partial')""").fetchone()[0]))
def setup(path):
    with connect(path) as db:
        db.executescript(SCHEMA)
        if db.execute('SELECT 1 FROM product LIMIT 1').fetchone(): return
        items=[('CAB-01','USB-C Cable',8),('HUB-06','6-Port Hub',5),('STAND-02','Laptop Stand',7),('CASE-14','Laptop Sleeve',10)]
        db.executemany('INSERT INTO product VALUES (?,?,?)',items)
        for i,(sku,_,_) in enumerate(items):
            for site,n in [('North',16+3*i),('South',4+4*i),('West',11+2*i)]:
                db.execute('INSERT INTO stock VALUES (?,?,0,0)',(sku,site)); move(db,None,'opening',sku,site,h=n)
        p=create(db,'purchase','Demo supplier',[dict(sku='CAB-01',site='South',qty=24),dict(sku='HUB-06',site='North',qty=8)])
        receive(db,p,[dict(sku='CAB-01',site='South',qty=8)])
        create(db,'order','Demo customer',[dict(sku='CASE-14',site='North',qty=6),dict(sku='STAND-02',site='West',qty=3)])
        o=create(db,'order','Sample retail order',[dict(sku='HUB-06',site='South',qty=2)])
        ship(db,o); returns(db,o,[dict(sku='HUB-06',site='South',qty=1)],False)
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*a,**kw): super().__init__(*a,directory=str(ROOT/'web'),**kw)
    def respond(self,code,data):
        raw=json.dumps(data).encode()
        self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        if urlsplit(self.path).path=='/api/snapshot': return self.respond(200,snapshot(DB))
        return super().do_GET()
    def do_POST(self):
        if urlsplit(self.path).path!='/api/action': return self.respond(404,{'error':'Unknown route.'})
        try:
            if self.headers.get_content_type()!='application/json': raise BusinessError('Content type must be application/json.')
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=65536: raise BusinessError('Invalid request size.')
            self.respond(200,dispatch(DB,json.loads(self.rfile.read(n))))
        except (BusinessError,ValueError,UnicodeError) as e: self.respond(400,{'error':str(e)})
        except sqlite3.OperationalError: self.respond(503,{'error':'Database temporarily busy; try again.'})
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8010)
    parser.add_argument('--db',type=Path,default=DB)
    args=parser.parse_args(); DB=args.db; setup(DB)
    print(f'FlowStock: http://127.0.0.1:{args.port}',flush=True)
    ThreadingHTTPServer(('127.0.0.1',args.port),Handler).serve_forever()
