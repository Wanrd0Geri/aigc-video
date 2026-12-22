"""改稿时分清方法取材、原镜连读、实际变动。三者均不能授权改稿。"""
from __future__ import annotations

from collections import defaultdict
from difflib import SequenceMatcher
from os.path import commonprefix
import re

import shot_targets
from scene import HEAD, numbers, spans


# 只判断用户说的范围，不猜场面难度。交整稿和改整稿分开。
LIMIT = re.compile(r"(?:只|仅|就|单独|专门)(?:需要|想|要|是|能|允许)?"
                   r"(?:改|动|调|修|换|加|补|删|去|把|强化|优化|处理|加强|润色)"
                   r"|其[他余](?:的|部分)?(?:都|全)?(?:不动|不变|别动|照旧)")
REWRITE = re.compile(r"重[写做排构拍来]|重新(?:写|做|设计|安排)|从头")
WHOLE = re.compile(r"整[稿篇片场段体]|全[稿篇片文场段]|通篇|所有镜头")
EDIT = re.compile(r"(?:改|换|调|调整|改动|修|处理|修改|加强|优化|重拍)(?:一下|下)?\s*$")


def focused(request, selected, mentioned, negative_only):
    """没有明确缩小范围时合取全部依据。提到原镜可能只是要求保留。"""
    # “整段重写，只改表演”仍需理解整稿。“不要重写，只改一句”则按后者聚焦。
    for m in REWRITE.finditer(request):
        lead = request[max(0,m.start()-8):m.start()]
        if not re.search(r"(?:只|仅|别|不|不要|无需|避免)[^。！？；，,\n]{0,6}$",lead):
            return False
    if negative_only or LIMIT.search(request):
        return True
    if selected:  # 自行指定了原镜找方法。
        return True
    if not mentioned or WHOLE.search(request):
        return False
    request = shot_targets.labels(request)
    return any(EDIT.search(request[:m.start()]) for m in shot_targets.LABEL.finditer(request))


ECHO = re.compile(r"同一|相同|同样|照样|再次|又一次|重复|回敬|呼应|重现|复现|镜像|原样|如法炮制|学着|照着")


CAMERA = re.compile(r"(?:固定(?:机位|镜头)?|平视|正面|侧面|近景|远景|中景|全景|特写|正反打|一镜到底|慢动作|手持|升格|广角|长焦|大|小)+")


def earlier_action(pair, grouped, bodies):
    """旧稿无跨镜设计时，前段有清楚范围，后段明确复现，才把前段和复现的一镜联读。"""
    a,b = pair
    first = [ids for ids,why in grouped if a in ids]
    later = [(ids,why) for ids,why in grouped if b in ids]
    if len(first)!=1 or len(later)!=1:
        return set()
    start = first[0]
    end,why = later[0]
    if max(start)>=min(end) or not (start|end)<=bodies.keys():
        return set()
    if not re.search(r"回敬|呼应|重现|复现|镜像重复|如法炮制",why) or re.search(
            r"(?:不|别|避免|取消|无需|没有|并非|放弃)[^，。！？]{0,6}(?:回敬|呼应|重现|复现|镜像|重复|如法炮制)",why):
        return set()
    return start|{b}


def connections(view, request, goals, muted=(), *, recorded=False):
    """只找与获准镜直接相连的镜号。推断仅供读原文，不能传递授权或写进已定效果。"""
    edited = set(view.edit)
    bodies = {n: HEAD.fullmatch(view.raw[i].rstrip("\r\n"))["body"] for n,i in view.shots.items()}
    direct = shot_targets.mentioned(request)
    grouped = []
    for goal in goals:
        groups,why = shot_targets.scoped(goal)
        if not recorded and len(groups)==1:
            grouped.append((set(groups[0]),why))
        if len(groups)>1 and any(edited.intersection(ids) for ids in groups):
            direct.update(n for ids in groups for n in ids)
    echoes = {n for n,body in bodies.items() if ECHO.search(body)}
    phrases = defaultdict(dict)
    for n,body in bodies.items():
        refs = shot_targets.mentioned(body)
        if n in edited:
            direct.update(refs)
        if edited.intersection(refs):
            direct.add(n)
        # 只用恰好在两镜出现的片段。一个长句切出的多个重叠片段仍算一个线索。
        for i,word in enumerate(re.findall(r"\w{6,}",body.casefold())):
            if CAMERA.fullmatch(word):
                continue
            for j in range(len(word)-5):
                phrases[word[j:j+6]].setdefault(n,i)
    ignore = [set(numbers(v)) for v in muted]
    pairs = defaultdict(lambda: (set(),set()))
    candidates = set()
    for hits in phrases.values():
        if len(hits)!=2 or any(q.issuperset(hits) for q in ignore):
            continue
        a,b = sorted(hits)
        left,right = pairs[a,b]
        left.add(hits[a])
        right.add(hits[b])
    for pair,(left,right) in pairs.items():
        strong = min(len(left),len(right))>=2
        if edited.intersection(pair) and (echoes.intersection(pair) or strong):
            candidates.update(pair)
        if strong and grouped:
            earlier = earlier_action(pair,grouped,bodies)
            if edited.intersection(earlier):
                candidates.update(earlier)
    available = set(bodies)-edited
    return direct & available, (candidates & available)-direct


