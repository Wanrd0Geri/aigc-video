#!/usr/bin/env python3
"""在稿件、任务、方法、案例、词库或历史经验中按需要取一段。只读、无网络。"""
from __future__ import annotations
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sourcebook as book
import platform_rules
import shot_targets
import revision
from signals import EXCLUDED, NEGATED, contains, contexts, cue, topic_window
from scene import PAGE_BYTES, take, page, spans, numbers, parse_asks, file_hash

REF = book.REFERENCES
GUIDES = ("focus", "examples", "platforms", "work", "delivery", "maintenance", "evidence")
INTENT = "观感"  # 供作者选方向，不代表已认出某项动作，也不拿情绪词检查成稿。

@dataclass(frozen=True)
class Method:
    title: str
    body: str
    keys: tuple
    sources: tuple
    why: str
    aliases: tuple=()
    paired: tuple=()
    tips: tuple=()

def parts(file, root=REF):
    content = book.getfile(file + ".md", root).read_text(encoding="utf-8")
    out = {}
    for sec in book.parse(content):
        if sec.level != 2:
            continue
        if sec.title in out:
            raise ValueError(f"{file} 的小节重名 {sec.title}，核对原件")
        out[sec.title] = sec
    return out

def methods(root=REF):
    out = {}
    for title, sec in parts("focus", root).items():
        tags, body, pairs, tips = {}, [], [], []
        for line in sec.body.splitlines()[1:]:
            if line.startswith("> 补充 "):
                terms, sep, tip = line.removeprefix("> 补充 ").partition(" | ")
                groups = tuple(tuple(x.split()) for x in terms.split(" + "))
                if not sep or not tip.strip() or not all(groups) or len(groups)>2:
                    raise ValueError(f"{title} 补充写成一组或两组相关线索，加空格竖线空格和完整提示")
                tips.append((groups,tip.strip()))
                continue
            if line.startswith("> 联动 "):
                groups = tuple(tuple(x.split()) for x in line.removeprefix("> 联动 ").split(" + "))
                if len(groups) != 2 or not all(groups):
                    raise ValueError(f"{title} 联动写成两组相关线索，中间用空格加号空格")
                pairs.append(groups)
                continue
            m = re.fullmatch(r"> (线索|深读|依据|别名) (.*)", line)
            if m:
                if m[1] in tags:
                    raise ValueError(f"{title} 的 {m[1]} 重复")
                tags[m[1]] = m[2].strip()
            elif line.startswith("> "):
                raise ValueError(f"{title} 未识别的方法标记 {line.split()[1]}，请核原文")
            else:
                body.append(line)
        body = "\n".join(body).strip()
        if not body or not tags.get("依据") or not tags.get("线索"):
            raise ValueError(f"{title} 的正文、线索或依据不全")
        keys = tuple(tags["线索"].split())
        if len(set(keys)) != len(keys):
            raise ValueError(f"{title} 内线索重复")
        aliases=tuple(tags.get("别名","").split())
        if len({key.casefold()for key in keys+aliases})!=len(keys+aliases):
            raise ValueError(f"{title} 的线索或别名重复")
        out[title] = Method(title, body, keys, tuple(tags.get("深读", "").split()), tags["依据"],
                            aliases, tuple(pairs), tuple(tips))
    if not out:
        raise ValueError("方法原件为空")
    return out

def tip_name(groups):
    # 首词兼作定向补查短名。它和条件、正文同源。
    return groups[0][0]


def resolve(name, items):
    if name in items:
        return [name]
    choices = []
    for m in items.values():
        options = (*m.keys,*m.aliases,*(tip_name(g) for g,_ in m.tips),
                   *(x for groups,_ in m.tips if len(groups)==1 for x in groups[0]))
        if any(name.casefold()==s.casefold() for s in options):
            choices.append(m.title)
    return choices


