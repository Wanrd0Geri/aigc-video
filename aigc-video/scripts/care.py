#!/usr/bin/env python3
"""在便携技能包里维护同一份原文。只读体检、留底、差异、应用和回退。无安装、推送或远程写入。"""
from __future__ import annotations
import argparse, datetime, json, os, re, shutil, subprocess, sys, uuid
from pathlib import Path

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import health as h
from log_lesson import exclusive_lock
from video_paths import KIT, LOCAL, safe_output

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
def encode(data):
    return (json.dumps(data,indent=2,ensure_ascii=False)+"\n").encode()
def create(p,data):
    with p.open('xb') as f:f.write(encode(data))
def load(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))
def same_dir(root,part):
    p=(root/part)
    if p.is_symlink() or not p.resolve().is_relative_to(root.resolve()):
        raise ValueError("维护位置不安全 "+str(part))
    return p
def home():
    safe_output(LOCAL)
    if LOCAL.is_symlink():raise ValueError("本机记录不能是链接")
    return same_dir(LOCAL,"维护")
def work(name):
    if not re.fullmatch(r"[\w][\w.-]{0,63}", name) or name.endswith('.'):
        raise ValueError("用短的批次名，不能有目录分隔符")
    return same_dir(home(),name)
def replace(src,dst):
    # 同一文件系统内以完整文件替换。每个原件在工作区另有完整备份。
    dst.parent.mkdir(parents=True,exist_ok=True)
    temp=dst.with_name('.'+dst.name+'.'+uuid.uuid4().hex+'.pending')
    with src.open('rb') as s, temp.open('xb') as t:
        shutil.copyfileobj(s,t)
        t.flush()
        os.fsync(t.fileno())
    shutil.copymode(src,temp)
    os.replace(temp,dst)
def snapshot(src,dest,files):
    dest.mkdir(parents=True,exist_ok=False)
    for path in files:
        p=dest/path
        p.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(src/path,p)
    if h.index(dest)!=files:raise ValueError("复制时来源有变，保留现场重新核对")
def start(name):
    meta=h.compare_saved(KIT)
    job=work(name)
    job.mkdir(parents=False,exist_ok=False)
    snapshot(KIT,job/"before",meta["files"])
    snapshot(job/"before",job/"edit",meta["files"])
    create(job/"before"/h.MANIFEST,meta)
    create(job/"origin.json",dict(when=now(),root=str(KIT),base=meta['id'],tool="care"))
    return dict(base=meta["id"],edit=str(job/"edit"),backup=str(job/"before"))

def compare(left,right):
    a,b=h.index(left),h.index(right)
    names=h.delta(a,b)
    return dict(base=h.sig(a),candidate=h.sig(b),files=names,
                affected=h.impacts(left,right),
                sizes={p:[len((left/p).read_bytes())if p in a else None,
                          len((right/p).read_bytes())if p in b else None] for p in names})
def workspace(job,part):
    s=same_dir(job,part)
    if not s.is_dir():raise ValueError("缺少工作副本 "+part)
    return s
def preview(name):
    j=work(name)
    left,right=workspace(j,"before"),workspace(j,"edit")
    a=h.compare_saved(left)
    if load(j/"origin.json")['base']!=a["id"]:
        raise ValueError("工作底本和来源记录不一致")
    audit=h.audit(right)
    result=compare(left,right)
    prior,after=h.load_samples(left),h.load_samples(right)
    result["read_chars"]={k:[prior[k],after[k]]for k in prior if prior[k]!=after[k]}
    if audit["version"]!=result["candidate"]:
        raise ValueError("体检时工作副本变化")
    current=h.compare_saved(KIT)
    result.update(check=audit,live=current["id"],conflict=current["id"]!=a["id"])
    return result

