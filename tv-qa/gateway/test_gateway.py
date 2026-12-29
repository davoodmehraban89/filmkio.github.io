import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import urlopen,Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from gateway import init,ingest,page,handler

def snap(*items): return dict(fixture=True,complete=True,items=list(items))
def movie(id,title): return dict(id=id,title=title,type="movie")

class SyncTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=str(Path(self.temp.name)/"test.db")
        self.db=sqlite3.connect(self.path)
        init(self.db)
    def tearDown(self):
        self.db.close(); self.temp.cleanup()
    def test_insert_update_delete_idempotent(self):
        self.assertEqual(ingest(self.db,snap(movie("a","A"),movie("b","B"))),2)
        self.assertEqual(ingest(self.db,snap(movie("a","A"),movie("b","B"))),2)
        self.assertEqual(ingest(self.db,snap(movie("a","A2"),movie("c","C"))),5)
        changes=page(self.db,2,100)["changes"]
        self.assertEqual([(x["id"],x["operation"]) for x in changes],[("a","upsert"),("c","upsert"),("b","delete")])
        self.assertEqual(len(list(self.db.execute("SELECT * FROM items"))),2)
    def test_invalid_is_atomic(self):
        ingest(self.db,snap(movie("a","A")))
        for bad in [snap(movie("b","B"),movie("b","duplicate")),{"items":[]},snap(),dict(fixture=False,complete=True,items=[])]:
            with self.assertRaises(ValueError): ingest(self.db,bad)
        self.assertEqual(page(self.db,0,100)["revision"],1)
    def test_pagination(self):
        ingest(self.db,snap(*(movie(str(i),"T") for i in range(5))))
        cur=0; observed=[]
        while True:
            p=page(self.db,cur,2); observed.extend(x["revision"] for x in p["changes"])
            cur=int(p["next_cursor"])
            if not p["has_more"]: break
        self.assertEqual(observed,[1,2,3,4,5])
        self.assertEqual(page(self.db,5,2)["changes"],[])
        with self.assertRaises(ValueError): page(self.db,6,2)
    def test_episode_and_parent_validation(self):
        s=dict(id="s",title="Series",type="series")
        e=dict(id="e",title="Episode",type="episode",parent_id="s",season=1,episode=1)
        with self.assertRaises(ValueError): ingest(self.db,snap(e))
        ingest(self.db,snap(s,e))
        self.assertEqual(len(page(self.db,0,100)["changes"]),2)
    def test_explicit_empty(self):
        ingest(self.db,snap(movie("a","A")))
        ingest(self.db,snap(),allow_empty=True)
        self.assertEqual(page(self.db,1,100)["changes"][0]["operation"],"delete")
    def test_http_etag_and_cursor(self):
        ingest(self.db,snap(movie("a","A")))
        server=ThreadingHTTPServer(("127.0.0.1",0),handler(self.path))
        thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
        url="http://127.0.0.1:%s/v1/catalog/changes?cursor=0&limit=1"%server.server_port
        try:
            with urlopen(url,timeout=5) as r:
                tag=r.headers["ETag"]; self.assertEqual(json.load(r)["revision"],1)
            with self.assertRaises(HTTPError) as e: urlopen(Request(url,headers={"If-None-Match":tag}),timeout=5)
            self.assertEqual(e.exception.code,304)
            ingest(self.db,snap(movie("a","A"),movie("b","B")))
            with urlopen(Request(url,headers={"If-None-Match":tag}),timeout=5) as r:
                self.assertTrue(json.load(r)["has_more"])
            with self.assertRaises(HTTPError) as e: urlopen(url.replace("cursor=0","cursor=999"),timeout=5)
            self.assertEqual(e.exception.code,409)
        finally: server.shutdown(); server.server_close(); thread.join()

if __name__=="__main__": unittest.main()