def pick(names, text="", root=REF, *, items=None, reading=False):
    """取材展示和补回未读的方法可用词义推断。底稿与成稿的确认沿用原判据。"""
    items = items or methods(root)
    found, tips = {}, {}
    for name in names:
        opts = resolve(name, items)
        if not opts:
            raise ValueError(f"未找到主题 {name}。可改用 --text 或选 "+ "、".join(items))
        for t in opts:
            found[t] = "指定"
    # 镜号不代表人数。单独点名的细项不用再猜组合。
    text, count = re.subn(r"(?<![第零一二两三四五六七八九十百\d])"
                           r"(?:[二两三四五六七八九十百数]+|[2-9]\d*|1\d+)个?镜(?!子|片|面|像|位|框)",
                           "多镜", text)
    windows = tuple(contexts(text))
    if reading and "压住" in text:
        windows = tuple(topic_window(w) for w in windows)
    corpus = "\n".join(windows)
    requested = ("、".join(names)).casefold()
    for k,w in items.items():
        cause = next((v for v in w.keys if contains(corpus,v)),None)
        if not cause:
            cause = next((v for pair in w.paired if (v:=cue(pair,windows))), None)
        chosen = {}
        for groups,tip in w.tips:
            label = tip_name(groups)
            match = cue(groups,windows) or (cue(groups,(requested,)) if requested else "")
            if match or label in names:
                chosen[label] = tip
                cause = cause or match or label
        if cause:
            found.setdefault(k,cause)
        if chosen:
            tips[k] = chosen
    if len(shot_targets.mentioned(text))>1 or count:
        found.setdefault("剪接","多镜")
    if "对白" in found:
        found.setdefault("反应","对白中有人听时适用")
    if "连招" in found:
        found.setdefault("受力","攻防")
    return [(items[n],why,tips.get(n,{})) for n,why in found.items()]


def choose(names, text="", root=REF, *, items=None):
    return [(m,why) for m,why,_ in pick(names,text,root,items=items)]


def tip_ids(tip):
    return re.findall(r"(?<![A-Za-z0-9])L\d{3,}(?![A-Za-z0-9])", tip)


SEEN = re.compile(r"([0-9a-f]{1,256}\.[0-9a-f]{12})(?:-p[0-9a-f]{16})?(?:-c[0-9a-f]{16})?")


def reuse(items, seen):
    """只认本次明示、正文未变的同一组短段。父稿另由交稿程序核对。"""
    sections = [(m.title, body) for m in items.values() for body in (m.body, *(t for _,t in m.tips))]
    def receipt(rows):
        bits = sum(1<<i for i,row in enumerate(sections) if row in rows)
        return f"{bits:x}."+book.digest(json.dumps(sorted(rows),ensure_ascii=False))[:12]
    previous = set()
    if seen and (match := SEEN.fullmatch(seen)):
        seen = match[1]
        mask = int(seen.partition(".")[0],16)
        previous = {row for i,row in enumerate(sections) if mask & (1<<i)}
        if receipt(previous) != seen:
            previous.clear()
    return previous, receipt

def receipt_line(token):
    what = "方法和同一底稿" if "-p" in token else "方法"
    if "-c" in token:
        what += "及共用材料"
    return "本轮"+what+"仍完整可见才用 --seen "+token

