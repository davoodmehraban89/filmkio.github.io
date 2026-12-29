"""Local QA gateway; only explicitly authorized full snapshots. No upstream discovery."""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

MAX_ITEMS=30000
MAX_FILE=32*1024*1024
FIELDS=("id","title","type","year","updated_at","description","season","episode","parent_id")

def encode(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()

def init(db):
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY,body TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS changes(revision INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT NOT NULL,operation TEXT NOT NULL,body TEXT);
    """)
    db.execute("INSERT OR IGNORE INTO meta VALUES('revision','0')")
    db.commit()

def normalize(doc):
    if not isinstance(doc,dict) or doc.get("complete") is not True:
        raise ValueError("explicit complete snapshot required")
    if doc.get("fixture") is not True:
        raise ValueError("QA only: synthetic fixture required")
    rows=doc.get("items")
    if not isinstance(rows,list) or len(rows)>MAX_ITEMS:
        raise ValueError("invalid items")
    result={}
    for row in rows:
        if not isinstance(row,dict): raise ValueError("invalid item")
        ident=row.get("id")
        title=row.get("title",row.get("title_fa"))
        kind=row.get("type",row.get("kind"))
        if not isinstance(ident,str) or not ident.strip() or len(ident)>128 or ident in result:
            raise ValueError("missing or duplicate stable id")
        if not isinstance(title,str) or not title.strip() or len(title)>512 or kind not in ("movie","series","episode"):
            raise ValueError("invalid title/type")
        item={"id":ident,"title":title,"type":kind}
        for field in ("year","updated_at","description","season","episode","parent_id"):
            value=row.get(field, row.get("release_year") if field=="year" else None)
            if value is not None:
                if isinstance(value,bool) or not isinstance(value,(str,int)) or len(str(value))>4096:
                    raise ValueError("invalid field")
                item[field]=value
        if kind=="episode":
            if not isinstance(item.get("parent_id"),str) or any(type(item.get(k)) is not int or item[k]<1 for k in ("season","episode")):
                raise ValueError("invalid episode")
        result[ident]=item
    for item in result.values():
        if item["type"]=="episode" and result.get(item["parent_id"],{}).get("type")!="series":
            raise ValueError("missing series")
    return result

def ingest(db,doc,allow_empty=False):
    desired=normalize(doc)
    if not desired and not allow_empty: raise ValueError("empty snapshot requires explicit approval")
    with db:
        db.execute("BEGIN IMMEDIATE")
        old=dict(db.execute("SELECT id,body FROM items"))
        revision=int(db.execute("SELECT v FROM meta WHERE k='revision'").fetchone()[0])
        for ident,item in sorted(desired.items()):
            body=encode(item).decode()
            if old.get(ident)!=body:
                revision=db.execute("INSERT INTO changes(id,operation,body) VALUES(?,'upsert',?)",(ident,body)).lastrowid
                db.execute("INSERT INTO items VALUES(?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",(ident,body))
        for ident in sorted(old.keys()-desired.keys()):
            revision=db.execute("INSERT INTO changes(id,operation) VALUES(?,'delete')",(ident,)).lastrowid
            db.execute("DELETE FROM items WHERE id=?",(ident,))
        db.execute("UPDATE meta SET v=? WHERE k='revision'",(str(revision),))
    return revision

def page(db,cursor,limit):
    with db:
        db.execute("BEGIN")
        head=int(db.execute("SELECT v FROM meta WHERE k='revision'").fetchone()[0])
        if cursor<0 or cursor>head: raise ValueError("invalid cursor")
        rows=db.execute("SELECT revision,id,operation,body FROM changes WHERE revision>? ORDER BY revision LIMIT ?",(cursor,limit+1)).fetchall()
        more=len(rows)>limit
        rows=rows[:limit]
        changes=[dict(revision=r,id=i,operation=o,**({"item":json.loads(b)} if b else {})) for r,i,o,b in rows]
        return dict(schema_version=1,fixture=True,revision=rows[-1][0] if rows else cursor,next_cursor=str(rows[-1][0] if rows else cursor),has_more=more,changes=changes)

def handler(dbpath):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            u=urlsplit(self.path)
            if u.path!="/v1/catalog/changes": self.send_error(404); return
            try:
                q=parse_qs(u.query)
                cursor=int(q.get("cursor",["0"])[0]); limit=int(q.get("limit",["100"])[0])
                if not 1<=limit<=100: raise ValueError()
                with sqlite3.connect(dbpath) as db: body=encode(page(db,cursor,limit))
            except ValueError: self.send_error(409,"Invalid cursor or limit"); return
            etag='"'+hashlib.sha256(body).hexdigest()+'"'
            self.send_response(304 if self.headers.get("If-None-Match")==etag else 200)
            self.send_header("ETag",etag)
            self.send_header("Cache-Control","no-cache")
            if self.headers.get("If-None-Match")!=etag:
                self.send_header("Content-Type","application/json; charset=utf-8")
                self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            if self.headers.get("If-None-Match")!=etag: self.wfile.write(body)
    return Handler

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db",required=True)
    s=p.add_subparsers(dest="command",required=True)
    i=s.add_parser("ingest"); i.add_argument("file"); i.add_argument("--allow-empty",action="store_true")
    h=s.add_parser("serve"); h.add_argument("--port",type=int,default=8765)
    a=p.parse_args()
    with sqlite3.connect(a.db) as db:
        init(db)
        if a.command=="ingest":
            with Path(a.file).open("rb") as f: raw=f.read(MAX_FILE+1)
            if len(raw)>MAX_FILE: raise ValueError("snapshot too large")
            print("revision",ingest(db,json.loads(raw),a.allow_empty)); return
    ThreadingHTTPServer(("127.0.0.1",a.port),handler(a.db)).serve_forever()

if __name__=="__main__": main()
