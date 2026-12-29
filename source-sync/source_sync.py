"""Authorized, read-only catalog event feed connector. No scraping or API discovery."""
import argparse
import datetime
import email.utils
import json
import os
import random
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

MAX_PAGE=2*1024*1024
MAX_BATCH=64*1024*1024
MAX_PAGES=1000
PAGE_SIZE=100
SAFE_ID=re.compile(r"^[A-Za-z0-9._:-]{1,128}$")

class Blocked(Exception): pass
class ContractError(Blocked): pass
class Temporary(Exception):
    def __init__(self,wait=0):
        super().__init__("temporary upstream failure")
        self.wait=wait

@dataclass(frozen=True)
class Config:
    endpoint:str
    source:str
    authorization_ref:str
    token:str=field(default="",repr=False)
    def __post_init__(self):
        try: u=urllib.parse.urlsplit(self.endpoint)
        except ValueError: raise Blocked("invalid endpoint") from None
        if u.scheme!="https" or not u.hostname or u.username or u.password or u.query or u.fragment or not u.path:
            raise Blocked("explicit HTTPS feed endpoint without credentials or query required")
        if not SAFE_ID.fullmatch(self.source) or not self.authorization_ref.strip():
            raise Blocked("source identity and authorization reference required")
        if any(c in self.token for c in "\r\n"):
            raise Blocked("invalid credential")

