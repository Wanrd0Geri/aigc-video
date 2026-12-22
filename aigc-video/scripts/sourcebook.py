"""按稳定标题、整条编号或完整表行取资料，无需扫描全文给写手。"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import functools, re, hashlib, sys
ROOT=Path(__file__).resolve().parent.parent
REFERENCES=ROOT/"references"
class Lookup(ValueError):pass
@dataclass(frozen=True)
class Section:
    title:str
    start:int
    end:int
    level:int
    body:str

def digest(t):return hashlib.sha256(t if isinstance(t,bytes)else t.encode()).hexdigest()
def parse(content):
    rows=content.splitlines();markers=[];fence=""
    for j,row in enumerate(rows):
        m=re.match(r"^ {0,3}([`~]{3,})",row)
        if m and len(set(m[1]))==1:
            if fence:
                if m[1].startswith(fence)and not row[m.end():].strip():fence=""
            else:fence=m[1]
            continue
        if fence:continue
        m=re.match(r"^(#{1,6})\s+(.+?)\s*$",row)
        if m:markers.append((m[2],j,len(m[1])))
    for i,(title,j,n)in enumerate(markers):
        stop=next((s for t,s,d in markers[i+1:]if d<=n),len(rows))
        yield Section(title,j+1,stop,n,"\n".join(rows[j:stop]).rstrip())

def match(sections,key):
    allsec=list(sections)
    t=key.strip().lstrip('# ').casefold()
    if not t:raise Lookup("须指定章节")
    exact=[s for s in allsec if s.title.casefold()==t]
    if exact:opts=exact
    elif re.fullmatch(r"\d+(?:\.\d+)*",t):
        opts=[s for s in allsec if re.match(re.escape(t)+r"(?=\s|[：、]|$)",s.title)]
    else:
        q=t.rstrip("（(:： ")
        if len(q)<2 or not any(ch.isalpha() for ch in q):raise Lookup("需完整节号或开头词")
        opts=[s for s in allsec if re.match(re.escape(q)+r"(?=\s|[（(:：、]|$)",s.title.casefold())]
    if len(opts)!=1:raise Lookup(f"“{key}”匹配 {len(opts)} 处。按目录核实")
    return opts[0]

def getfile(name,root=REFERENCES):
    path=(Path(root)/name).resolve()
    if not path.is_relative_to(Path(root).resolve()) or path.suffix!='.md' or not path.is_file():
        raise Lookup("查不到此资料 "+name)
    return path

def section(filename,query,root=REFERENCES):
    raw=getfile(filename,root).read_text(encoding='utf-8')
    return match(parse(raw),query)

def row_id(filename,key,root=REFERENCES):
    raw=getfile(filename,root).read_text(encoding='utf-8')
    hits=[(n,t)for n,t in enumerate(raw.splitlines(),1) if re.match(r"^\s*\|?\s*"+re.escape(key)+r"\s*\|",t)]
    if len(hits)!=1:raise Lookup(f"{key} 的表格原行有 {len(hits)} 处，请核对来源")
    j,body=hits[0]
    return Section(key,j,j,0,body)

def numbered(filename,n,root=REFERENCES):
    raw=getfile(filename,root).read_text(encoding='utf-8')
    rows=raw.splitlines()
    pat=r"^"+re.escape(str(n))+r"\.\s+"
    ids=[i for i,t in enumerate(rows)if re.match(pat,t)]
    if len(ids)!=1:raise Lookup(f"第 {n} 条有 {len(ids)} 处，请核对原文件")
    i=ids[0];stop=next((j for j in range(i+1,len(rows)) if re.match(r'^(?:\d+\.\s|##\s)',rows[j])),len(rows))
    return Section(str(n),i+1,stop,0,"\n".join(rows[i:stop]).strip())

def source_note(name,sec):
    return f"〔{name} · {sec.start}–{sec.end} · {digest(sec.body)[:10]}〕\n"+sec.body

def sections(requests,root=REFERENCES):
    found=[];seen=set()
    for item in requests:
        if ':'not in item:raise Lookup("用 文件:章节，如 craft/staging:5")
        filename,key=item.split(':',1)
        if not filename.endswith('.md'):filename+='.md'
        if not key or key=='?':
            raw=getfile(filename,root).read_text(encoding='utf-8')
            found.append(f"〔{filename}〕\n"+'\n'.join(x.title for x in parse(raw)if x.level<=3))
            continue
        if key.startswith('#'):sec=numbered(filename,key[1:],root)
        elif key.startswith('='):sec=row_id(filename,key[1:],root)
        else:sec=section(filename,key,root)
        if (filename,sec.start) in seen:continue
        seen.add((filename,sec.start))
        found.append(source_note(filename,sec))
    return '\n\n'.join(found)

def words(query,root=REFERENCES,pack='term'):
    """只返回相关表行，完整保留置信度、例外和关联编号。"""
    qs=[x.strip().casefold()for x in re.split(r'[|｜]',query)if x.strip()]
    if not qs:raise Lookup("要查哪个词或经验？")
    files=sorted((root/'lexicon').glob('*-terms.md'))if pack=='term'else [root/'lessons'/'index.md']
    scores=[]
    for p in files:
        name=p.relative_to(root).as_posix()
        for i,line in enumerate(getfile(name,root).read_text(encoding='utf-8').splitlines(),1):
            if not (line.lstrip().startswith('|') or re.match(r'^L\d+\s*\|',line)):continue
            fields=[x.strip().casefold()for x in line.strip('| ').split('|')]
            hit=[q for q in qs if q in line.casefold()]
            if not hit:continue
            score=(any(q in fields[:2] for q in hit),sum(any(q in z for z in fields[:2])for q in hit),len(hit))
            scores.append((score,name,i,line))
    scores.sort(key=lambda r:r[0],reverse=True)
    return '\n'.join(f"〔{n} · {j}〕{l}"for _,n,j,l in scores) or "没找到对应词条。可换近义词或直接把观察写清楚。"
