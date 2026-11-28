#!/usr/bin/env python3
"""Local-only web API, CLI, and MCP stdio transport (no third-party dependencies)."""
import argparse
import functools
import json
import os
import subprocess
import sys
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from store import Store, Conflict

ROOT=Path(__file__).resolve().parents[1]

def field(kind,description,**kw): return {'type':kind,'description':description,**kw}
DATE=field('string','日历日期 YYYY-MM-DD；省略为本机今天')
ID=field('string','先用 read_week 查询获得的精确任务或周目标 ID')
TEXT=field('string','计划或小结内容')
TOOLS=[]
def tool(name,description,properties,required=(),readonly=False):
    TOOLS.append({'name':name,'description':description,'inputSchema':{'type':'object','properties':properties,'required':list(required),'additionalProperties':False},'annotations':{'readOnlyHint':readonly,'destructiveHint':False,'openWorldHint':False}})
tool('read_week','读取指定周全部目标、七天计划、心情、小结及实际进度。',{'date':DATE},readonly=True)
tool('storage_info','查看本机 SQLite 数据库的实际位置和版本。',{},readonly=True)
tool('open_plan','启动本机八宫格界面，返回地址；不修改计划。',{})
tool('add_goal','创建周目标，明确总量和单位。',{'date':DATE,'text':TEXT,'total':field('number','周目标总量',exclusiveMinimum=0),'unit':field('string','章、页、次、分钟等'),'sticker':field('string','贴纸 ID，如 animal-cat 或 gradient-garden')},('text','total','unit'))
tool('add_task','添加某一天的计划，可关联同一周的目标。',{'date':DATE,'text':TEXT,'goal_id':ID,'time':field('string','可选 HH:MM'),'period':field('string','可选时段',enum=['','morning','afternoon','evening']),'sticker':field('string','贴纸 ID')},('text',))
tool('complete_task','标记每日任务完成或取消；关联目标时 amount 是本次实际量，修改会替换旧量，不重复累计。',{'date':DATE,'id':ID,'done':field('boolean','true 完成，false 取消'),'amount':field('number','本次实际完成数量',exclusiveMinimum=0)},('id',))
tool('complete_goal','手动完成或取消手动完成周目标；取消后恢复实际行动计算，不改动日任务。',{'date':DATE,'id':ID,'done':field('boolean','true 手动完成，false 恢复按行动计算')},('id',))
tool('record_mood','记录一天的心情与附言。',{'date':DATE,'mood':field('string','心情',enum=['happy','calm','energetic','low','anxious','tired','']),'note':TEXT},('mood',))
tool('write_summary','保存本周小结（替换本周小结文本）。',{'date':DATE,'text':TEXT},('text',))
tool('set_schedule','分配/移动今日任务；time 和 period 都为空时只取消时间安排，不删除任务。',{'date':DATE,'id':ID,'time':field('string','HH:MM，空表示无具体时间'),'period':field('string','时段',enum=['','morning','afternoon','evening'])},('id',))

def validate_args(name,args):
    spec=next((t for t in TOOLS if t['name']==name),None)
    if not spec or not isinstance(args,dict): raise ValueError('未知工具或参数格式错误')
    schema=spec['inputSchema']
    if set(args)-set(schema['properties']) or set(schema['required'])-set(args): raise ValueError('缺少必要参数或包含未知参数')
    for key,value in args.items():
        rule=schema['properties'][key]; kind=rule['type']
        if not ((kind=='string' and isinstance(value,str)) or (kind=='boolean' and isinstance(value,bool)) or (kind=='number' and isinstance(value,(float,int)) and not isinstance(value,bool))): raise ValueError('参数类型错误：'+key)
        if 'enum' in rule and value not in rule['enum']: raise ValueError('参数值错误：'+key)
    return args

def start_web(store,port=8768):
    url='http://127.0.0.1:'+str(port)
    def healthy():
        try:
            with urllib.request.urlopen(url+'/api/info',timeout=1) as r: return json.load(r).get('database')==str(store.path)
        except Exception: return False
    if not healthy():
        subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'web','--port',str(port),'--db',str(store.path)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        for _ in range(30):
            if healthy(): break
            time.sleep(.1)
        else: raise ValueError('本地服务启动失败或端口被其他应用占用')
    return {'url':url,'database':str(store.path)}