def connect(path):
    db=sqlite3.connect(path,timeout=10)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS state(
      singleton INTEGER PRIMARY KEY CHECK(singleton=1),
      source TEXT NOT NULL, endpoint TEXT NOT NULL, stream TEXT NOT NULL,
      revision INTEGER NOT NULL, etag TEXT NOT NULL,
      checked_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS catalog(
      id TEXT PRIMARY KEY, kind TEXT NOT NULL, parent_id TEXT,
      body TEXT NOT NULL, revision INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS events(
      revision INTEGER PRIMARY KEY, id TEXT NOT NULL, operation TEXT NOT NULL, body TEXT);
    """)
    db.commit()
    return db

def strict_object(pairs):
    out={}
    for k,v in pairs:
        if k in out: raise ContractError("duplicate JSON key")
        out[k]=v
    return out

def decode(raw):
    try: return json.loads(raw,object_pairs_hook=strict_object)
    except (ValueError,UnicodeError,RecursionError): raise ContractError("invalid JSON") from None

def integer(value,minimum=0):
    if type(value) is not int or not minimum<=value<=2**63-1: raise ContractError("invalid integer")
    return value

def identifier(value):
    if not isinstance(value,str) or not SAFE_ID.fullmatch(value): raise ContractError("invalid stable ID")
    return value

def clean_item(obj,ident):
    if not isinstance(obj,dict) or identifier(obj.get("id"))!=ident: raise ContractError("item ID mismatch")
    kind=obj.get("type")
    title=obj.get("title")
    if kind not in ("movie","series","episode") or not isinstance(title,str) or not title.strip() or len(title)>512:
        raise ContractError("invalid title/type")
    result={"id":ident,"type":kind,"title":title}
    for key in ("title_fa","updated_at"):
        if key in obj:
            value=obj[key]
            if not isinstance(value,str) or len(value)>512: raise ContractError("invalid metadata")
            result[key]=value
    if "year" in obj: result["year"]=integer(obj["year"],1)
    if kind=="episode":
        result["parent_id"]=identifier(obj.get("parent_id"))
        result["season"]=integer(obj.get("season"),1)
        result["episode"]=integer(obj.get("episode"),1)
    # Whitelist only; do not retain credentials, stream URLs, descriptions or artwork.
    return result

def pack(obj): return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"))

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl): return None

def retry_seconds(value):
    if not value: return 0
    try: return min(86400,max(0,int(value)))
    except ValueError:
        try:
            d=email.utils.parsedate_to_datetime(value)
            if d.tzinfo is None: d=d.replace(tzinfo=datetime.timezone.utc)
            return min(86400,max(0,int(d.timestamp()-time.time())+1))
        except (ValueError,TypeError,OverflowError): return 0

def https_fetch(cfg,cursor,until,etag):
    q={"cursor":str(cursor),"limit":str(PAGE_SIZE)}
    if until is not None:q["until"]=str(until)
    req=urllib.request.Request(cfg.endpoint+"?"+urllib.parse.urlencode(q),headers={"Accept":"application/json","User-Agent":"FilmKio-Authorized-Sync/0.1"})
    if cfg.token:req.add_header("Authorization","Bearer "+cfg.token)
    if etag:req.add_header("If-None-Match",etag)
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=20) as r:
            if r.status!=200: raise ContractError("unexpected success status")
            if r.headers.get_content_type()!="application/json": raise ContractError("JSON content type required")
            raw=r.read(MAX_PAGE+1)
            if len(raw)>MAX_PAGE:raise ContractError("page too large")
            return 200,r.headers.get("ETag",""),raw
    except urllib.error.HTTPError as e:
        try:
            if e.code==304:return 304,e.headers.get("ETag",etag),b""
            if e.code==429 or 500<=e.code<=599:raise Temporary(retry_seconds(e.headers.get("Retry-After"))) from None
            if e.code in (401,403):raise Blocked("authorization rejected; stop and contact provider") from None
            if e.code==409:raise Blocked("cursor conflict; provider-directed reconciliation required") from None
            raise Blocked("upstream HTTP "+str(e.code)+"; no redirects or discovery") from None
        finally:e.close()
    except (urllib.error.URLError,TimeoutError,OSError):raise Temporary() from None

def current(db,cfg):
    row=db.execute("SELECT source,endpoint,stream,revision,etag FROM state WHERE singleton=1").fetchone()
    if row and row[:2]!=(cfg.source,cfg.endpoint):raise Blocked("database belongs to another source or endpoint")
    return row

def pull_once(db,cfg,fetch=https_fetch,clock=time.time):
    old=current(db,cfg)
    stream=old[2] if old else None
    start=old[3] if old else 0
    cursor=start; until=None; all_events=[]; total=0; final_etag=""
    for page in range(MAX_PAGES):
        status,etag,raw=fetch(cfg,cursor,until,old[4] if old and page==0 else "")
        if status==304:
            if not old or page!=0 or not old[4]:raise ContractError("unexpected 304")
            with db:
                db.execute("BEGIN IMMEDIATE")
                if current(db,cfg)!=old:raise Temporary()
                db.execute("UPDATE state SET checked_at=? WHERE singleton=1",(int(clock()),))
            return {"status":"unchanged","revision":start,"changes":0}
        if status!=200:raise ContractError("unexpected response")
        total+=len(raw)
        if len(raw)>MAX_PAGE or total>MAX_BATCH:raise ContractError("bounded batch exceeded")
        doc=decode(raw)
        if not isinstance(doc,dict) or type(doc.get("schema_version")) is not int or doc["schema_version"]!=1 or doc.get("source")!=cfg.source:
            raise ContractError("schema/source mismatch")
        incoming_stream=identifier(doc.get("stream_id"))
        if stream is None:stream=incoming_stream
        if incoming_stream!=stream:raise Blocked("stream changed; do not reset cursor automatically")
        if integer(doc.get("from_revision"))!=cursor:raise ContractError("cursor mismatch")
        head=integer(doc.get("head_revision"))
        if until is None:until=head
        if head!=until or head<cursor:raise ContractError("unstable watermark")
        rows=doc.get("changes")
        if not isinstance(rows,list) or len(rows)>PAGE_SIZE:raise ContractError("invalid page")
        for event in rows:
            if not isinstance(event,dict):raise ContractError("invalid event")
            rev=integer(event.get("revision"),1)
            if rev!=cursor+1 or rev>until:raise ContractError("revision gap")
            ident=identifier(event.get("id"));op=event.get("operation")
            if op=="upsert":item=clean_item(event.get("item"),ident)
            elif op=="delete":item=None
            else:raise ContractError("unknown operation")
            all_events.append((rev,ident,op,item));cursor=rev
        if integer(doc.get("revision"))!=cursor or type(doc.get("has_more")) is not bool or doc["has_more"]!=(cursor<until):
            raise ContractError("invalid page boundary")
        if cursor==until:
            # ETag is only reusable for an empty first page with exactly the same query.
            final_etag=etag if page==0 and cursor==start else ""
            if len(final_etag)>512 or "\r" in final_etag or "\n" in final_etag:final_etag=""
            break
        if not rows:raise ContractError("no progress")
    else:raise ContractError("page limit exceeded")
    now=int(clock())
    with db:
        db.execute("BEGIN IMMEDIATE")
        if current(db,cfg)!=old:raise Temporary()
        for rev,ident,op,item in all_events:
            body=pack(item) if item else None
            db.execute("INSERT INTO events VALUES(?,?,?,?)",(rev,ident,op,body))
            if op=="delete":db.execute("DELETE FROM catalog WHERE id=?",(ident,))
            else:db.execute("""INSERT INTO catalog VALUES(?,?,?,?,?)
              ON CONFLICT(id) DO UPDATE SET kind=excluded.kind,parent_id=excluded.parent_id,body=excluded.body,revision=excluded.revision""",
              (ident,item["type"],item.get("parent_id"),body,rev))
        if db.execute("""SELECT 1 FROM catalog e LEFT JOIN catalog s ON e.parent_id=s.id
          WHERE e.kind='episode' AND (s.id IS NULL OR s.kind!='series') LIMIT 1""").fetchone():
            raise ContractError("incomplete series/episode relationship; batch rolled back")
        db.execute("""INSERT INTO state VALUES(1,?,?,?,?,?,?,?)
          ON CONFLICT(singleton) DO UPDATE SET revision=excluded.revision,etag=excluded.etag,
          checked_at=excluded.checked_at,updated_at=excluded.updated_at""",
          (cfg.source,cfg.endpoint,stream,cursor,final_etag,now,now if all_events or not old else db.execute("SELECT updated_at FROM state").fetchone()[0]))
    return {"status":"updated" if all_events else "unchanged","revision":cursor,"changes":len(all_events)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",required=True)
    p.add_argument("--watch",action="store_true")
    p.add_argument("--interval",type=int,default=300)
    a=p.parse_args()
    if a.interval<30: p.error("minimum 30 seconds; provider limit may be higher")
    try:
        cfg=Config(os.getenv("FILMKIO_FEED_URL",""),os.getenv("FILMKIO_SOURCE_ID",""),os.getenv("FILMKIO_AUTHORIZATION_REF",""),os.getenv("FILMKIO_FEED_TOKEN",""))
        with connect(a.db) as db:
            failures=0
            while True:
                try:
                    print(pack(pull_once(db,cfg)),flush=True);failures=0;delay=a.interval
                except Temporary as e:
                    failures=min(failures+1,8)
                    delay=max(a.interval,min(3600,15*2**failures),e.wait)
                    print(pack({"status":"retry","delay_seconds":delay}),flush=True)
                    if not a.watch:return 2
                if not a.watch:return 0
                time.sleep(delay+random.uniform(0,3))
    except Blocked as e:
        print(pack({"status":"blocked","reason":str(e)}),flush=True);return 3
    except KeyboardInterrupt:return 130

if __name__=="__main__":raise SystemExit(main())