def changed_lines(before, after):
    """只配对号相同的镜头。整段重排时保留旧、新行号，不推断已经对上戏点。"""
    left,right = before.splitlines(),after.splitlines()

    def shot(line):
        match = HEAD.fullmatch(line)
        return int(match["num"]) if match else None

    for op,i,end,j,stop in SequenceMatcher(None,left,right,autojunk=False).get_opcodes():
        if op=="equal":
            continue
        if end-i==stop-j and all(shot(left[a])==shot(right[b]) for a,b in zip(range(i,end),range(j,stop))):
            for a,b in zip(range(i,end),range(j,stop)):
                yield shot(left[a]),a+1,b+1,left[a],right[b]
        else:
            for a in range(i,end):
                yield shot(left[a]),a+1,None,left[a],None
            for b in range(j,stop):
                yield shot(right[b]),None,b+1,None,right[b]


def excerpt(old, new):
    """找头尾共有部分之间的改动，带一句上下文。超长或几处同时改，另给完整逐行对照。"""
    a,b = old or "", new or ""
    left = len(commonprefix([a,b]))
    suffix = len(commonprefix([a[left:][::-1],b[left:][::-1]]))
    breaks = "。！？；，,!?;：:}"
    start = max(0,left-16,max((a.rfind(ch,0,left)+1 for ch in breaks),default=0))
    # 纯增删时留出前文作参照，别把空差异误读成整行没有。
    if suffix+left==min(len(a),len(b)):
        start = max(0,left-10)
    tail = next((i+1 for i,ch in enumerate(a[len(a)-suffix:]) if ch in breaks),suffix)
    end = suffix-min(tail,16)
    def one(line):
        if line is None:
            return "〔无此行〕",False
        value = line[start:len(line)-end]
        if len(value)>82:
            return value[:42]+"…"+value[-36:],True
        return value or "〔空〕",False
    x,short1 = one(old)
    y,short2 = one(new)
    return x+" → "+y,short1 or short2


def compare(before, after, attention=(), *, detail=False):
    changes = list(changed_lines(before, after))
    if not changes:
        return "与底稿正文相同。" if detail else {}
    if detail:
        rows = ["按实际行对照。原行在前，新行在后。重排另按戏点核。"]
        for _,i,j,x,y in changes:
            if i:
                rows.append(f"原 {i}　{x}")
            if j:
                rows.append(f"现 {j}　{y}")
        return "\n".join(rows)
    shots = {n for n,*_ in changes if n is not None}
    summary = ["镜 "+spans(shots)] if shots else []
    if any(n is None for n,*_ in changes):
        summary.append("镜头行外")
    priority = set(attention)
    changes.sort(key=lambda row: row[0] not in priority)
    preview,more = [],False
    for n,i,j,old,new in changes:
        label = "镜"+str(n) if n is not None else ("原行"+str(i) if i else "新行"+str(j))
        text,trimmed = excerpt(old,new)
        if preview and sum(map(len,preview))+len(text)>360:
            more = True
            break
        preview.append(label+"　"+text)
        more |= trimmed
    return dict(where="、".join(summary), preview=preview, more=more)


def shared_context(before, after, selected):
    """只提示仍留在镜外的旧写法。语义核查交给写手，提示不改变授权。"""
    if not selected:
        return
    wanted = set(numbers(selected))
    earlier, current, shared = {}, {}, []
    section = ""
    for text, shots in ((before,earlier),(after,current)):
        for line in text.splitlines():
            m = HEAD.fullmatch(line)
            if m:
                if int(m["num"]) in wanted:
                    shots[int(m["num"])] = m["body"]
            elif shots is earlier and line.strip():
                if re.fullmatch(r"\s*(?:【[^】]{1,50}】|#{1,5} .{1,50})\s*",line):
                    section = line.strip()
                else:
                    shared.append((section,line.strip()))
    for n,old in earlier.items():
        new = current.get(n,old)
        if old==new:
            continue
        best = None
        for section,line in shared:
            # 聚焦概述、分段或自然稿里的复述。素材清单、片尾固定句通常无需联动。
            if re.match(r"^(?:@?(?:图|图片|视频|音频)\s*\d+\s*[：:]|全片不添加)",line):
                continue
            # “只有镜头5、7、8有对白”是分配表，提到镜号不等于复述了被改的动作。
            if re.match(r"^(?:声音|对白分配|音频|台词语言|镜头数|总时长|配乐)\s*[：:]",line):
                continue
            explicit = n in shot_targets.mentioned(line)
            if len(line)<4 and not explicit:
                continue
            for block in SequenceMatcher(None,old,line,autojunk=False).get_matching_blocks():
                size = min(block.size,40)
                same = line[block.b:block.b+size]
                if not explicit and (size<4 or same in new or
                        not re.search(r"[\u4e00-\u9fffA-Za-z]{3}",same)):
                    continue
                if not explicit and re.fullmatch(r"(?:画面|画框|镜头|摄影机|构图|镜尾|固定机位|跟拍|中近景|切进来|[左右上下前后]侧|[左右上下前后]方|的|在|从|，|。)+",same):
                    continue
                weight = (explicit, "概述" in section or "总述" in section, size)
                if best is None or weight>best[0]:
                    best = weight,section,line[max(0,block.b-17):block.b+size+25]
        if best:
            _,heading,clip=best
            yield f"镜{n} 与镜外{heading}可能写了同一件事「{clip}」。核对新动作、构图及后果，若冲突只报需联改的位置，不改授权外原文。"
