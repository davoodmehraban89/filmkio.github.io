import json
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from source_sync import Config,connect,pull_once,ContractError
from qa_bridge import QA_ENDPOINT,QA_SOURCE,handler,read_page,NotReady,Conflict

def event(rev,ident,title=None,kind="movie",**kw):
    e=dict(revision=rev,id=ident,operation="delete" if title is None else "upsert")
    if title is not None:e["item"]=dict(id=ident,title=title,type=kind,**kw)
    return e

def fake_feed(source,events,stream="synthetic-v1"):
    def fetch(cfg,cursor,until,etag):
        head=len(events) if until is None else until
        rows=events[cursor:min(cursor+100,head)]
        rev=rows[-1]["revision"] if rows else cursor
        return 200,"",json.dumps(dict(schema_version=1,source=source,stream_id=stream,from_revision=cursor,head_revision=head,revision=rev,has_more=rev<head,changes=rows)).encode()
    return fetch

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=str(Path(self.temp.name)/"source.db")
        self.db=connect(self.path)
        self.cfg=Config(QA_ENDPOINT,QA_SOURCE,"synthetic-only")
        self.events=[]
        self.server=ThreadingHTTPServer(("127.0.0.1",0),handler(self.path))
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.url="http://127.0.0.1:%s/v1/catalog/changes"%self.server.server_port
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
        self.db.close();self.temp.cleanup()
    def pull(self):
        return pull_once(self.db,self.cfg,fake_feed(QA_SOURCE,self.events))
    def page(self,revision,limit=100,tag=None):
        headers={"If-None-Match":tag} if tag else {}
        with urlopen(Request(self.url+"?cursor=%s&limit=%s"%(revision,limit),headers=headers),timeout=10) as r:
            return json.load(r),r.headers["ETag"]
    def collect(self,cache,rev=0,limit=100):
        pages=0
        while True:
            p,_=self.page(rev,limit);pages+=1
            self.assertTrue(p["fixture"])
            self.assertEqual(p["schema_version"],1)
            for e in p["changes"]:
                self.assertEqual(e["revision"],rev+1)
                rev=e["revision"]
                if e["operation"]=="delete":cache.pop(e["id"],None)
                else:cache[e["id"]]=e["item"]
            self.assertEqual(str(rev),p["next_cursor"])
            self.assertEqual(rev,p["revision"])
            if not p["has_more"]:return rev,pages
    def test_full_path_add_edit_delete_and_resume(self):
        self.events=[event(1,"a","A",title_fa="الف"),event(2,"s","Series","series"),event(3,"e","Episode","episode",parent_id="s",season=1,episode=1)]
        self.pull()
        cache={};rev,pages=self.collect(cache,limit=2)
        self.assertEqual((rev,pages),(3,2));self.assertEqual(cache["a"]["title_fa"],"الف")
        self.events.extend([event(4,"a","Updated"),event(5,"e"),event(6,"b","New")])
        self.pull()
        # Reopen writer to demonstrate persisted checkpoint.
        self.db.close();self.db=connect(self.path)
        self.assertEqual(self.pull()["changes"],0)
        rev,_=self.collect(cache,rev)
        self.assertEqual(rev,6);self.assertEqual(set(cache),{"a","s","b"})
        self.assertEqual(cache["a"]["title"],"Updated")
        rows=dict(self.db.execute("SELECT id,body FROM catalog"))
        self.assertEqual(cache,{k:json.loads(v) for k,v in rows.items()})
    def test_empty_etag_and_update(self):
        self.pull();p,tag=self.page(0)
        self.assertEqual(p["changes"],[])
        with self.assertRaises(HTTPError) as e:self.page(0,tag=tag)
        self.assertEqual(e.exception.code,304)
        self.events.append(event(1,"a","A"));self.pull()
        p,newtag=self.page(0,tag=tag);self.assertNotEqual(tag,newtag)
        self.assertEqual(p["revision"],1)
    def test_partial_failure_does_not_publish(self):
        self.events=[event(1,"a","A")];self.pull()
        self.events.append(event(2,"bad","Episode","episode",parent_id="absent",season=1,episode=1))
        with self.assertRaises(ContractError):self.pull()
        p,_=self.page(0);self.assertEqual(p["revision"],1)
    def test_refuses_real_source_and_not_ready(self):
        with self.assertRaises(HTTPError) as e:self.page(0)
        self.assertEqual(e.exception.code,503)
        cfg=Config("https://authorized.example/changes","filmkio","test")
        pull_once(self.db,cfg,fake_feed("filmkio",[event(1,"a","A")]))
        with self.assertRaises(NotReady):read_page(self.path,0,100)
    def test_cursor_invalid_and_blank_localized_title(self):
        self.events=[event(1,"a","A",title_fa="")];self.pull()
        p,_=self.page(0)
        self.assertNotIn("title_fa",p["changes"][0]["item"])
        with self.assertRaises(HTTPError) as e:self.page(2)
        self.assertEqual(e.exception.code,409)
    def test_large_catalog_18000(self):
        self.events=[event(i,"qa-%05d"%i,"Synthetic title %d"%i) for i in range(1,18001)]
        self.assertEqual(self.pull()["changes"],18000)
        cache={};rev,pages=self.collect(cache)
        self.assertEqual((rev,pages,len(cache)),(18000,180,18000))
        self.events.extend([event(18001,"qa-00001","Updated"),event(18002,"qa-00002"),event(18003,"qa-new","New")])
        self.pull();rev,pages=self.collect(cache,rev)
        self.assertEqual((rev,pages,len(cache)),(18003,1,18000))
        self.assertEqual(cache["qa-00001"]["title"],"Updated")
        self.assertNotIn("qa-00002",cache)

if __name__=="__main__":unittest.main()