def selected(names=(), text="", *, examples=False, deep=False, source=False,
             explain=False, root=REF, show_choices=False, seen=None, offer=False, receipt_out=None, trace=None, creative=False):
    items = methods(root)
    result = pick(names, text, root, items=items, reading=True)
    # 自由表达没有对应的技术词时，给作者一个判断依据。别替用户猜镜头或添加目标。
    if not result and creative and text.strip() and INTENT in items:
        result = [(items[INTENT], "未识别具体手段", {})]
    extra = parts("examples", root) if examples else {}
    if not result:
        options = [tip_name(g) for m in items.values() for g,_ in m.tips]
        return "无直接命中。按事实补查　" + "、".join(items) + ("\n细项　"+"、".join(options) if options else "")
    if trace is not None:
        trace["offered"] = {m.title:list(chosen) for m,_,chosen in result}
        # 只在显示结果与原判据不同时分开记录。推测的声源不能替成稿里新加的画外音放行。
        if "压住" in text:
            basis = {m.title:list(chosen) for m,_,chosen in pick(names,text,root,items=items)}
            if basis != trace["offered"]:
                trace["check_basis"] = basis
    out, skipped = [], []
    raw = []
    prior, receipt = reuse(items,seen)
    if seen and not prior:
        out.append("已读标记与当前方法不符，本次重新给出。")
    included = set(prior)
    pending = []
    for m, cause, chosen in result:
        pending.extend(tip_name(g) for g,s in m.tips if tip_name(g) not in chosen and (m.title,s) not in prior)
        title = f"【{m.title}】" + (f"（{cause}）" if explain else "")
        parts_here = [m.body, *([] if source else chosen.values())]
        fresh = [s for s in parts_here if (m.title,s) not in prior]
        included.update((m.title,s) for s in parts_here)
        if m.body not in fresh:
            skipped.append(m.title)
        if not fresh and not (source or examples or deep or explain):
            continue
        body = title + "".join(fresh)
        if source:
            for groups,tip in m.tips:
                body += "\n补充条件　"+" + ".join(" ".join(g) for g in groups)+" | "+tip
            body += "\n来源　" + m.why + "\n延伸　" + " ".join(m.sources)
        if examples:
            sample = extra.get(m.title)
            body += "\n可换拍法，未出片验证　" + (sample.body.split("\n",1)[1] if sample else "暂无例子")
        if deep:
            raw.extend(m.sources)
        out.append(body)
    if skipped:
        out.insert(0, "沿用本轮已读短段　"+"、".join(skipped)+"。新提示另列。")
    if show_choices:
        chosen = {item.title for item, _, _ in result}
        rest = [name for name in items if name not in chosen and (name,items[name].body) not in prior]
        if rest:
            out.append("可补查　" + "、".join(rest))
    if pending and not source and (names or show_choices):
        out.append("细项　"+"、".join(pending))
    if raw:
        out.append("以下旧版专项原文只供查细节。格式和历史限制限原平台，创作流程与方法看当前入口。\n"
                   + book.sections(raw, root))
    if offer and not source and (len(included)>1 or show_choices):
        if receipt_out is not None:
            receipt_out.append(receipt(included))
        else:
            out.append(receipt_line(receipt(included)))
    return "\n\n".join(out)

def find_lesson(value, root=REF):
    if not re.fullmatch(r"L\d{3,}", value):
        # 补充里标过的经验也能用原场面常见的其他说法查到。只查已入索引的原行。
        queries = {s.strip().casefold() for s in re.split("[|｜]",value) if len(s.strip())>1}
        linked = [rid for m in methods(root).values() for groups,tip in m.tips
                  if any(x.casefold() in queries for group in groups for x in group)
                  for rid in tip_ids(tip)]
        return book.words("|".join([value,*dict.fromkeys(linked)]), root, 'lesson')
    matches = []
    for p in ("lessons/seedance-2.5.md", "lessons/archive.md"):
        try:
            s = book.row_id(p, value, root)
        except book.Lookup as exc:
            if " 0 处" in str(exc):
                continue
            raise
        matches.append(book.source_note(p, s))
    if len(matches)!=1:
        raise ValueError(f"{value} 在两库有 {len(matches)} 行，核对主库与归档")
    return matches[0]

def case_rows(word, root=REF):
    rows = []
    for p in ("cases/my-cases.md", "cases/official-cases.md"):
        sec = book.section(p, "索引", root)
        for line in sec.body.splitlines():
            if word.casefold() in line.casefold():
                rows.append(p + "  " + line)
    return "\n".join(rows) or "索引无匹配。无需强套案例。"

