"""两入口共用的离线体检。只读，按标题查整段，显示一次改动牵连的主题。"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from video_paths import KIT
import read
import sourcebook as book

NAMES=("aigc-video","aigc-video-review")
MANIFEST="版本.json"
START="从这里开始.md"
def stable_json(obj):
    return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=False)
def sig(data):
    if not isinstance(data,bytes):
        data=(data if isinstance(data,str) else stable_json(data)).encode("utf-8")
    return hashlib.sha256(data).hexdigest()
def index(root):
    root=Path(root)
    entry=root/START
    if entry.is_symlink() or not entry.is_file():
        raise ValueError("缺少本包总入口 "+START)
    files={START:sig(entry.read_bytes().replace(b'\r\n',b'\n'))}
    seen=set()
    for name in NAMES:
        base=root/name
        if not base.is_dir() or base.is_symlink() or base.resolve().parent!=root.resolve():
            raise ValueError("缺少同包入口或指向了别处 "+name)
        for item in sorted(base.rglob('*')):
            rel=item.relative_to(root)
            if item.is_symlink():
                raise ValueError("技能源码里不能混入软链 "+str(rel))
            if any(q in ('.git','__pycache__')for q in rel.parts) or item.name=='.DS_Store' or item.suffix in ('.lock','.pyc'):
                continue
            if item.is_dir():
                continue
            if not item.is_file() or item.suffix not in ('.md','.py','.json','.yaml','.sh'):
                raise ValueError("另存媒体、记录与其他项目资产 "+str(rel))
            key=unicodedata.normalize('NFC',rel.as_posix())
            if key.casefold() in seen:
                raise ValueError("另一台电脑上可能撞名 "+key)
            seen.add(key.casefold())
            # SHA 统一换行，允许不同系统检出。改稿数据的字节保护另算。
            files[key]=sig(item.read_bytes().replace(b'\r\n',b'\n'))
    return files

def identity(root):
    return sig(index(root))

def manifest(base):
    path=Path(base)/MANIFEST
    if path.is_symlink() or not path.is_file():
        raise ValueError("未找到同包版本清单，先核对来源")
    obj=json.loads(path.read_text(encoding="utf-8-sig"))
    if obj.get("format")!="aigc-video/2" or obj.get("id")!=sig(obj.get("files")):
        raise ValueError("版本清单自身不一致")
    return obj

def delta(a,b):
    return sorted(k for k in set(a)|set(b) if a.get(k)!=b.get(k))

def version_label(root):
    log=(Path(root)/NAMES[0]/'CHANGELOG.md').read_text(encoding='utf-8-sig')
    heading=next((row for row in log.splitlines() if row.startswith('## v')),None)
    if not heading:
        raise ValueError('变更记录缺少版本号')
    return heading.split()[1]

def compare_saved(root):
    meta=manifest(root)
    files=index(root)
    changed=delta(meta['files'],files)
    if changed:
        raise ValueError("与版本记录不同，保留两边先做差异核对　"+"、".join(changed[:10])+
                         "。先备份当前整包，运行 scripts/care.py diff --other 同版完好包目录。"
                         "对照原批次 before 与 applied，把需要的增量移到完好副本的 edit，勿覆盖原件或重签清单。")
    if 'version' in meta and meta['version']!=version_label(root):
        raise ValueError('清单版本号与变更记录不一致')
    return meta

def check_links(root):
    root=Path(root).resolve()
    groups=[[root/START]]+[(root/name).rglob("*.md")for name in NAMES]
    for group in groups:
        for path in group:
            txt=path.read_text(encoding="utf-8")
            for ref in re.findall(r'\[[^\]\n]*\]\(([^)\n]+)\)',txt):
                if '://' in ref:continue
                target,_,anchor=ref.partition('#')
                dest=(path.parent/target).resolve() if target else path
                if not dest.is_relative_to(root) or not dest.is_file():
                    raise ValueError(f"{path.name} 的相对链接失效 {ref}")
                if anchor and dest.suffix=='.md':
                    titles=[sec.title for sec in book.parse(dest.read_text(encoding='utf-8'))]
                    def simplify(t):return re.sub(r'[^\w\u4e00-\u9fff]','',t.casefold())
                    if not any(simplify(t)==simplify(anchor)for t in titles):
                        raise ValueError(f"{path.name} 的标题引用待核 {ref}")

def check_names(root):
    for n in NAMES:
        text=(root/n/'SKILL.md').read_text(encoding='utf-8')
        chunks=text.split('---',2)
        if len(chunks)!=3 or chunks[0].strip():
            raise ValueError("缺少入口说明 "+n)
        header=chunks[1]
        if f'name: {n}\n' not in header or not re.search(r'(?m)^description: .+',header):
            raise ValueError("入口名或触发描述有误 "+n)
        ui=(root/n/'agents/openai.yaml').read_text(encoding='utf-8')
        if not re.search(r'\$'+re.escape(n)+r'(?![-a-z])',ui):
            raise ValueError("界面指错入口 "+n)
        # 两个入口均允许自动选用。宿主专属的手动开关不进入公共头部。
        if (root/NAMES[0]/"scripts"/"video.py").is_file():
            manual = re.search(r"(?m)^disable-model-invocation: *(true|false) *$",header)
            auto = re.search(r"(?m)^ +allow_implicit_invocation: *(true|false) *$",ui)
            if manual or not auto or auto[1]!="true":
                raise ValueError("两个助手的调用方式不一致 "+n)

def anchors(root):
    refs=Path(root)/NAMES[0]/'references'
    methods=read.methods(refs)
    samples=read.parts('examples',refs)
    if set(samples)-set(methods):
        raise ValueError("例子没有对应主题 "+str(set(samples)-set(methods)))
    found={}
    # 老包的首词只是普通线索。回退、跨机比较时不能把新短名的要求倒套在老包上。
    direct = (refs.parent/"scripts"/"draft_focus.py").is_file()
    shortcuts = {alias.casefold() for m in methods.values() for alias in (m.title,*m.aliases)}
    for name,record in methods.items():
        found[name]={'method':sig(record.body),'keys':sig([record.keys,record.aliases,record.paired]),'why':sig(record.why)}
        if record.tips:
            found[name]["条件补充"]=sig(record.tips)
            for groups,tip in record.tips:
                if direct:
                    label=read.tip_name(groups)
                    if label.casefold() in shortcuts or read.resolve(label,methods)!=[name]:
                        raise ValueError("补充短名重复或与其他入口冲突　"+label)
                    shortcuts.add(label.casefold())
                    if tip not in read.selected([label],root=refs):
                        raise ValueError("点名未能取出提示原句　"+label)
                for rid in read.tip_ids(tip):
                    # 受影响的用法与来处一起复核。归档、缺行、重复编号均不能静默带入。
                    source=book.row_id("lessons/seedance-2.5.md",rid,refs)
                    lookup=book.row_id("lessons/index.md",rid,refs)
                    if "lessons/seedance-2.5.md" not in read.find_lesson(rid,refs):
                        raise ValueError(name+" 的经验已不在现用主库 "+rid)
                    found[name][rid]=sig([source.body,lookup.body])
        if name in samples:
            found[name]["examples"]=sig(samples[name].body)
        for query in record.sources:
            resolved=book.sections([query],refs)
            if '〕\n' not in resolved:
                raise ValueError("章节不是完整内容 "+query)
            found[name][query]=sig(resolved.split('〕\n',1)[1])
    for name in ('work','platforms','delivery','maintenance','evidence'):
        read.parts(name,refs)
    for job in read.JOBS:
        read.task_sections(job,None,refs)
    for group,titles in {"platforms":("通用","审核"),"delivery":("检查","交稿","严格审","旧格式"),
                         "work":("取例与查词",),"maintenance":("实际改一次","回退和换机","看片记录"),"cases/my-cases":("索引",),"cases/official-cases":("索引",)}.items():
        for title in titles:
            book.section(group+".md",title,refs)
    return found

def impacts(left,right):
    a,b=anchors(left),anchors(right)
    return {q:delta(a.get(q,{}),b.get(q,{})) for q in delta(a,b)}

def lint(root):
    r=Path(root)/NAMES[0]/'references'
    scripts=Path(__file__).resolve().parent
    tasks=[['lint_lessons.py','--file',r/'lessons/seedance-2.5.md'],
           ['lint_cases.py','--file',r/'cases/my-cases.md','--lessons',r/'lessons/seedance-2.5.md'],
           ['lint_lexicon.py','--dir',r/'lexicon']]
    for args in tasks:
        p=subprocess.run([sys.executable,'-B','-X','utf8',str(scripts/args[0]),*map(str,args[1:])],
                         stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding='utf-8',errors='replace',timeout=35)
        if p.returncode:
            raise ValueError(args[0]+"　"+(p.stdout+p.stderr).strip()[:680])

def audit(root=KIT):
    root=Path(root)
    files=index(root)
    check_names(root)
    check_links(root)
    items=anchors(root)
    for path in files:
        p=root/path
        if p.suffix=='.py':
            compile(p.read_bytes(),path,'exec')
        if p.suffix=='.json':
            json.loads(p.read_text(encoding='utf-8-sig'))
    lint(root)
    return dict(version=sig(files),entries={k:len((root/k/'SKILL.md').read_text(encoding='utf-8'))for k in NAMES},
                files=len(files),topics=len(items),references=sum(sum(':'in t for t in v)for v in items.values()))

def load_samples(base):
    """同一批普通请求在改前改后的入口、方法阅读量。只提示，不设长度线。"""
    home=Path(base)/NAMES[0]
    root=home/'references'
    readings={"总入口":len((Path(base)/START).read_text(encoding='utf-8')),
              "创作入口":len((home/'SKILL.md').read_text(encoding='utf-8')),
              "看片入口":len((Path(base)/NAMES[1]/'SKILL.md').read_text(encoding='utf-8'))}
    for title,job,goal in (("只替一词","替字","只替一词"),("对白","新稿","后景的人听到台词时仍在擦杯"),
            ("打戏","改稿","两人连续交手，拍开对方手腕，掌心金光熄灭"),
            ("分镜","分镜","先看远处的巨大轮廓，再切到厨房里的反应"),
            ("气氛","设计","雨中空镜的光线和材质"),("只总结","总结","")):
        parts=read.task_sections(job,None,root,managed=(home/"scripts/video.py").is_file())
        if goal and job!="替字":
            parts.append(read.selected([], goal, root=root, show_choices=(home/"scripts/video.py").is_file()))
        readings[title]=len("\n\n".join(parts))
    return readings
