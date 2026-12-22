#!/usr/bin/env python3
"""按正文指纹回查本机稿、审核与评价。不读助手的聊天，不写索引。"""
from __future__ import annotations
from collections import defaultdict
from datetime import datetime, timezone
import argparse, hashlib, json, math, re, sys
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from video_paths import LOCAL, safe_output, gate_dir
from rule_stats import load_outcomes

def sha(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()

def digests(text):
    # 两个格式检查器对 BOM 和首尾换行的处理不同。只认各自原文，不做模糊相似匹配。
    old='\n'.join(text.splitlines())
    rows=text.removeprefix('\ufeff').splitlines()
    while rows and not rows[0].strip(): rows.pop(0)
    while rows and not rows[-1].strip(): rows.pop()
    return {sha(old),sha('\n'.join(rows)),sha(text)}

def walk(base):
    if base.is_symlink():
        raise ValueError("本机记录不能通过链接读取")
    root=safe_output(base)
    folders=[root/'稿件',gate_dir() if root==LOCAL else root/'检查']
    if not root.is_dir() and not folders[1].is_dir():
        return [],[],0
    if any(p.is_symlink()for p in folders) or (folders[1]/'outcomes.jsonl').is_symlink():
        raise ValueError("本机记录中存在外部链接，先核原件")
    known=defaultdict(set)
    bad=[]
    for p in [*root.glob('*.txt'),*folders[0].rglob('*.txt'),*folders[0].rglob('*.md')]:
        if p.is_symlink() or not p.resolve().is_relative_to(root) or not p.is_file():
            bad.append(str(p.relative_to(root)))
            continue
        try:
            for key in digests(p.read_text(encoding='utf-8')):
                known[key].add(p.relative_to(root).as_posix())
        except (OSError,UnicodeError):
            bad.append(str(p.relative_to(root)))
    # 局部交付同时保留合回原稿，便于换助手用整稿指纹回查。
    tasks=root/"任务"
    if tasks.is_dir() and not tasks.is_symlink():
        for p in tasks.glob("*/合回.txt"):
            if p.parent.is_symlink() or p.is_symlink() or not p.resolve().is_relative_to(root):
                bad.append(str(p.relative_to(root)))
                continue
            try:
                for key in digests(p.read_text(encoding="utf-8")):
                    known[key].add(p.relative_to(root).as_posix())
            except (OSError,UnicodeError):
                bad.append(str(p.relative_to(root)))
    feedback,bad_lines=load_outcomes(folders[1])
    last={}
    for row in feedback:
        if not all(isinstance(row.get(k),str)and row[k].strip() for k in ('report','video','sha')):
            bad_lines+=1
            continue
        last[(row['report'],row['video'])]=row
    links=defaultdict(list)
    for (rep,video),v in last.items():
        links[rep].append((video,v['verdict'],v['sha']))
    grouped={}
    for path in sorted(folders[1].glob('*.json')):
        try:
            if path.is_symlink():raise ValueError("链接")
            obj=json.loads(path.read_text(encoding='utf-8-sig'))
            if not isinstance(obj,dict) or obj.get('workspace')!='aigc-video':
                raise ValueError("非本版凭据")
            out=obj.get('delivered_sha256')
            checked=obj.get('checked_sha256')
            if not out and not obj.get('ready'):out=checked
            if not all(isinstance(k,str) and re.fullmatch(r'[a-f0-9]{64}',k) for k in (out,checked)):
                raise ValueError("未能配对")
            ts=float(obj['created_at'])
            if not math.isfinite(ts):raise ValueError("时间无效")
            when=datetime.fromtimestamp(ts,timezone.utc).isoformat(timespec='seconds')
            fields=('package_id','platform','task','baseline_sha256')
            if not all(obj.get(k) is None or isinstance(obj[k],str)for k in fields):
                raise ValueError("字段无效")
            key=(out,checked,*(obj.get(k)for k in fields))
            g=grouped.setdefault(key,dict(交付=out,整稿=checked,原稿=obj.get('baseline_sha256'),
                包版本=obj.get('package_id'),平台=obj.get('platform'),任务=obj.get('task'),
                匹配稿=sorted(known[out]),匹配整稿=sorted(known[checked])if out!=checked else [],
                匹配原稿=sorted(known.get(obj.get('baseline_sha256'),[])),记录=[],最近核对UTC=when))
            replies=[]
            for video,verdict,short in links[path.name]:
                if short!=out[:8]:bad_lines+=1;continue
                replies.append([video,verdict])
            item=dict(报告=path.name,种类=obj.get('kind','校验'),通过=obj.get('ready')is True,时间=when,反馈=replies)
            g["记录"].append(item)
            g['最近核对UTC']=max(g['最近核对UTC'],when)
        except (KeyError,TypeError,OSError,ValueError,OverflowError):
            bad.append(str(path.relative_to(root)) if path.is_relative_to(root) else str(path))
    rows=sorted(grouped.values(),key=lambda x:x['最近核对UTC'],reverse=True)
    for g in rows:
        g['记录'].sort(key=lambda x:x['时间'],reverse=True)
    return rows,bad,bad_lines

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--match',action='append',help='按相对稿名、原稿、平台或成片名筛选。可重复，任一命中')
    p.add_argument('--sha',help='按交付或整稿指纹前缀筛选')
    p.add_argument('--page',type=int,default=1)
    p.add_argument('--size',type=int,default=8)
    p.add_argument('--detail',action='store_true',help='完整哈希和每份检查记录')
    a=p.parse_args()
    if a.page<1 or not 1<=a.size<=100:raise ValueError('页码从 1 开始，每页 1 到 100 组')
    rows,bad,malformed=walk(LOCAL)
    if a.sha:
        if not re.fullmatch(r'[0-9a-fA-F]{8,64}',a.sha):raise ValueError('指纹用 8 至 64 位十六进制')
        rows=[r for r in rows if any(r[k].startswith(a.sha.lower())for k in ('交付','整稿'))]
    if a.match:
        def hit(row):
            words=row['匹配稿']+row['匹配整稿']+row['匹配原稿']+[row['平台']or'']+[v for x in row['记录'] for v,w in x['反馈']]
            return any(term.casefold()in w.casefold() for term in a.match for w in words)
        rows=[r for r in rows if hit(r)]
    start=(a.page-1)*a.size
    print('仅列本包本机核过的文字。同文重复检查、同片多份报告不能计作独立样本。检查不证明交付、实投或采用。')
    if bad or malformed:print(f'未配对或损坏 {len(bad)} 份，评价异常 {malformed} 行，须查原件。',*bad[:3])
    print(f'共 {len(rows)} 组 · 第 {a.page}/{max(1,math.ceil(len(rows)/a.size))} 页')
    for g in rows[start:start+a.size]:
        if a.detail:
            print(json.dumps(g,ensure_ascii=False))
        else:
            names='、'.join(g['匹配稿'])or '未找到同文，须核原件'
            verdicts=list(dict.fromkeys(' '.join(z) for x in g['记录'] for z in x['反馈']))
            print('　'.join((g['最近核对UTC'],g['交付'][:12],names, g['平台']or'入口未记',
                  f"{len(g['记录'])}份检查", ' / '.join(verdicts)or '未附成片评价')))
    if start+a.size<len(rows):print('继续加 --page '+str(a.page+1))
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,KeyError,TypeError) as e:sys.exit('回查未完成　'+str(e))
