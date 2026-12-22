#!/usr/bin/env python3
"""独立的本机观察簿。只写本机，不被写稿自动读取。"""
from __future__ import annotations
import argparse, datetime, hashlib, json, re, sys
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from video_paths import LOCAL, safe_output, reserve_json
from log_lesson import exclusive_lock

DEFAULT=LOCAL/"观察"
WHO=("摄影指导","用户","官方","实测","推导","其他作者")
OPS=("记录","补证","修正","撤回","并入")
FIELDS=("topic","who","source","condition","finding","scope","model","op","ref")
def stamp(value):
    b=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    return hashlib.sha256(b).hexdigest()

def verify(item):
    if not isinstance(item,dict) or any(not isinstance(item.get(k),str) for k in FIELDS):
        raise ValueError("观察缺字段")
    if item['who'] not in WHO or item['op'] not in OPS:
        raise ValueError("来源或动作无效")
    if any(not item[k].strip() for k in FIELDS if k!='ref'):
        raise ValueError("条件、来源、适用范围与观察均需可读")
    if (item['op']=='记录')!= (not item['ref']):
        raise ValueError("补证、修正、撤回或并入需给原记录 --ref，初记不用")
    return {k:item[k].strip()for k in FIELDS}

def entries(folder):
    folder=safe_output(folder)
    records={}
    for p in sorted(folder.glob("*.json")):
        if p.is_symlink():
            raise ValueError("拒绝读取链接记录")
        obj=json.loads(p.read_text(encoding="utf-8-sig"))
        record=verify(obj)
        if stamp(record)[:20]!=p.stem or not obj.get('date'):
            raise ValueError(f"记录 {p.stem} 与原文不符，回到原始备份")
        records[p.stem]=obj
    for key,r in records.items():
        if r["ref"] and r["ref"] not in records:
            raise ValueError(f"{key} 缺原记录 {r['ref']}")
    return records

def append(payload,folder=DEFAULT):
    d=verify(payload)
    root=safe_output(folder)
    table=entries(root)
    ident=stamp(d)[:20]
    if ident in table:
        return ident,False
    if d['ref'] and d['ref'] not in table:
        raise ValueError("找不到被引用的原观察")
    if d['ref'] and d['op']!="补证" and any(q["ref"]==d['ref'] and q["op"]!="补证" for q in table.values()):
        raise ValueError("同一条已经有后续处置，注明接续的记录或先对照冲突")
    dest=root/(ident+".json")
    doc=dict(d,date=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'))
    try:
        reserve_json(dest,doc)
    except FileExistsError:
        if ident not in entries(root):raise
        return ident,False
    return ident,True

def history(table,topic=None):
    # 按完整关联链返回原话和修正，避免只查到一次正面记录。
    chosen={k for k,row in table.items()if not topic or topic.casefold() in row['topic'].casefold()}
    more=True
    while more:
        n=len(chosen)
        for k,r in table.items():
            if k in chosen and r['ref']:chosen.add(r['ref'])
            if r['ref'] in chosen:chosen.add(k)
        more=len(chosen)>n
    out=[]
    for k,row in sorted(table.items(),key=lambda t:t[1]['date']):
        if k not in chosen:continue
        newer=[q for q,v in table.items()if v['ref']==k and v['op']!="补证"]
        status="有冲突，核对后续" if len(newer)>1 else "已接续" if newer else "待核观察"
        if row['op']in('撤回','并入')and not newer:status=row['op']
        out.append(dict(id=k,state=status,next=newer,**row))
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='action',required=True)
    ls=sub.add_parser('list');ls.add_argument('--topic')
    add=sub.add_parser('add')
    for key in ('topic','source','condition','finding','scope'):
        add.add_argument('--'+key,required=True)
    add.add_argument('--who',choices=WHO,required=True)
    add.add_argument('--model',default="未核实")
    add.add_argument('--op',choices=OPS,default='记录')
    add.add_argument('--ref',default='')
    a=p.parse_args()
    if a.action=='list':
        for q in history(entries(DEFAULT),a.topic):
            print(json.dumps(q,ensure_ascii=False))
    else:
        if LOCAL.is_symlink() or DEFAULT.is_symlink():
            raise ValueError("观察目录不能在外部")
        root=safe_output(DEFAULT)
        root.mkdir(parents=True,exist_ok=True)
        guard=root/"notes.lock"
        if guard.is_symlink():raise ValueError("锁文件不能在外部")
        with guard.open("a+b")as stream, exclusive_lock(stream):
            ident,new=append(vars(a))
        print(("已留观察 " if new else "同一观察已在 ")+ident+"，不改变默认写法")
if __name__=='__main__':
    try:main()
    except (ValueError,OSError,TypeError)as e:sys.exit("观察处理未完成　"+str(e))