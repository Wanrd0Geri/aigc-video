"""只调序时核镜内原文。看不出是否换人、漏动作时交还写手核实。"""
from __future__ import annotations
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path
import re

from scene import HEAD, lines
from platform_rules import voice_pair, speech_views, quote_positions
import shot_targets, story_links


def speakers(facts):
    """指向 --quote 的顺序号，同一句话说两遍也可以分别交给两个人。"""
    result = {}
    for spec in facts.get("speaker", ()):
        m = re.fullmatch(r"([1-9]\d{0,4})[:：]([^\r\n]+)", spec)
        if not m or not m[2].strip() or int(m[1]) > len(facts.get("quote",())):
            raise ValueError("给 --speaker 引用已有台词序号和人物，如 1:店员")
        key,name = int(m[1]),m[2].strip()
        if key in result and result[key] != name:
            raise ValueError("同一句指定了不同的人。先核原话与新授权")
        result[key] = name
    return result


def order(value, old):
    if not re.fullmatch(r"\d{1,5}(?:[,，、]\d{1,5})*", value):
        raise ValueError("--reorder 按新顺序列全旧镜号，如 2,1,3")
    ids = [int(i) for i in re.split(r"[,，、]",value)]
    if sorted(ids) != sorted(lines(old)[1]):
        raise ValueError("仅重排须与原镜逐一对应，不能增删或重复")
    return ids


def relocated(value,old,inherited):
    """只搬随原镜绑定的镜内次序，跨镜先后仍按原授权保留。"""
    new_number = dict(zip(order(value,old),sorted(lines(old)[1])))
    def move(rule):
        m = re.match(r"^\s*(\d+)\s*([:：])",rule)
        if not m:
            return rule
        if int(m[1]) not in new_number:
            raise ValueError("原顺序约束所在镜头不在底稿，核采用版本和授权")
        return str(new_number[int(m[1])])+m[2]+rule[m.end():]
    result=dict(inherited)
    if "order" in inherited:
        result["order"]=[move(s) for s in inherited["order"]]
    if "shot_seconds" in inherited:
        import reference_plan
        reference_plan.durations(inherited["shot_seconds"])
        values = re.split(r"[,，\s]+",inherited["shot_seconds"].strip())
        if len(values)!=len(new_number):
            raise ValueError("交接卡与原镜数不符，先核对应，不猜测各镜时长")
        by_shot = dict(zip(sorted(new_number),values))
        result["shot_seconds"]=",".join(by_shot[n] for n in new_number)
    return result


def sentences(s):
    # “先说完。”随后才动手。引号归前句，避免动作被并进同一行的台词。
    return [p.strip() for p in re.split(r"[。！？；!?;]+[”’」』}]*",s) if p.strip()]


def shortened(old, new):
    """以沿用的整句为界找缩短的段落。其他句同时润色，仍能看到这里少了什么。"""
    a, b = sentences(old), sentences(new)
    if not set(a).intersection(b):
        return []
    changes = SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    return [p for _,i,j,m,n in changes if j-i > n-m
            for p in a[i:j] if a.count(p) > b.count(p)]


def moved_text(value, old):
    """按授权搬整行，保留镜外发声的相对位置。单行之间补换行，防止尾镜移到中途粘连。"""
    raw, shots, _ = lines(old)
    parts = [s.rstrip("\r\n") for s in raw]
    for start, dest in zip(order(value, old),shots.values()):
        parts[dest] = raw[shots[start]].rstrip("\r\n")
    return "\n".join(parts)


def check_order(value, old, full, timing):
    """镜号和连续时间窗可变，镜内其他字、镜长和镜外内容保留。"""
    ids = order(value,old)
    def unpack(data):
        raw,positions,heads = lines(data)
        fixed = [None if i in positions.values() else s for i,s in enumerate(raw)]
        shots = {}
        for n,i in positions.items():
            m = HEAD.fullmatch(raw[i].rstrip("\r\n"))
            head = m["head"][:m.start("num")]+"#"+m["head"][m.end("num"):]
            t = timing.search(head)
            length = None
            if t:
                length = Decimal(t[2])-Decimal(t[1])
                head = timing.sub("〔时间〕",head,count=1)
            shots[n] = (head,m["body"],length)
        return fixed,shots
    base,src = unpack(old)
    after,dst = unpack(full)
    if base != after or list(dst) != list(src):
        return ["仅重排须保留镜外内容和整组编号，镜头要各占一行"]
    errors = []
    for before,now in zip(ids,dst):
        a,b = src[before],dst[now]
        if a[:2] != b[:2]:
            errors.append(f"仅调序时原镜 {before} → 镜 {now} 字句有变，核顺序、动作和发声人")
        if a[2] != b[2]:
            errors.append(f"原镜 {before} → 镜 {now} 时长有变")
    return errors