JOBS=("新稿","改稿","分镜","操作","查稿","设计","替字","交接","审核","总结","维护")

def platform_name(target):
    return target.strip() if target else target


def platform(target, root=REF):
    target = platform_name(target)
    rules = parts("platforms", root)
    names = platform_rules.sections(target)
    # 这两个完整接口名只补阅读页。保留目标原串，不改变旧模板、声音标记或其他入口。
    if not names:
        if re.fullmatch(r"(?:可灵|Kling)\s*4\.5\s*Preview(?:\s*(?:480p|1080p))?\s*(?:官方\s*)?(?:[图文]生(?:视频)?\s*)?API", target or "", re.I):
            names = ["可灵"]
        elif re.fullmatch(r"(?:阿里云)?百炼\s*HappyWan\s*(?:官方\s*)?API", target or "", re.I):
            names = ["HappyWan"]
    if names:
        return "\n".join(rules[k].body for k in names)
    if target in rules and target!="Seedance":
        return rules[target].body
    return f"没查到 {target} 的专用说明。只按通用文字，不套其他版本。\n"+rules["通用"].body


def material(names,txt,a,root,receipt_out=None,trace=None):
    ok,miss,alias=[],[],[]
    items=methods(root)
    for term in dict.fromkeys(names):
        matches = resolve(term,items)
        if matches:
            if term not in items:
                alias.append(term+"→"+"、".join(matches))
            ok.append(term)
        elif pick([],term,items=items):
            # 写手可补述图中关系或换一种说法。它只用于找方法，不会写回原要求。
            txt += "\n\n"+term
            if a.explain:
                alias.append("按描述检索 "+term)
        else:
            miss.append(term)
    if miss and not(ok or txt):
        raise ValueError("未找到主题 "+"、".join(miss)+"。可用 --text 给原意，或选 "+"、".join(methods(root)))
    msg="未找到主题 "+"、".join(miss)+"，以下只返回已匹配的内容，核对是否需补查。\n" if miss else ""
    if alias:
        msg += "已按主题取出　"+"，".join(alias)+"\n"
    txt = platform_rules.for_search(txt,a.target)
    return msg + selected(ok, txt, examples=a.examples, deep=a.deep, source=a.source,
                          explain=a.explain, root=root, seen=a.seen,
                          offer=a.task in ("分镜","设计","新稿","改稿") or not a.task, receipt_out=receipt_out, trace=trace,
                          creative=a.task in ("新稿", "改稿", "分镜", "设计"),
                          show_choices=a.task in ("新稿", "改稿", "分镜", "设计", "操作", "查稿"))

def task_sections(job,target,root=REF,*,managed=False,template=False):
    target = platform_name(target)
    chunks=[]
    if job not in JOBS:
        raise ValueError("任务选一个　"+"、".join(JOBS))
    if job in ("总结","维护"):
        names=["先听清这次要做什么","从几场戏提炼"]
        if job=="总结":
            names.insert(1,"换助手怎么接")
        else:
            names[1:1]=["放在哪"]
            names+=["怎么验与退出","按需续查"]
        content=[book.section("maintenance.md",s,root).body for s in names]
        content.append("现有主题　"+"、".join(methods(root)))
        return content
    if job=="审核":
        return [platform("审核",root)]
    if job not in ("替字","设计"):
        chunks.append(book.section("work.md",job,root).body)
    if job in ("分镜","设计","交接"):
        return chunks
    if target and job!="替字":
        chunks.append(platform(target,root))
    if managed:
        if job=="替字":
            chunks.append(book.section("delivery.md","替字",root).body)
        if template and platform_rules.local(target):
            chunks.append(book.section("delivery.md","旧格式",root).body)
        return chunks
    sheets=["检查"]
    if job in ("改稿","替字","查稿"):
        sheets.append("局部")
    if job=="替字":
        sheets.append("替字")
    else:
        sheets.extend(("先后与时间","看提醒"))
    if platform_rules.local(target):
        sheets.append("旧格式")
    sheets.append("交稿")
    chunks.extend(book.section("delivery.md",s,root).body for s in sheets)
    return chunks

