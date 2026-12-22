#!/usr/bin/env python3
"""从完整镜头稿取局部，合回原件。只写新的副本。"""
from __future__ import annotations
import argparse, hashlib, json, re, sys
from dataclasses import dataclass
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from check_prompt import parse_asks
from video_paths import safe_output

def sha(data):
    return hashlib.sha256(data if isinstance(data,bytes) else data.encode("utf-8")).hexdigest()

def read_file(p):
    p=Path(p)
    if not p.is_file():raise ValueError(f"没有原件 {p}")
    return p.read_bytes()

def file_hash(path):
    """按块核素材，只把内容指纹带进一次取材，不把整段视频留在内存。"""
    digest = hashlib.sha256()
    with Path(path).open("rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def newfile(p,b):
    p=safe_output(p)
    p.parent.mkdir(exist_ok=True,parents=True)
    with p.open("xb") as f:f.write(b if isinstance(b,bytes)else b.encode("utf-8"))

def numbers(value):
    vals=set()
    for item in re.split("[,，、]",str(value)):
        m=re.fullmatch(r"\s*([0-9]{1,5})(?:\s*[-–—至]\s*([0-9]{1,5}))?\s*",item)
        if not m:raise ValueError("镜号写成 3 或 3,5-8")
        a=int(m[1]);b=int(m[2] or m[1])
        if a>b or b-a>9999:raise ValueError("镜号范围无效")
        q=set(range(a,b+1))
        if vals&q:raise ValueError("重复镜号")
        vals|=q
    return sorted(vals)

def spans(ns):
    ns=sorted(set(ns));items=[]
    while ns:
        a=b=ns.pop(0)
        while ns and ns[0]==b+1:b=ns.pop(0)
        items.append(str(a) if a==b else f"{a}-{b}")
    return ",".join(items) or "无"

# 只替换有明确边界的单行。读不出时改用全文核对，绝不凭段落顺序猜镜号。
# 旧稿省掉冒号时，仅认配对括号内写明单位的时间窗，标题原样保留。
_SPAN=r"[ \t]*\d+(?:\.\d+)?[ \t]*(?:秒|s)?[ \t]*[-~—–至][ \t]*\d+(?:\.\d+)?[ \t]*(?:秒|s)[ \t]*"
HEAD=re.compile(r"^(?P<head>[ \t]*(?:镜头[ \t]*|第[ \t]*)(?P<num>\d{1,5})(?:[ \t]*镜)?[ \t]*"
                r"(?:(?:（[^）\n]*）|\([^\)\n]*\)|【[^】\n]*】)?[ \t]*[：:]"
                rf"|（{_SPAN}）|\({_SPAN}\)|【{_SPAN}】))(?P<body>.*)$")
AMBIG=re.compile(r"^\s*(?:镜头\s*[一二三四五六七八九十百\d]|第\s*[一二三四五六七八九十百\d]+\s*镜|(?:Shot|SHOT)\s*\d|【镜头\s*\d)")
from platform_rules import BRACES as VOICE, voice_pair
def lines(data):
    raw=data.decode("utf-8-sig").splitlines(keepends=True)
    shots={};heads={}
    for i,line in enumerate(raw):
        s=line.rstrip("\r\n");m=HEAD.fullmatch(s)
        if not m:
            if AMBIG.match(s):raise ValueError(f"第 {i+1} 行镜头边界不明确，取全稿核对")
            continue
        n=int(m["num"])
        if n in shots:raise ValueError(f"镜号 {n} 重复，先辨明是哪一段")
        if shots and n<max(shots):raise ValueError("镜号倒序，先按原段落核整稿")
        if not m["body"].strip():raise ValueError(f"镜头 {n} 不是单行正文，改用全文")
        shots[n]=i;heads[n]=m['head']
    if not shots:raise ValueError("没认出单行镜头标题，改用全文")
    return raw,shots,heads

def sidecar(parent,asks):
    if asks:return Path(asks)
    p=Path(parent).with_name("asks.txt")
    return p if p.is_file() else None

@dataclass
class Scene:
    parent:Path
    edit:list
    scope:list
    raw:list
    shots:dict
    headers:dict
    active:list
    body:bytes
    notes:list
    key:str
    asks:Path|None
    aux:dict

    def full(self):return self.body.decode("utf-8-sig")
    def partial(self,extra=(),compact=False):
        shown=set(self.scope).union(extra)
        num={i:n for n,i in self.shots.items()}
        first=min(num)
        bits=[];skip=[]
        for i,ln in enumerate(self.raw):
            s=ln.rstrip('\n\r')
            if i in num and num[i]not in shown:skip.append(num[i]);continue
            # 只折叠第一镜前的共用设定。镜间未编号的说明可能是表演或转场的一部分。
            if not s.strip() or (compact and i<first):continue
            if skip:
                bits.append(f"〔未展开镜头 {spans(skip)}，未获准改动〕");skip=[]
            bits.append(s)
        if skip:bits.append(f"〔未展开镜头 {spans(skip)}，未获准改动〕")
        return '\n'.join(bits)
    def more(self,selection,limited=True):
        ids=numbers(selection)
        missing=set(ids)-set(self.shots)
        if missing:raise ValueError("镜号不在父稿 "+spans(missing))
        scope=f"只准改 {spans(self.edit)}，" if limited else ""
        heading=f"同一父稿补看 {spans(ids)}，{scope}其余授权与原要求不变。"
        return "\n".join([heading,*[self.raw[self.shots[n]].rstrip("\r\n") for n in ids]])
    def fixed(self):
        changed={self.shots[n] for n in self.edit}
        return ''.join(v for i,v in enumerate(self.raw)if i not in changed)
    def fragile(self):
        rest=self.fixed()
        return {row['id']:[g for g in row['groups'] if not any(term in rest for term in g)]for row in self.active
                if any(not any(term in rest for term in group)for group in row['groups'])}
    def context(self,full=False,with_key=True,*,extra=(),repeat=None):
        compact = repeat is not None and not full
        rows=[f"原件 {self.parent.name}  全部 {spans(self.shots)}  只改 {spans(self.edit)}"]
        if with_key:rows.append("原件与授权指纹 "+self.key)
        rows.append(self.full().strip() if full else self.partial(extra,compact))
        if self.active:
            alert=self.fragile()
            if compact:
                rows.append(f"有效要求 {len(self.active)} 条，重列所指及可能失去落点的原话，交稿仍查全部。")
            else:
                rows.append(f"有效要求 {len(self.active)} 条。各条保留原话，括号内是改动区外找不到的落点词组，交稿仍查全部。")
            for x in self.active:
                if compact and x["id"] not in repeat and x["id"] not in alert:continue
                hint='；'.join('|'.join(g)for g in alert.get(x['id'],[]))
                rows.append(f"{x['id']} {x['quote']}"+(f"〔{hint}〕"if hint else ""))
        elif self.asks is None:rows.append("未带制作清单，核对历史要求是否另存。")
        rows.extend(self.notes)
        if compact:
            return "\n".join(rows)
        for key,(path,b) in self.aux.items():
            if key=='avoid':rows.append("停用词原件\n"+b.decode('utf-8-sig').strip())
            if key.startswith('note'):rows.append("补件 "+path.name+"\n"+b.decode('utf-8-sig').strip())
            if key.startswith('asset'):rows.append("素材 "+key[5:]+" "+path.name+" "+b[:16]+"，另看原件。")
        return "\n".join(rows)
    def merge(self,patch,token,allow_voice=False,*,target=None,previous=None):
        if self.key!=token:raise ValueError("父稿、清单、补件、素材或授权范围已变化，重新取稿")
        patch=patch.decode('utf-8-sig')if isinstance(patch,bytes)else patch
        seq=[row for row in patch.splitlines()if row.strip()]
        tmp={};out=self.raw[:]
        for line in seq:
            m=HEAD.fullmatch(line)
            if not m or not m['body'].strip():raise ValueError("只交完整镜头行，去掉说明、标记和空镜头")
            n=int(m['num'])
            if n in tmp or n not in self.edit:raise ValueError(f"镜头 {n} 重复或越权")
            if m['head']!=self.headers[n]:raise ValueError(f"镜头 {n} 更改了标题或时窗，若获授权，另按整稿改结构")
            i=self.shots[n];prev=self.raw[i];old=prev.rstrip('\r\n')
            if re.search(r'[{}]',VOICE.sub('',line)) or any(not s.strip()for s in VOICE.findall(line)):
                raise ValueError(f"镜头 {n} 花括号未配对或为空")
            if not allow_voice:
                a,b=voice_pair(old,line,previous or target,target)
                if a!=b:
                    raise ValueError(f"镜头 {n} 独立引语的原话、标点、次序或次数变化，先核授权")
            out[i]=line+prev[len(old):];tmp[n]=line
        if list(tmp)!=self.edit:raise ValueError(f"要按原顺序交齐镜头 {spans(self.edit)}")
        # 保留原始 BOM、混合换行、空行和尾换行。
        b=(b'\xef\xbb\xbf' if self.body.startswith(b'\xef\xbb\xbf')else b'')+''.join(out).encode()
        nr,ns,nh=lines(b)
        if ns!=self.shots or nh!=self.headers or len(nr)!=len(self.raw):raise ValueError("镜头边界发生变化")
        touched={self.shots[n]for n in self.edit}
        if any(nr[i]!=s for i,s in enumerate(self.raw)if i not in touched):raise ValueError("非授权行有变化")
        return b

def take(parent,shots,also=None,asks=None,notes=(),assets=(),avoid=None):
    parent=Path(parent);body=read_file(parent)
    raw,lookup,heads=lines(body);edit=numbers(shots)
    extra=numbers(also) if also else []
    choose=set(edit+extra);alln=list(lookup)
    if not choose.issubset(lookup):raise ValueError("镜号不在父稿 "+spans(choose-set(lookup)))
    # 每个改动都含前后镜和下一镜的接手。共享头尾和有效历史不按关键词删。
    for n in edit:
        p=alln.index(n)
        choose.update(alln[max(0,p-1):p+3])
    scope=sorted(choose);active=[];info=[];aux={};asks=sidecar(parent,asks)
    if asks:
        b=read_file(asks)
        rows,errors=parse_asks(asks)
        if errors:raise ValueError('\n'.join(errors))
        if any(not any(g)for r in rows if r['active'] for g in r['groups']):raise ValueError("清单含空落点")
        if read_file(asks)!=b:raise ValueError("读取期间清单变化")
        aux['asks']=(asks,b);active=[r for r in rows if r['active']]
        for ln in b.decode('utf-8-sig').splitlines():
            if ln.lstrip().startswith('#')and not re.match(r'^#\s*(?:父稿|起点|提交|最近提交)(?:\s|$)',ln.strip()):
                info.append(ln)
    if not avoid:
        f=(asks or parent).with_name('avoid.txt')
        if f.is_file():avoid=f
    if avoid:aux['avoid']=(Path(avoid),read_file(avoid))
    for group,paths in (('note',notes),('asset',assets)):
        for j,path in enumerate(paths or [],1):
            aux[group+str(j)]=(Path(path), file_hash(path) if group=="asset" else read_file(path))
    digests=[(k, value if k.startswith("asset") else sha(value)) for k, (_, value) in aux.items()]
    key=sha(json.dumps([sha(body), edit, scope, digests], sort_keys=True))
    return Scene(parent,edit,scope,raw,lookup,heads,active,body,info,key,asks,aux)

def current(title,items):
    valid=[p for p in items if p.get('unit')==title and p.get('status')=='采用']
    if len(valid)!=1:raise ValueError(f"{title} 有 {len(valid)} 个采用稿，核对原件或确认记录，不能凭文件名决定")
    entry=valid[0];src=Path(entry['path'])
    if sha(read_file(src))!=entry.get('sha256'):raise ValueError("所选原件与采用记录不符")
    return src

PAGE_BYTES = 12000


def chunk(text, limit=PAGE_BYTES):
    """每页是原文的连续切片。尽量按行分，超长行在完整字符后切，直接相连还原。"""
    if limit < 1:
        raise ValueError("分页大小应为正数")
    raw = text.encode()
    parts = []
    start = 0
    while start < len(raw):
        end = min(start + limit, len(raw))
        if end < len(raw):
            cut = raw.rfind(b"\n", start, end)
            if cut >= start:
                end = cut + 1
            else:
                while end > start and raw[end] & 0xc0 == 0x80:
                    end -= 1
                if end == start:
                    raise ValueError("一页放不下一个字符，请增大 --page-bytes")
        parts.append(raw[start:end].decode())
        start = end
    return parts or [""]


def coverage(part):
    """在页首列出本页可核的标题。宿主有可能只截中间，保留页尾。"""
    shots = [int(m['num']) for line in part.splitlines() if (m := HEAD.fullmatch(line))]
    asks = [int(n) for n in re.findall(r"(?m)^R(\d+)[ \t]", part)]
    return [f"{title} {spans(ids)}（{len(ids)}）" for title,ids in (("镜",shots),("要求 R",asks)) if ids]


def page(text, n, limit=PAGE_BYTES, *, expect=None, bind=False, footer=""):
    # 标记、交稿命令独立于正文页长。核对时属于同一包，只在末页显示，不截断命令。
    stamp = sha(text+"\n"+footer if footer else text)[:12]
    def key(number):
        return sha(f"{stamp}/{limit}/{number}")[:12]
    if (bind and n > 1 and not expect) or (expect and (n <= 1 or expect != key(n))):
        raise ValueError("页码、材料或分页大小不匹配。用紧邻上一页给的命令续取，缺页从第一页重取")
    parts = chunk(text, limit)
    if not 1 <= n <= len(parts):
        raise ValueError(f"页码应在 1–{len(parts)}")
    part = parts[n-1]
    head = f"第 {n}/{len(parts)} 页 · {stamp}\n"
    if len(parts)>1:
        hints = coverage(part)
        if n>1 and not parts[n-2].endswith("\n"):
            hints.insert(0,"接上页同一行")
        if n<len(parts) and not part.endswith("\n"):
            hints.append("本行下页继续")
        if hints:
            head = "〔"+" · ".join(hints)+"〕\n"+head
    tail = "本段结束"
    if n<len(parts):
        tail = f"尚有内容，保留原参数续取 --page {n+1}"
        if bind:
            tail += " --expect "+key(n+1)
    # 只在显示层去掉紧邻页尾的一个换行。跨页续行的提示不放进原文。
    end = "\n"+footer if footer and n==len(parts) else ""
    return head + part.removesuffix("\n") + end + "\n〔" + tail + "〕"

def parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('op',choices=['take','merge'])
    source=p.add_mutually_exclusive_group(required=True)
    source.add_argument('--parent',type=Path)
    source.add_argument('--ledger',type=Path,help="已确认的 JSON 清单，用 unit、status、path、sha256；相对路径以清单为准")
    p.add_argument('--unit');p.add_argument('--shots',required=True)
    p.add_argument('--also',help='额外连读的镜号，不改变授权')
    p.add_argument('--asks',type=Path);p.add_argument('--avoid',type=Path)
    p.add_argument('--note',action='append');p.add_argument('--asset',action='append')
    p.add_argument('--page',type=int,default=1);p.add_argument('--full',action='store_true')
    p.add_argument('--patch',type=Path);p.add_argument('--key')
    p.add_argument('--out',type=Path);p.add_argument('--voice-authorized',action='store_true',help='仅在已获准改动发声内容时使用')
    return p

def cli(argv=None):
    a=parser().parse_args(argv)
    if a.ledger:
        if not a.unit:raise ValueError("带清单时指明 --unit")
        items=json.loads(read_file(a.ledger))
        if not isinstance(items,list)or any(not isinstance(t,dict)for t in items):raise ValueError("清单应为记录数组")
        for item in items:
            if item.get('path'):item['path']=str(a.ledger.parent/item['path'])
        a.parent=current(a.unit,items)
    v=take(a.parent,a.shots,a.also,a.asks,a.note,a.asset,a.avoid)
    if a.op=='take':
        if a.patch or a.out:raise ValueError("读取不会写文件")
        if a.key and a.key!=v.key:raise ValueError("原件已换版")
        print(page(v.context(a.full),a.page))
    else:
        if not a.patch or not a.out or not a.key:raise ValueError("合稿需要 --key、--patch 和一个新文件 --out")
        b=v.merge(read_file(a.patch),a.key,a.voice_authorized)
        newfile(a.out,b)
        print(f"合稿 {a.out} · 已核镜号、标题和其余行 · {sha(b)[:16]} · 交付另做全文检查")
if __name__=='__main__':
    try:cli()
    except (OSError,ValueError,KeyError,TypeError) as e:sys.exit("取稿未完成　"+str(e))