def heard(text,quotes,target=None,*,whole=False):
    """保留引语前的发声线索，避免把前一句台词或人名当成本句主语。"""
    text,lookup = speech_views(text,target)
    for _,start,_,_ in quote_positions(lookup,quotes,whole=quotes if whole else ()):
        if start < 0:
            yield None
            continue
        line = text[:start].rsplit("\n",1)[-1]
        match = HEAD.match(line)
        body = match["body"] if match else line
        # “把‘等’字拖长”里的重音仍属同一人。其他引语后重新看谁接话。
        lead = re.split(r'[。？！?!；;}]|[”」』](?![这那]?(?:[一二两三四五几\d]?个)?[字词])',body)[-1].strip(' \t:：{「“『"')[-160:]
        yield int(match["num"]) if match else None,lead


def alert(tag,why,shots):
    return dict(name=tag,body=why,shots=sorted(set(i for i in shots if i is not None)),
                other=None in shots,check=True)


def named_lead(lead,who,names,prior=""):
    """只认明示的主语。名字在听者位置、另有人接话或只剩代词时仍回看。"""
    head = lead.lstrip(" ，,")
    m = re.search(r"(?:^|[,，])(?:画[左右])?(?:年轻的?)?"+re.escape(who),head)
    if not m:
        return False
    rest = head[m.end():]
    if rest.startswith(("的","身边","旁边","背后","面前","和","与","让","示意")):
        return False
    for name in set(names)-{who}:
        for other in re.finditer(re.escape(name),rest):
            # “爸爸冲女儿笑”“女儿替爸爸扶正”中，后者是对象。
            if not re.search(r"(?:[对朝冲向给替帮问]|对上|[望看]着?)(?:画[左右]的?)?$",rest[:other.start()]):
                return False
    # 同一句换了主语。只凭前面出现过人名不能认定还是他开口。
    for part in re.split("[,，]",rest)[1:]:
        if re.match(r"[他她你我]|(?:改|换)(?:成|由)",part):
            return False
        # 说话人后插入一个动作，后面的发问短句与原句逐字相同。
        if who+part==prior or part.startswith((who,"把","向","朝","冲","对")):
            continue
        cue = re.fullmatch(r"(.+?)(?:开口|接话|回答|说|问|答|喊)",part)
        if cue and not re.fullmatch(r"(?:(?:.+了)?[轻低大小高悄]声|随口|.+[着地])",cue[1]):
            return False
    return True


def review(plan,current,text):
    facts = current["facts"]
    named = speakers(facts)
    before = Path(plan["parent"]).read_bytes() if plan.get("parent") else b""
    old = before.decode("utf-8-sig")
    quotes = facts.get("quote",[])
    target = current.get("target")
    previous_target = (plan.get("origin") or {}).get("old_target",target)
    if not quotes and old:
        a,b = voice_pair(old,text,previous_target,target)
        if a==b:
            quotes = b
    def speaking(lead):
        # 只变说话轻重，原来的发声人仍在。不吞掉人物、朝向或对话对象。
        return re.sub(r"(?:低声|轻声|小声|大声|高声|悄声|压低声音|抬高声音)(?=地?(?:说|问|喊|答|念|道)$)地?", "", lead)
    supplied = {int(re.split("[:：]",spec)[0]) for j,spec in enumerate(facts.get("speaker",()))
                if j in plan.get("current",{}).get("speaker",())}
    previous = list(heard(old,quotes,previous_target))
    for i,(q,pair) in enumerate(zip(quotes,heard(text,quotes,target,whole=not before)),1):
        if not pair:
            continue
        n,lead = pair
        was = previous[i-1]
        who = named.get(i)
        changed = was and speaking(was[1])!=speaking(lead)
        if not changed and not (who and (not was or i in supplied)):
            continue
        same = bool(who) and named_lead(lead,who,named.values(),was[1] if was else "")
        if same and not changed:
            continue
        goal = "应由"+who+"说。" if who else ""
        a = f"原「{was[1]}」→ " if changed else ""
        # 引语前的线索变了就列给写手看。只有已登记的人对不上时才要求确认。
        item = alert("发声人",f"第{i}句“{q}”。{goal}{a}现「{lead}」。核谁开口、谁在听，不能只对台词。",[n])
        item["check"] = bool(who) and not same
        yield item
    if not before or plan["once"].get("reorder"):
        return
    # 只核有可靠位置的用户目标。拍法可改，变动本身不判错。
    prior = story_links.bodies(before)
    novel = story_links.bodies(text.encode())
    seen = set()
    for i,(a,b) in enumerate(zip(plan["facts"].get("goal",()),facts.get("goal",()))):
        if i in current.get("unmapped",()):
            continue
        left,meaning = shot_targets.scoped(a)
        right,_ = shot_targets.scoped(b)
        if len(left)!=len(right):
            continue
        for x,y in zip(left,right):
            if len(x)!=1 or len(y)!=1:
                continue
            former,now = prior.get(x[0],""),novel.get(y[0],"")
            if not former or not now or former==now:
                continue
            key = (x[0],y[0])
            if key not in seen and (lost:=shortened(former,now)):
                seen.add(key)
                tag = "跨镜回应" if len(left)>1 else "镜内动作"
                yield alert(tag,f"G{i+1} {meaning}。原镜{x[0]}「{'。'.join(lost)[:120]}」这段句数变少。核现镜「{now[:120]}」能否保住原意，换写可保留。",y)