def ask_anchors(row):
    """单一落点只供选材。多选、原话已说明和明确否定的内容不另加。"""
    quote = row["quote"]
    blocked = " ".join(m[0] for pattern in (EXCLUDED,NEGATED) for m in pattern.finditer(quote))
    for group in row["groups"]:
        if len(group)!=1 or not (s:=group[0].strip()) or s in quote:
            continue
        if blocked:
            if any(x in blocked and x in s for x in ("慢","升格","变速","特效","抢话","残影","拖尾","变招")):
                continue
            if re.search(r"对白|台词|人声|画外音|心声|开口|说话|口播",blocked) and any(
                    re.search(r"发声|口型|台词|开口|心声|对白|画外音|口播",w) for w in contexts(s)):
                continue
        yield s


def ask_hint(row):
    return "\n\n".join([row["quote"],*ask_anchors(row)])


def voice_clue(row):
    """简写的原话可能把发声藏在落点列。只点出相关线索，语义与授权仍看原话。"""
    return [s for s in ask_anchors(row) if any(
        re.search(r"发声|口型|心声|对白|台词|抢话|重音|画外音|\{",q) for q in contexts(s))]


def originals(chunks, asks, notes, avoid, body=""):
    """独立设计与整稿取材共用。给写手原文，停用项不参与正向召回。"""
    hints,active = [],[]
    for p in notes or ():
        note = Path(p).read_text(encoding="utf-8-sig")
        hints.append(note)
        chunks.append("补件　"+note)
    if asks:
        rows,errors = parse_asks(Path(asks))
        if errors:
            raise ValueError("\n".join(errors))
        active = [row for row in rows if row["active"]]
        lines = [f"有效要求 {len(active)} 条"]
        for row in active:
            clues = [s for s in voice_clue(row) if s not in body]
            note = "〔清单线索，非新增授权　"+"、".join(clues)+"〕" if clues else ""
            lines.append(row["id"]+" "+row["quote"]+note)
        chunks.append("\n".join(lines))
    if avoid:
        chunks.append("停用　"+Path(avoid).read_text(encoding="utf-8-sig"))
    return hints,active


def local_hints(view, goals=(), also=None, mapped=()):
    """只用本次授权镜、有关的有效批注和特意带的补件找方法。清单原话仍整批给作者。"""
    selection = sorted(set(view.edit) | (set(numbers(also)) if also else set()))
    hints = [view.raw[view.shots[n]] for n in selection]
    fragile = view.fragile()
    refs = {shot_targets.named_row(g) for g in goals}
    for row in view.active:
        quote = row["quote"]
        nums = shot_targets.mentioned(quote)
        if row["id"] in refs or (row["id"] not in mapped and
                (nums.intersection(selection) or (not nums and row["id"] in fragile))):
            hints.append(ask_hint(row))
    hints.extend(data.decode("utf-8-sig") for k, (_, data) in view.aux.items() if k.startswith("note"))
    return "\n\n".join(hints)


