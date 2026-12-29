import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from source_sync import Config,Blocked,ContractError,Temporary,connect,pull_once,retry_seconds,https_fetch

def movie(i,title="Title"):
    return {"id":i,"title":title,"type":"movie"}
def up(rev,item):
    return {"revision":rev,"id":item["id"],"operation":"upsert","item":item}
def delete(rev,i):
    return {"revision":rev,"id":i,"operation":"delete"}
def response(start,head,rows,stream="stream1",source="filmkio",etag='"test"'):
    revision=rows[-1]["revision"] if rows else start
    return 200,etag,json.dumps(dict(schema_version=1,source=source,stream_id=stream,from_revision=start,head_revision=head,revision=revision,has_more=revision<head,changes=rows)).encode()

class ConnectorTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=connect(str(Path(self.temp.name)/"test.db"))
        self.cfg=Config("https://provider.example/catalog/changes","filmkio","QA-only authorization fixture","secret")
    def tearDown(self):
        self.db.close();self.temp.cleanup()
    def pull(self,*pages):
        calls=[]
        def fetch(cfg,cursor,until,etag):
            calls.append((cursor,until,etag))
            return pages[len(calls)-1]
        result=pull_once(self.db,self.cfg,fetch,clock=lambda:100)
        return result,calls
    def test_initial_and_multi_page_watermark(self):
        result,calls=self.pull(response(0,2,[up(1,movie("a"))]),response(1,2,[up(2,movie("b"))]))
        self.assertEqual(result["revision"],2)
        self.assertEqual(calls,[(0,None,""),(1,2,"")])
        self.assertEqual(self.db.execute("SELECT count(*) FROM catalog").fetchone()[0],2)
    def test_update_delete_and_no_implicit_delete(self):
        self.pull(response(0,2,[up(1,movie("a")),up(2,movie("b"))]))
        self.pull(response(2,3,[up(3,movie("a","New"))]))
        self.assertEqual(self.db.execute("SELECT count(*) FROM catalog").fetchone()[0],2)
        self.pull(response(3,4,[delete(4,"b")]))
        self.assertEqual(self.db.execute("SELECT id FROM catalog").fetchall(),[("a",)])
        self.assertEqual(self.db.execute("SELECT count(*) FROM events").fetchone()[0],4)
    def test_etag_scoped_and_304(self):
        self.pull(response(0,1,[up(1,movie("a"))]))
        _,calls=self.pull(response(1,1,[]))
        self.assertEqual(calls,[(1,None,"")])
        result,calls=self.pull((304,'"test"',b""))
        self.assertEqual(calls,[(1,None,'"test"')]);self.assertEqual(result["changes"],0)
    def test_gap_and_second_page_failure_atomic(self):
        self.pull(response(0,1,[up(1,movie("a"))]))
        with self.assertRaises(ContractError):
            self.pull(response(1,4,[up(2,movie("b"))]),response(2,4,[up(4,movie("c"))]))
        self.assertEqual(self.db.execute("SELECT revision FROM state").fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT id FROM catalog").fetchall(),[("a",)])
    def test_stream_and_endpoint_binding(self):
        self.pull(response(0,1,[up(1,movie("a"))]))
        with self.assertRaises(Blocked):self.pull(response(1,1,[],stream="reset"))
        with self.assertRaises(Blocked):
            pull_once(self.db,Config("https://other.example/changes","filmkio","QA"),lambda *a:None)
    def test_episode_integrity_rollback(self):
        episode=dict(id="e",title="Ep",type="episode",parent_id="s",season=1,episode=1)
        with self.assertRaises(ContractError):self.pull(response(0,1,[up(1,episode)]))
        self.assertEqual(self.db.execute("SELECT count(*) FROM events").fetchone()[0],0)
        self.pull(response(0,2,[up(1,episode),up(2,dict(id="s",title="Series",type="series"))]))
        with self.assertRaises(ContractError):self.pull(response(2,3,[delete(3,"s")]))
        self.assertEqual(self.db.execute("SELECT revision FROM state").fetchone()[0],2)
    def test_whitelist_and_secret_redaction(self):
        item=movie("a");item.update(token="secret",media_url="https://example.test/secret")
        self.pull(response(0,1,[up(1,item)]))
        self.assertNotIn("secret",self.db.execute("SELECT body FROM catalog").fetchone()[0])
        self.assertNotIn("secret",repr(self.cfg))
    def test_config_fail_closed(self):
        for endpoint in ("http://provider.example/changes","https://u:p@provider.example/changes","https://provider.example/changes?token=x",""):
            with self.assertRaises(Blocked):Config(endpoint,"filmkio","QA")
        with self.assertRaises(Blocked):Config("https://provider.example/changes","filmkio","")
    def test_retry_after(self):
        self.assertEqual(retry_seconds("120"),120)
        self.assertEqual(retry_seconds("invalid"),0)
        self.assertEqual(retry_seconds("999999"),86400)
    def test_http_errors_no_redirect_or_bypass(self):
        from urllib.error import HTTPError
        from email.message import Message
        from io import BytesIO
        for code,expected in [(401,Blocked),(403,Blocked),(302,Blocked),(409,Blocked),(429,Temporary),(503,Temporary)]:
            headers=Message();headers["Retry-After"]="30"
            e=HTTPError(self.cfg.endpoint,code,"",headers,BytesIO(b""))
            with patch("source_sync.urllib.request.build_opener") as opener:
                opener.return_value.open.side_effect=e
                with self.assertRaises(expected):https_fetch(self.cfg,0,None,"")
    def test_concurrent_cursor_conflict(self):
        self.pull(response(0,1,[up(1,movie("a"))]))
        def fetch(*args):
            self.pull(response(1,2,[up(2,movie("b"))]))
            return response(1,2,[up(2,movie("c"))])
        with self.assertRaises(Temporary):pull_once(self.db,self.cfg,fetch)
        self.assertEqual(self.db.execute("SELECT id FROM catalog ORDER BY id").fetchall(),[("a",),("b",)])
    def test_unauthorized_source_and_duplicate_json(self):
        with self.assertRaises(ContractError):self.pull(response(0,0,[],source="wrong"))
        with self.assertRaises(ContractError):self.pull((200,"",b'{"schema_version":1,"schema_version":1}'))
        self.assertEqual(self.db.execute("SELECT count(*) FROM state").fetchone()[0],0)

if __name__=="__main__":unittest.main()
