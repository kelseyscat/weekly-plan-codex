"""One transactional document shared by the web UI and conversation tools."""
from contextlib import contextmanager
import copy
import datetime as dt
import json
import math
import os
import sqlite3
import uuid
from pathlib import Path

MOODS = {'happy','calm','energetic','low','anxious','tired',''}
STICKERS = {'auto','animal-round','animal-rabbit','animal-cat','animal-dog','animal-fox','animal-panda','animal-frog'} | {'circle-'+x for x in ('sage','mint','butter','peach','lilac','sky')} | {'gradient-'+x for x in ('garden','dawn','cloud','meadow')}

def positive(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) and x > 0

def date(value=None):
    return dt.date.fromisoformat(value) if value else dt.date.today()

def monday(value=None):
    d=date(value)
    return (d-dt.timedelta(days=d.weekday())).isoformat()

def validate(data):
    if not isinstance(data,dict) or data.get('version') != 1 or not isinstance(data.get('weeks'),dict):
        raise ValueError('需要 version:1 的手帐备份')
    for key,w in data['weeks'].items():
        if monday(key)!=key or not isinstance(w,dict) or len(w.get('days',[]))!=7:
            raise ValueError('周日期必须是周一，且包含七天')
        if not all(isinstance(w.get(k),str) for k in ('reminder','reflection')) or not isinstance(w.get('goals'),list):
            raise ValueError('周目标、小结格式无效')
        seen=set()
        for t in w['goals'] + [t for day in w['days'] for t in day.get('tasks',[])]:
            if not isinstance(t,dict) or not isinstance(t.get('id'),str) or t['id'] in seen or not isinstance(t.get('text'),str) or not isinstance(t.get('done'),bool):
                raise ValueError('任务格式无效或 ID 重复')
            seen.add(t['id'])
            for field in ('time','goal','unit'):
                if field in t and not isinstance(t[field],str): raise ValueError('任务字段必须是文本：'+field)
            if 'measure' in t and t['measure'] not in ('actions','quantity'): raise ValueError('计量方式无效')
            if 'sticker' in t and t['sticker'] not in STICKERS: raise ValueError('贴纸无效')
            for field in ('amount','actualAmount','stepAmount','target','actionTarget'):
                if field in t and not positive(t[field]): raise ValueError('完成量和总量必须大于零')
            for field in ('actionTarget','stepAmount'):
                if field in t and int(t[field])!=t[field]: raise ValueError('步骤数必须是整数')
            if 'manualComplete' in t and not isinstance(t['manualComplete'],bool): raise ValueError('完成状态无效')
            if t.get('measure')=='quantity' and (not positive(t.get('target')) or not t.get('unit')): raise ValueError('缺少总量或单位')
            if t.get('time'):
                dt.datetime.strptime(t['time'],'%H:%M')
            if t.get('period','') not in ('','morning','afternoon','evening'): raise ValueError('时段无效')
        for day in w['days']:
            if not isinstance(day.get('tasks'),list) or not isinstance(day.get('note'),str): raise ValueError('日记录无效')
            if 'mood' in day and (day['mood'].get('id') not in MOODS or not isinstance(day['mood'].get('note'),str)): raise ValueError('心情无效')
    return data

class Conflict(ValueError): pass