def local_material(a, view, chunks, managed):
    """读到关联镜也只核关系。原 edit 和合回时使用的授权不参与推断。"""
    also = set(numbers(a.also)) if a.also else set()
    goals = list(a.goals)
    linked = getattr(a,"linked",set())
    extra = set()
    if a.task=="改稿" and not a.only and not a.full:
        positions = getattr(a,"positions",goals)
        direct, inferred = revision.connections(view,getattr(a,"directive",a.text or ""),positions,
                                                getattr(a,"muted",()),recorded=getattr(a,"recorded",False))
        inferred = inferred-linked
        extra = (direct|inferred)-also
        for ids,reason in ((direct,"原话或原镜指向"),(inferred,"原文疑似呼应")):
            if ids-also:
                chunks.append(f"{reason}镜 {spans(ids-also)}，联读核关系，不扩大授权。")
        for g in positions:
            if g not in goals and any(extra.intersection(ns) for ns in shot_targets.scoped(g)[0]):
                goals.append(g)
    repeat = None
    if managed and getattr(a,"reuse_common",False):
        relevant = set(view.scope)|extra|linked
        repeat = {shot_targets.named_row(g) for g in [*goals,*getattr(a,"linked_goals",[])]}
        repeat.update(r["id"] for r in view.active if relevant & shot_targets.mentioned(r["quote"]))
    chunks.append(view.context(a.full, with_key=not managed,extra=extra|linked,repeat=repeat))
    if a.only:
        return ""
    local = local_hints(view,goals,spans(also|extra) if also or extra else None,getattr(a,"mapped",()))
    return "\n\n".join([local,*(g for g in goals if g not in a.goals)])


def run(a, root=REF, *, managed=False,receipt_out=None,trace=None):
    if getattr(a,"topic",None):
        a.topics = list(dict.fromkeys([*a.topics,*a.topic]))
    if a.list:
        items = methods(root)
        labels = [tip_name(g) for m in items.values() for g,_ in m.tips]
        return "方法　"+"、".join(items)+"\n细项　"+"、".join(labels)+"\n"+"\n".join(
            f"{k}　" + "、".join(parts(k, root)) for k in GUIDES[2:]
            if (root / (k+".md")).is_file())
    request = a.text or ""
    chunks = []
    # 只读设计也能带目标。交稿流程已把本版目标并入原件，并在外层列出有效历史。
    if not managed and a.goals:
        if a.more or a.task in ("替字","审核","维护","总结","操作"):
            raise ValueError("--goal 用于设计、写稿或交接，请勿随补镜或其他任务改变条件")
        if any(not goal.strip() for goal in a.goals):
            raise ValueError("--goal 需写明本次想要的效果")
        chunks.append("本次效果（只读，接稿另带 --goal）　"+" / ".join(dict.fromkeys(a.goals)))
        request = "\n\n".join(dict.fromkeys(filter(None,[request,*a.goals])))
    if a.file and not a.more:
        statement = a.file.read_text(encoding="utf-8-sig")
        request += "\n\n" + statement
        if a.task:
            chunks.append("本次原件　"+a.file.name+"\n"+statement)
    txt = request
    if not managed:
        a.directive = request
    if a.more:
        if not (a.parent and a.shots and a.key):
            raise ValueError("单独补看原镜须带回原 --parent、--shots、原补件及 --key")
        v=take(a.parent,a.shots,a.also,a.asks,a.note,a.asset,a.avoid)
        if v.key!=a.key:
            raise ValueError("原稿、授权、材料或第一批镜号有变化，按新底本重取")
        if a.full or a.topics or a.text or a.task or a.target or a.file or a.section or a.term or a.lesson or a.case:
            raise ValueError("单独补看不重复给任务和方法，只保留初次取原件的参数并加 --more、--key")
        return v.more(a.more)
    if a.key:
        raise ValueError("--key 用于 --more 单独续读，通常续页请用 --expect")
    if a.parent:
        if not a.shots:
            raise ValueError("局改须指定 --shots")
        v = take(a.parent, a.shots, a.also, a.asks, a.note, a.asset, a.avoid)
        clues = local_material(a,v,chunks,managed)
        if not a.only:
            txt += "\n\n" + clues
            if a.asset:
                txt += "\n\n素材"
    elif any((a.also, a.shots, a.full, a.only and not a.topics)):
        raise ValueError("缺 --parent，不能忽略改稿依据")
    elif a.asks or a.note or a.avoid or a.asset:
        if a.task not in ("分镜","设计","查稿","新稿","交接","操作"):
            raise ValueError("单独原件请给对应 --task，局改需 --parent 和 --shots")
        notes,active = originals(chunks,a.asks,a.note,a.avoid)
        hints = [*notes,*(ask_hint(r) for r in active)]
        for f in a.asset or ():
            chunks.append("素材原件　"+str(f)+" "+file_hash(f)[:16]+"，另看原件。")
            hints.append("素材")
        txt = "\n\n".join([txt,*hints])
    if a.task and not (managed and getattr(a,"reuse_common",False)):
        chunks.extend(task_sections(a.task,a.target,root,managed=managed,template=getattr(a,"template",False)))
    if a.task not in ("审核","总结","维护") and a.target!="审核" and re.search(r"内容审核|被拦|审核驳回|审核不通过|SENSITIVE_RESULT|违规提示|审核失败",request,re.I):
        chunks.append(platform("审核",root))
    if not a.task and a.target:
        chunks.append(platform(a.target,root))
    if a.section:
        raw = book.sections(a.section, root)
        if any(s.split(":")[0].removesuffix(".md") not in GUIDES for s in a.section):
            raw = "旧版资料，适用条件限原模型和任务，按当前入口交付。\n" + raw
        chunks.append(raw)
    if a.task in ("总结","维护"):
        a.source=True
    if (a.topics or txt) and a.task not in ("替字","审核","交接"):
        chunks.append(material(a.topics,txt,a,root,receipt_out,trace))
    if not chunks and a.task=="设计":
        raise ValueError("请用 --text 给出设计意图，或指定主题")
    if a.term:
        chunks.append("旧词库，只借能表达此处画面的词。表内理解度限原测试。\n"+book.words(a.term, root))
    if a.lesson:
        chunks.append("历史经验，先核条件与反证。归档行不生效。\n"+"\n".join(find_lesson(item,root) for item in dict.fromkeys(a.lesson if isinstance(a.lesson,list) else [a.lesson])))
    if a.case:
        chunks.append(case_rows(a.case, root))
    if not chunks:
        raise ValueError("请给主题、--text、--section、--term、--lesson、--case 或 --list")
    return "\n\n".join(dict.fromkeys(chunks))

