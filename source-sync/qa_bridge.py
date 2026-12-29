"""Loopback-only bridge from source-sync events to the TV QA protocol.

Deliberately refuses non-fixture sources. Never marks live provider data as QA.
No second database, no network requests to the original provider.
"""
import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit,parse_qs

QA_SOURCE="filmkio-qa-fixture"
QA_ENDPOINT="https://provider.example/catalog/changes"
MAX_ITEMS=30000

class NotReady(Exception): pass
class Conflict(Exception): pass

def open_readonly(path):
    return sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True,timeout=5)

def read_page(path,cursor,limit):
    with closing(open_readonly(path)) as db:
        with db:
            db.execute("BEGIN")
            row=db.execute("SELECT source,endpoint,stream,revision,checked_at FROM state WHERE singleton=1").fetchone()
            if not row or row[0]!=QA_SOURCE or row[1]!=QA_ENDPOINT:
                raise NotReady("synthetic QA source required")
            head=row[3]
            if cursor<0 or cursor>head or not 1<=limit<=100:
                raise Conflict("invalid cursor or limit")
            if db.execute("SELECT count(*) FROM catalog").fetchone()[0]>MAX_ITEMS:
                raise Conflict("TV QA catalog limit exceeded")
            rows=db.execute("SELECT revision,id,operation,body FROM events WHERE revision>? AND revision<=? ORDER BY revision LIMIT ?",(cursor,head,limit)).fetchall()
            events=[]
            for rev,ident,op,body in rows:
                if rev!=cursor+1 or op not in ("upsert","delete"):
                    raise Conflict("invalid event history")
                e={"revision":rev,"id":ident,"operation":op}
                if op=="upsert":
                    item=json.loads(body)
                    if item.get("id")!=ident:
                        raise Conflict("invalid event item")
                    # An optional blank localized title must not hide the original title.
                    if not item.get("title_fa","").strip():
                        item.pop("title_fa",None)
                    e["item"]=item
                events.append(e);cursor=rev
            if cursor<head and not events:
                raise Conflict("missing history")
            return dict(schema_version=1,fixture=True,revision=cursor,next_cursor=str(cursor),has_more=cursor<head,changes=events)

def handler(path):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            u=urlsplit(self.path)
            if u.path!="/v1/catalog/changes": self.send_error(404);return
            try:
                q=parse_qs(u.query,keep_blank_values=True,strict_parsing=True,max_num_fields=2)
                if set(q)-{"cursor","limit"} or any(len(v)!=1 for v in q.values()):
                    raise ValueError()
                cursor=int(q.get("cursor",["0"])[0]);limit=int(q.get("limit",["100"])[0])
                body=json.dumps(read_page(path,cursor,limit),ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
            except (ValueError,Conflict):
                self.send_error(409,"Invalid cursor or history");return
            except (sqlite3.Error,NotReady):
                self.send_error(503,"QA source not ready");return
            tag='"'+hashlib.sha256(body).hexdigest()+'"'
            unchanged=self.headers.get("If-None-Match")==tag
            self.send_response(304 if unchanged else 200)
            self.send_header("ETag",tag)
            self.send_header("Cache-Control","no-cache")
            if not unchanged:
                self.send_header("Content-Type","application/json; charset=utf-8")
                self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            if not unchanged:self.wfile.write(body)
    return Handler

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",required=True)
    p.add_argument("--port",type=int,default=8766)
    a=p.parse_args()
    # HTTP only on local loopback. Never expose or use as a production gateway.
    ThreadingHTTPServer(("127.0.0.1",a.port),handler(a.db)).serve_forever()

if __name__=="__main__":main()