def transfer(root, from_dir, to_dir, old, new, tag):
    """在锁内换动过的文件。中途失败时按原件回滚，变更记录在包外的本机记录区。"""
    if h.compare_saved(KIT)["id"]!=old["id"] or h.index(to_dir)!=new["files"]:
        raise ValueError("应用时版本变动，未换稿")
    changes=h.delta(old['files'],new['files'])
    if h.index(from_dir)!=old["files"]:
        raise ValueError("回退依据已变动")
    journal=root/(tag+"-"+uuid.uuid4().hex[:10])
    journal.mkdir(exist_ok=False)
    create(journal/"old.json",old)
    create(journal/"new.json",new)
    written=[]
    try:
        for path in changes:
            dst=same_dir(KIT,path)
            prior=old["files"].get(path)
            if (prior is None and dst.exists()) or (prior and
                 (not dst.is_file() or h.sig(dst.read_bytes().replace(b'\r\n',b'\n'))!=prior)):
                raise ValueError("更新期间有人改动 "+path)
            if path in new['files']:
                replace(to_dir/path,dst)
            else:
                backup=journal/"收回"/path
                backup.parent.mkdir(parents=True,exist_ok=True)
                os.replace(dst,backup)
            written.append(path)
        if h.index(KIT)!=new['files']:
            raise ValueError("更新后与目标内容不符")
        replace(journal/"new.json",KIT/h.MANIFEST)
        h.compare_saved(KIT)
        create(journal/"done.json",dict(time=now(),files=changes))
    except BaseException:
        for path in reversed(written):
            target=KIT/path
            current_digest=h.sig(target.read_bytes().replace(b'\r\n',b'\n')) if target.is_file() else None
            if current_digest!=new['files'].get(path):
                create(journal/"conflict.json",dict(time=now(),path=path))
                raise RuntimeError(f"检测到另一进程同时修改，停止覆盖，核对 {journal}")
            if path in old['files']:
                replace(from_dir/path,target)
            elif target.exists():
                backup=journal/"新增备份"/path
                backup.parent.mkdir(parents=True,exist_ok=True)
                os.replace(target,backup)
        replace(journal/"old.json",KIT/h.MANIFEST)
        create(journal/"reverted.json",dict(time=now()))
        raise
    return journal

def apply(name,expect,reason,evidence):
    job=work(name)
    old=h.compare_saved(KIT)
    info=preview(name)
    if info["conflict"]:raise ValueError("另一位维护者先更新了同一份包，按新版本重取差异")
    if not info['files']:raise ValueError("没有改动")
    if expect!=info['candidate']:raise ValueError("与刚查过的候选版不同，请重新看差异")
    edit=job/'edit'
    files=h.index(edit)
    if h.sig(files)!=expect:raise ValueError("工作副本有新变化")
    if set(old['files'])-set(files):
        raise ValueError("检测到整文件消失。撤回条目请保留文件和来源，整文件迁移另核调用者")
    if not reason.strip() or not evidence.strip():
        raise ValueError("写清此次依据和实际验证范围")
    new=dict(format="aigc-video/2",version=h.version_label(edit),id=expect,parent=old["id"],files=files,when=now())
    target=job/"applied"
    snapshot(edit,target,files)
    create(target/h.MANIFEST,new)
    create(job/"evidence.json",dict(when=now(),why=reason,test=evidence,change=info))
    journal=transfer(job,job/"before",target,old,new,"应用")
    return dict(changed=info["files"],id=new["id"],evidence=str(job/"evidence.json"),journal=str(journal))
def undo(name):
    job=work(name)
    old=h.compare_saved(workspace(job,"before"))
    applied=h.compare_saved(workspace(job,"applied"))
    current=h.compare_saved(KIT)
    if current!=applied or current.get("parent")!=old["id"]:
        raise ValueError("当前不是该批改完的版本，不能覆盖后续修改。改用一次反向修订")
    h.audit(job/"before")
    journal=transfer(job,job/'applied',job/'before',current,old,'撤回')
    return dict(restored=old["id"],journal=str(journal))

def command(a):
    if a.cmd=="status":
        live=h.compare_saved(KIT)
        return dict(id=live["id"],previous=live.get("parent"),applied=live.get("when"))
    if a.cmd=="check" and not a.id:
        h.compare_saved(KIT)
        return h.audit(KIT)
    if a.cmd=="check":
        return preview(a.id)
    if a.cmd=="diff":
        peer=a.other.expanduser().resolve()
        result=compare(KIT,peer)
        for k,p in (("local",KIT),("other",peer)):
            try:result[k]="与清单一致 "+h.compare_saved(p)["id"][:12]
            except (OSError,ValueError) as e:result[k]=str(e)
        return result
    storage=home()
    storage.mkdir(parents=True,exist_ok=True)
    with same_dir(storage,"maintenance.lock").open("a+b")as stream, exclusive_lock(stream):
        if a.cmd=="begin":return start(a.id)
        if a.cmd=="apply":return apply(a.id,a.expect,a.reason,a.test)
        if a.cmd=="undo":return undo(a.id)
    raise ValueError("未知操作")
def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='cmd',required=True)
    sub.add_parser('status')
    sub.add_parser('diff').add_argument('--other',type=Path,required=True)
    for key in ('begin','check','apply','undo'):
        item=sub.add_parser(key)
        item.add_argument('--id',required=key!='check')
        if key=='apply':
            for t in ['expect','reason','test']:item.add_argument('--'+t,required=True)
    obj=command(p.parse_args())
    print(json.dumps(obj,ensure_ascii=False,indent=2))
if __name__=='__main__':
    try:main()
    except (ValueError,OSError,KeyError,TypeError,RuntimeError,SyntaxError,subprocess.SubprocessError)as e:
        sys.exit("维护未完成　"+str(e))