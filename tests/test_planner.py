import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'plugins/weekly-plan/server'))
from store import Store,Conflict
from main import Handler,ThreadingHTTPServer,ROOT,functools

class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.store=Store(Path(self.tmp.name)/'test.sqlite3'); self.day='2026-11-28'
    def tearDown(self): self.tmp.cleanup()
    def test_quantity_replace_undo_and_manual(self):
        goal=self.store.operate('add_goal',{'date':self.day,'text':'读一本书','total':10,'unit':'章','sticker':'animal-cat'})
        task=self.store.operate('add_task',{'date':self.day,'text':'阅读','goal_id':goal['id']})
        for amount,expected in [(2,20),(3,30)]:
            result=self.store.operate('complete_task',{'date':self.day,'id':task['id'],'amount':amount})
            self.assertEqual(result['goalProgress']['percent'],expected)
        self.store.operate('complete_goal',{'date':self.day,'id':goal['id']})
        result=self.store.operate('complete_goal',{'date':self.day,'id':goal['id'],'done':False})
        self.assertEqual(result['percent'],30)
        result=self.store.operate('complete_task',{'date':self.day,'id':task['id'],'done':False})
        self.assertEqual(result['goalProgress']['percent'],0)
        self.assertEqual(result['task']['actualAmount'],3)
    def test_schedule_removal_preserves_task(self):
        task=self.store.operate('add_task',{'date':self.day,'text':'八段锦','time':'08:00','period':'morning'})
        self.store.operate('set_schedule',{'date':self.day,'id':task['id']})
        task=self.store.operate('read_week',{'date':self.day})['days'][5]['tasks'][0]
        self.assertEqual(task['text'],'八段锦'); self.assertEqual(task['time'],'')
    def test_stale_document_does_not_overwrite(self):
        a=self.store.read(); b=self.store.read()
        self.store.operate('add_task',{'date':self.day,'text':'保存后的任务'})
        with self.assertRaises(Conflict): self.store.write(a['data'],b['revision'])
        self.assertEqual(len(self.store.operate('read_week',{'date':self.day})['days'][5]['tasks']),1)
    def test_invalid_backup_preserves_previous(self):
        before=self.store.read()
        with self.assertRaises(ValueError): self.store.write({'version':1,'weeks':{'2026-11-28':{}}},0)
        self.assertEqual(self.store.read(),before)
    def test_http_origin_cas_and_mcp_share_storage(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Handler,directory=str(ROOT/'web')));server.store=self.store
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        url='http://127.0.0.1:'+str(server.server_port)
        try:
            snap=json.load(urllib.request.urlopen(url+'/api/state'))
            for headers in ({},{'X-Weekly-Plan':'1','Origin':'https://other.example'}):
                req=urllib.request.Request(url+'/api/state',data=json.dumps(snap).encode(),headers=headers)
                with self.assertRaises(urllib.error.HTTPError) as e: urllib.request.urlopen(req)
                self.assertEqual(e.exception.code,403)
            messages=[{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-06-18'}},{'jsonrpc':'2.0','id':2,'method':'tools/call','params':{'name':'add_task','arguments':{'date':self.day,'text':'来自对话'}}},{'jsonrpc':'2.0','id':3,'method':'tools/list'}]
            run=subprocess.run([sys.executable,str(ROOT/'server/main.py'),'mcp','--db',str(self.store.path)],input='\n'.join(json.dumps(x) for x in messages)+'\n',capture_output=True,text=True,check=True)
            responses=[json.loads(line) for line in run.stdout.splitlines()]
            self.assertFalse(responses[1]['result']['isError'])
            state=json.load(urllib.request.urlopen(url+'/api/state')); self.assertEqual(state['data']['weeks']['2026-11-23']['days'][5]['tasks'][0]['text'],'来自对话')
            req=urllib.request.Request(url+'/api/state',data=json.dumps(snap).encode(),headers={'X-Weekly-Plan':'1'})
            with self.assertRaises(urllib.error.HTTPError) as e: urllib.request.urlopen(req)
            self.assertEqual(e.exception.code,409)
        finally:server.shutdown();server.server_close();thread.join()
if __name__=='__main__':unittest.main()