def invoke(store,name,args):
    validate_args(name,args)
    if name=='open_plan': return start_web(store)
    return store.operate(name,args)

def mcp(store):
    for raw in sys.stdin.buffer:
        request=None
        try:
            if len(raw)>1024*1024: raise ValueError('请求过大')
            request=json.loads(raw)
            if 'id' not in request: continue
            method=request.get('method'); params=request.get('params',{})
            if method=='initialize':
                version=params.get('protocolVersion')
                result={'protocolVersion':version if version in ('2024-11-05','2025-03-26','2025-06-18','2025-11-25') else '2025-06-18','capabilities':{'tools':{}},'serverInfo':{'name':'weekly-plan','version':'0.1.3'}}
            elif method=='ping': result={}
            elif method=='tools/list': result={'tools':TOOLS}
            elif method=='tools/call':
                try:
                    value=invoke(store,params['name'],params.get('arguments',{}))
                    result={'content':[{'type':'text','text':json.dumps(value,ensure_ascii=False,allow_nan=False)}],'isError':False}
                except (ValueError,KeyError,TypeError) as e:
                    result={'content':[{'type':'text','text':str(e)}],'isError':True}
            else:
                print(json.dumps({'jsonrpc':'2.0','id':request['id'],'error':{'code':-32601,'message':'Method not found'}}),flush=True); continue
            print(json.dumps({'jsonrpc':'2.0','id':request['id'],'result':result},ensure_ascii=False),flush=True)
        except Exception as e:
            print(json.dumps({'jsonrpc':'2.0','id':request.get('id') if isinstance(request,dict) else None,'error':{'code':-32603 if request else -32700,'message':str(e)}}),flush=True)

class Handler(SimpleHTTPRequestHandler):
    def log_message(self,*args): pass
    def allowed(self):
        expected='127.0.0.1:'+str(self.server.server_port)
        return self.headers.get('Host')==expected and self.headers.get('Origin','http://'+expected)=='http://'+expected
    def reply(self,code,data):
        raw=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(code); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        if not self.allowed(): return self.reply(403,{'error':'只允许本机来源'})
        if self.path=='/api/state': return self.reply(200,self.server.store.read())
        if self.path=='/api/info': return self.reply(200,{'database':str(self.server.store.path)})
        if self.path.split('?')[0] not in ('/','/index.html','/app.js','/style.css','/season.mjs'): return self.reply(404,{'error':'Not found'})
        return super().do_GET()
    def do_POST(self):
        if not self.allowed() or self.headers.get('X-Weekly-Plan')!='1': return self.reply(403,{'error':'来源校验失败'})
        if self.path!='/api/state': return self.reply(404,{'error':'Not found'})
        try:
            size=int(self.headers.get('Content-Length','0'))
            if size<1 or size>10*1024*1024: raise ValueError('备份大小无效，最大 10 MB')
            value=json.loads(self.rfile.read(size)); result=self.server.store.write(value['data'],value['revision']); self.reply(200,result)
        except Conflict as e: self.reply(409,{'error':str(e)})
        except (ValueError,KeyError,TypeError,AttributeError) as e: self.reply(400,{'error':str(e)})
    def end_headers(self):
        self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer'); super().end_headers()

def main():
    p=argparse.ArgumentParser(); p.add_argument('mode',choices=['mcp','web','call']); p.add_argument('--db'); p.add_argument('--port',type=int,default=8768); p.add_argument('--tool'); p.add_argument('--args',default='{}'); a=p.parse_args()
    store=Store(a.db)
    if a.mode=='mcp': return mcp(store)
    if a.mode=='call':
        try: print(json.dumps(invoke(store,a.tool,json.loads(a.args)),ensure_ascii=False,indent=2))
        except (ValueError,KeyError,TypeError) as e: p.exit(1,str(e)+'\n')
        return
    httpd=ThreadingHTTPServer(('127.0.0.1',a.port),functools.partial(Handler,directory=str(ROOT/'web'))); httpd.store=store
    print('Weekly plan: http://127.0.0.1:'+str(a.port),flush=True)
    try: httpd.serve_forever()
    except KeyboardInterrupt: pass
    finally: httpd.server_close()
if __name__=='__main__': main()
