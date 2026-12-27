"""用实际变动的文字反查写前未带出的判断。只给新增内容和位置，不替人判定合理性。"""
from __future__ import annotations
from collections import Counter
from pathlib import Path
import re

import read
import story_links
import continuity
import platform_rules
from scene import HEAD, VOICE, spans, parse_asks
from signals import clean, contexts
from job_files import fingerprint


def units(text):
    for line in text.splitlines():
        if not line.strip():
            continue
        m = HEAD.fullmatch(line)
        if m:
            yield int(m["num"]), m["body"].strip()
        else:
            yield None, line.strip()


def prompt(body):
    """短问题直接取自原文，避免另外维护一套成稿清单。"""
    sentences = re.findall(r"[^。！？\n]+[。！？]?",body)
    # 开头是适用范围时与问题一起读。后面另举的某一个例子不当作通用要求。
    return "".join(sentences[:2]) if not sentences[0].endswith("？") else sentences[0]


def needs_check(title, label, line):
    """问法和选择照旧开放。新课不会因多加一句建议就多出一道确认。"""
    if label:
        # 这是交付时机的选择。补教学、加来源或加普通提示，都不应自动增加必须确认的项目。
        return label in ("抢话","重音","慢蓄快出")
    line = clean(line)
    if title=="对白":
        return bool(VOICE.search(line) or any("发声" in w for w in contexts(line)))
    if title=="声音":
        return bool(re.search(r"旁白|画外音|心声|解说",line))
    if title=="受力":
        return bool(re.search(r"打中|击中|碰到|接触(?!影)|撞|砸|格挡|出[手拳掌]|挥拳|踢|受力|受击|被拽|抓住|脱手",line))
    if title=="特效":
        return bool(re.search(r"光效|特效|光束|光带|闪电|爆炸|变身|重影|拖尾|残影|气浪|火焰|法术",line))
    return title=="连招"


def focus_text(line):
    """只过滤成稿补查里的同形词。原稿、写前查法和同句真正的动作不变。"""
    line = re.sub(r"(?:固定|[高低])机位|机位(?=在|贴着|都?固定)", "位置", line)
    line = re.sub(r"((?:灯光|台灯|光罩|光照|脸)[^。！？\n]{0,36})暗下去", r"\1变暗", line)
    line = re.sub(r"((?:夕阳|斜阳)[^。！？\n]{0,24})金光(?=落在|照在|洒在)", r"\1暖光", line)
    line = re.sub(r"隔一拳|一拳外", "相隔少许", line)
    line = re.sub(r"推开(?=门[，。了])", "打开", line)
    line = re.sub(r"托起(?=[^。！？\n]{0,16}递)", "拿起", line)
    return line


def additions(plan, before, draft, at, methods, *, reading=False):
    """同一镜或总述原有的关系不重复提醒。重排换镜后不拿别处的命中抵账。"""
    notes = {}
    refs = {}
    if at and plan["facts"].get("asks"):
        rows,errors = parse_asks(plan["facts"]["asks"])
        if errors:
            raise ValueError("\n".join(errors))
        refs = {r["id"]:read.ask_hint(r) for r in rows if r["active"]}
    for tag in at:
        scopes, clue = read.shot_targets.scoped(tag)
        ref = read.shot_targets.named_row(tag)
        if ref in refs:
            clue = clue+"\n\n"+refs[ref]
        for ids in scopes:
            for n in ids:
                notes.setdefault(n,[]).append(clue)
    prior = Counter()
    original = Counter(units(before))
    current = Counter(units(draft))
    # 对照只需计算变动的行，否则镜头多时会耗在读没改的地方。
    def facts(line):
        query=focus_text(platform_rules.for_search(line,plan.get("target")))
        for m,_,extra in read.pick([],query,items=methods,reading=reading):
            if m.title == read.INTENT:
                continue
            yield m, None, None
            for label,tip in extra.items():
                yield m,label,tip
    for (n,line),cnt in (original-current).items():
        for m,label,_ in facts(line):
            prior[n,m.title,label] += cnt
    for (n,line),cnt in (current-original).items():
        if n in notes:
            line += "\n\n"+"\n\n".join(notes[n])
        for m,label,tip in facts(line):
            key = n,m.title,label
            prior[key] -= cnt
            if prior[key]<0:
                yield n,line,m,label,tip
    for n,line in (current & original):
        if n in notes:
            clue = "\n\n".join(notes[n])
            for m,label,tip in facts(clue):
                yield n,clue,m,label,tip


def trace(plan, draft, at=()):
    if plan["task"] not in ("新稿","改稿"):
        return []
    before = Path(plan["parent"]).read_text(encoding="utf-8-sig") if plan.get("parent") else ""
    methods = read.methods()
    offered = plan.get("offered",{})
    basis = plan.get("check_basis",offered)

    def pending():
        for n,line,m,label,tip in additions(plan,before,draft,at,methods):
            if m.title not in basis or (label and label not in basis[m.title]):
                yield n,line,m,label,tip,False
        # “压住怒意”没给受力，后来才写砸杯子。按实给方法再看一次，只补提示，不改变确认。
        if "受力" in basis and "受力" not in offered:
            for n,line,m,label,tip in additions(plan,before,draft,at,methods,reading=True):
                if m.title=="受力" and not label:
                    yield n,line,m,label,tip,True

    hits = {}
    for n,line,m,label,tip,reminder in pending():
        key = label or m.title
        mark = hits.setdefault(key,dict(name=key,body=tip or prompt(m.body),
                                        shots=set(),other=False,check=False))
        if n is None:
            mark["other"]=True
        else:
            mark["shots"].add(n)
        mark["check"] |= not reminder and needs_check(m.title,label,platform_rules.for_search(line,plan.get("target")))
    for item in hits.values():
        item["shots"] = sorted(item["shots"])
    return list(hits.values())