class Store:
    def __init__(self,path=None):
        self.path=Path(path or os.environ.get('WEEKLY_PLAN_DB',str(Path.home()/'Library/Application Support/WeeklyPlan/planner.sqlite3'))).expanduser()
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as c:
            c.execute('CREATE TABLE IF NOT EXISTS journal (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, data TEXT NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS history (revision INTEGER PRIMARY KEY, data TEXT NOT NULL, saved_at TEXT DEFAULT CURRENT_TIMESTAMP)')
            c.execute('INSERT OR IGNORE INTO journal VALUES (1,0,?)',(json.dumps({'version':1,'weeks':{}}),))
        os.chmod(self.path,0o600)
    @contextmanager
    def connect(self):
        c=sqlite3.connect(str(self.path),timeout=10)
        try:
            with c: yield c
        finally: c.close()
    def read(self):
        with self.connect() as c:
            rev,data=c.execute('SELECT revision,data FROM journal WHERE id=1').fetchone()
        return {'revision':rev,'data':json.loads(data)}
    def write(self,data,revision):
        validate(data)
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            rev,old=c.execute('SELECT revision,data FROM journal WHERE id=1').fetchone()
            if not isinstance(revision,int) or isinstance(revision,bool) or revision!=rev: raise Conflict('数据已被另一个窗口或对话更新，请导出当前草稿后刷新重试')
            c.execute('INSERT INTO history(revision,data) VALUES (?,?)',(rev,old))
            c.execute('DELETE FROM history WHERE revision < ?', (max(0,rev-99),))
            c.execute('UPDATE journal SET revision=?,data=? WHERE id=1',(rev+1,json.dumps(data,ensure_ascii=False,allow_nan=False)))
        return {'revision':rev+1}
    def operate(self,operation,args):
        snapshot=self.read(); data=copy.deepcopy(snapshot['data'])
        if operation=='read_week':
            key=monday(args.get('date')); w=data['weeks'].get(key,empty_week())
            return {'week':key,**w,'goalProgress':[progress(g,w) for g in w['goals']]}
        if operation=='storage_info': return {'database':str(self.path),'revision':snapshot['revision']}
        key=monday(args.get('date')); w=data['weeks'].setdefault(key,empty_week())
        day=w['days'][date(args.get('date')).weekday()]
        if operation=='add_goal':
            target=args['total']; unit=args.get('unit','步')
            if not positive(target): raise ValueError('总量必须大于零')
            item=new_task(args); item.update(measure='quantity',target=target,unit=unit); w['goals'].append(item)
            result=item
        elif operation=='add_task':
            item=new_task(args)
            if args.get('goal_id'):
                if not any(g['id']==args['goal_id'] for g in w['goals']): raise ValueError('周目标不存在')
                item['goal']=args['goal_id']
            item.update(time=args.get('time',''),period=args.get('period',''))
            day['tasks'].append(item); result=item
        elif operation=='complete_task':
            item=find(day['tasks'],args['id']); done=args.get('done',True)
            if not isinstance(done,bool): raise ValueError('done 必须是布尔值')
            goal=next((g for g in w['goals'] if g['id']==item.get('goal')),None)
            if done and goal:
                amount=args.get('amount')
                if not positive(amount): raise ValueError('关联周目标的任务必须填写这次实际完成多少，如 amount:2')
                if goal.get('measure')!='quantity' and int(amount)!=amount: raise ValueError('步骤完成量必须是整数')
                item['actualAmount']=amount
            item['done']=done; result={'task':item,'goalProgress':progress(goal,w) if goal else None}
        elif operation=='complete_goal':
            item=find(w['goals'],args['id']); item['manualComplete']=args.get('done',True)
            result=progress(item,w)
        elif operation=='record_mood':
            if args['mood'] not in MOODS: raise ValueError('心情值无效')
            day['mood']={'id':args['mood'],'note':args.get('note','')}; result=day['mood']
        elif operation=='write_summary': w['reflection']=args['text']; result={'week':key,'summary':w['reflection']}
        elif operation=='set_schedule':
            item=find(day['tasks'],args['id']); item.update(time=args.get('time',''),period=args.get('period','')); result=item
        else: raise ValueError('未知操作')
        self.write(data,snapshot['revision']); return result

def empty_week(): return {'goals':[],'reminder':'','reflection':'','days':[{'tasks':[],'note':''} for _ in range(7)]}
def new_task(a):
    text=a['text'].strip()
    if not text or len(text)>300: raise ValueError('任务内容需为 1–300 字')
    return {'id':str(uuid.uuid4()),'text':text,'done':False,'sticker':a.get('sticker','auto')}
def find(tasks,id):
    t=next((t for t in tasks if t['id']==id),None)
    if not t: raise ValueError('找不到指定任务，请先读取列表获取 ID')
    return t

def progress(g,w):
    total=g.get('target') if g.get('measure')=='quantity' else g.get('actionTarget')
    done=sum(t.get('actualAmount',t.get('amount',1) if g.get('measure')=='quantity' else t.get('stepAmount',1)) for day in w['days'] for t in day['tasks'] if t.get('goal')==g['id'] and t['done'])
    value=1 if g.get('manualComplete') else min(1,done/total) if total else None
    return {'id':g['id'],'text':g['text'],'actual':done,'total':total,'unit':g.get('unit','步'),'percent':round(100*value) if value is not None else None,'manualComplete':g.get('manualComplete',False)}