def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("topics", nargs="*")
    p.add_argument("--task",choices=JOBS,help="合取交付方式和当前方法")
    p.add_argument("--topic",action="append",help="补取具体方法或描述一条画面关系，可重复。仅供检索")
    p.add_argument("--goal",dest="goals",action="append",default=[],help="已定观感或效果，可重复。这里只读，写稿时仍需带上")
    p.add_argument("--target",help="只在明确指定时补入口差异。例如 可灵、即梦、LibTV HappyWan")
    p.add_argument("--more",help="只补看指定的远镜。连用原 --parent、--shots、补件和 --key")
    p.add_argument("--key",help="--more 取回原件与授权指纹")
    p.add_argument("--file", type=Path, help="给当前原文。指定任务时一并返回原件，仅查词时只作检索")
    p.add_argument("--text", help="当次要求，用普通文字")
    p.add_argument("--seen", help="本轮完整看过的短方法标记。换会话或截断时省略")
    p.add_argument("--parent", type=Path, help="取局部与有效历史，再按授权镜取方法")
    for arg in ("shots","also","asks","avoid","term","case","expect"):
        p.add_argument("--"+arg)
    for arg in ("note","asset","section","lesson"):
        p.add_argument("--"+arg, action="append")
    for arg in ("list","deep","examples","source","explain","only","full"):
        p.add_argument("--"+arg, action="store_true")
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--page-bytes",type=int,default=PAGE_BYTES,help="正文每页字节数，若中段被截，调小后从第一页重取")
    return p

def main(argv=None):
    a = parser().parse_args(argv)
    tokens = []
    text = run(a,receipt_out=tokens)
    print(paginate(text,a,receipt_line(tokens[0]) if tokens else ""))

def paginate(result,a,footer=""):
    return page(result, a.page, a.page_bytes, expect=a.expect, bind=True, footer=footer)

if __name__=="__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit("取材未完成　"+str(exc))