def lines(additions):
    for item in additions:
        pos = "镜"+spans(item["shots"]) if item["shots"] else ""
        if item["other"]:
            pos = (pos+"及" if pos else "")+"未编号处"
        yield f'{pos} · {item["name"]}　{item["body"]}'


def compare_actions(plan, draft):
    """只有明确标出多处的同招才把两端摆在一起。即使写了“同一招”仍看实际动作。"""
    region = set(read.numbers(plan["once"]["shots"])) if plan["once"].get("shots") else None
    goals = (("G"+str(i+1),v) for i,v in enumerate(plan["facts"].get("goal",()))
             if i not in plan.get("unmapped",()))
    designs = story_links.selected(plan,plan["once"].get("shots")).items()
    pairs, seen = [], set()
    source = None
    for code,value in (*goals,*designs):
        groups,clue = read.shot_targets.scoped(value)
        nums = tuple(dict.fromkeys(n for group in groups for n in group))
        if len(nums)<2 or (region and not region.intersection(nums)) or nums in seen:
            continue
        if not any("同招" in tips for _,_,tips in read.pick([],clue)):
            continue
        if source is None:
            source = story_links.bodies(draft.encode("utf-8"))
        if not set(nums)<=source.keys():
            continue
        seen.add(nums)
        pairs.append(dict(ref=code,groups=[list(g) for g in groups],shots=list(nums),
                          samples=[f"镜{n} "+source[n] for n in nums]))
    return pairs


def action_lines(pairs):
    if not pairs:
        return
    yield "同招对读　从哪一拍认出同一次起手？到接触前后，哪一处开始不同？只改获准处。"
    for pair in pairs:
        kind = "已定效果" if pair["ref"].startswith("G") else "可换设计"
        yield kind+" "+pair["ref"]+"　"+",".join(spans(g) for g in pair["groups"])
        samples = pair["samples"]
        for row in (samples if len(samples)<=4 else samples[:2]+["…"]+samples[-2:]):
            yield row if len(row)<=145 else row[:70]+"…"+row[-68:]
        if len(samples)>4 or any(len(row)>145 for row in samples):
            yield "这里只摘示，按镜号回原稿看完整动作。"


def revisit(plan, draft, pairs=()):
    """仅比较用户当前提出的具体关系和仍有效的目标。词面缺失只提示回看，不判创作失误。"""
    methods = read.methods()
    rows = list(units(draft))
    def labels(text):
        return {label for _,_,chosen in read.pick([],text,items=methods) for label in chosen}
    local = plan["once"].get("shots")
    region = tuple(read.numbers(local)) if local else ()
    wanted = {}
    for i,goal in enumerate(plan["facts"].get("goal",[])):
        if i in plan.get("unmapped",()):
            continue
        scopes,clue = read.shot_targets.scoped(goal)
        for ids in scopes or [region]:
            if region and not set(ids).intersection(region):
                continue
            for label in sorted(labels(clue)):
                wanted.setdefault(label,set()).add(tuple(ids))
    # 当次原话内可能有多个戏点。没有明确登记的位置不按第一个镜号猜。
    for label in sorted(labels(plan["text"])):
        if label not in wanted:
            wanted[label] = {region}
    checked,missing = {},[]
    for label,areas in wanted.items():
        for area in sorted(areas):
            if area not in checked:
                checked[area] = labels("\n\n".join(s for n,s in rows if not area or n in area))
            if label=="同招" and any(not area or set(area)<=set(p["shots"]) for p in pairs):
                continue
            if label not in checked[area]:
                missing.append(("镜"+spans(area)+" " if area else "")+label)
    return missing


def apply(plan, full, report, checked, *, origin=None):
    """新增条件只提示一次。回查与本版候选、落点和来源相绑定，不在交付正文里加字。"""
    writing = plan["task"] in ("新稿","改稿")
    if report["errors"] or not (writing or plan["task"]=="操作" and plan["facts"].get("speaker")):
        return
    text = full.decode("utf-8-sig")
    additions = trace(plan,text,report.get("at",()))
    current = story_links.effective(plan,report)
    additions.extend(continuity.review(origin or plan,current,text))
    if writing:
        pairs = compare_actions(current,text)
        if pairs:
            report["action_pairs"] = pairs
        report["revisit"] = revisit(current,text,pairs)
    report["offered"] = plan.get("offered",{})
    report["draft_focus"] = additions
    if not any(x["check"] for x in additions):
        return
    code = fingerprint([report["plan_id"],report["file_bytes"],report["full_bytes"],
                        report.get("at",[]),additions,report["evidence"].get("relations")])[:12]
    if code==checked:
        report["focus_confirmed"] = code
    else:
        report["resume"] = "--checked "+code
