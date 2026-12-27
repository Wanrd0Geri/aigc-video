#!/usr/bin/env python3
"""本地视频稿。start 取材并记住本次条件，finish 核对并导出，show 接着写，verify 查交付。"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
import re
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import deliver
import draft_focus
import continuity
import health
import read
import revision
import shot_targets
import story_links
import project_handoff
import platform_rules
import reference_plan
from job_files import (SCHEMA, Job, by_path, check_sources, fingerprint, sources, verify)
from scene import newfile, numbers, read_file, sha, spans, take
from video_paths import KIT, reserve_json

# 只沿用已经明确记录的事实。改动范围、局部交付、改台词授权只在当前版使用。
PERSIST = ("goal", "order", "lock", "quote", "speaker", "labels", "count", "total", "timeline",
           "asks", "avoid", "asset", "note", *reference_plan.FIELDS)
LEGACY = ("mode", "format", "shot_seconds", "untimed", *reference_plan.LOCAL_ONLY)
ONCE = ("reorder", "shots", "also", "partial", "voice_authorized", "replace", "brief", "operation",
        "reference_checked", *reference_plan.LOCAL_ONLY)


def version():
    return health.compare_saved(KIT)["id"]


def path(s):
    p = Path(s).expanduser().resolve()
    if not p.is_file():
        raise ValueError("找不到原件　" + str(p))
    return str(p)


def discover(parent, facts):
    missing = []
    for label, anchor in (("asks", parent), ("avoid", facts.get("asks") or parent)):
        if anchor and not facts.get(label):
            side = Path(anchor).with_name(label + ".txt")
            if side.is_file():
                facts[label] = path(side)
            else:
                missing.append(str(side))
    return missing


def inherit(a, inherited):
    facts = dict(inherited)
    if (a.reset and not (a.because or "").strip()) or (a.because and not (a.reset or a.drop)):
        raise ValueError("仅按用户新授权同时给 --reset 字段名 和 --because 变更依据")
    for field in a.reset or []:
        if field not in facts:
            raise ValueError("没有可撤销的旧条件　" + field)
        facts.pop(field)
    for field in PERSIST:
        value = getattr(a, field)
        if value is None or value is False:
            continue
        if field == "labels" and not value.strip():
            value = ""
        if isinstance(value, list) and any(not x.strip() for x in value):
            raise ValueError("条件不能为空　" + field)
        prior = facts.get(field)
        if prior is not None and prior != value:
            if field in ("goal", "order", "speaker"):
                value = list(dict.fromkeys(prior + value))
            elif field == "lock":
                # 重复声明不叠加次数，新提出的最低次数仍须满足。
                value = list((Counter(prior) | Counter(value)).elements())
            else:
                raise ValueError("与继承项不一致，若已获准修改，用 --reset " + field + " --because 原因")
        facts[field] = value
    if ("total" in facts and (not math.isfinite(facts["total"]) or facts["total"] <= 0)
            or facts.get("count", 1) < 1 or facts.get("timeline") and "total" not in facts):
        raise ValueError("镜数和总长应为正数，要求连续排稿时须有总长")
    return facts


def make(a, job):
    if sum(bool(x) for x in (a.parent,a.source,a.handoff))>1:
        raise ValueError("父稿只选 --parent 文件、--from 版本或 --handoff 接稿目录")
    packet = a.handoff or project_handoff.recognized(a.parent)
    origin = Job(a.source) if a.source else by_path(a.parent) if a.parent and not packet else None
    parent = a.parent
    inherited, link, target, previous = {}, None, None, {}
    if origin:
        previous, receipt = verify(origin)
        parent = str(origin.full(previous))
        previous = reference_plan.carried(story_links.effective(previous, receipt))
        expected = receipt["full_bytes"]
        link = {"name": origin.name, "receipt": receipt["receipt_id"]}
    elif packet:
        previous,parent,expected,link = project_handoff.receive(packet,a,PERSIST)
        a.seen = None
    previous = story_links.remove(previous, a.drop, a.reset, a.because)
    if link:
        inherited, target = previous["facts"], previous.get("target")
    task = a.task or ("改稿" if parent else "新稿")
    if bool(parent) != (task in ("改稿", "替字")):
        raise ValueError("改稿、替字需要指定本次采用稿。新稿或独立操作不继承旧版本")
    if (a.shots or a.replace or a.voice_authorized) and not parent:
        raise ValueError("限定改动须给父稿")
    if a.partial and not a.shots:
        raise ValueError("只交局部需 --shots 指定授权镜号")
    if a.also:
        if not parent:
            raise ValueError("--also 指定的是原稿里的镜号，须给父稿")
        a.also = spans(numbers(a.also))
    if a.shots:
        a.shots = spans(numbers(a.shots))
    if task == "替字" and not a.replace:
        raise ValueError("替字要给 --replace 旧词 新词")
    if not a.text and not a.file:
        raise ValueError("给当次要求 --text 或 --file")
    if "quote" in (a.reset or ()) and inherited.get("speaker") and "speaker" not in a.reset:
        raise ValueError("改台词序列时须同核说话人，按授权重设 --reset speaker 并重新指定")
    if a.reorder is not None:
        if task!="改稿" or a.shots or a.replace or a.voice_authorized:
            raise ValueError("--reorder 仅限整稿原文调序，不和局改、替字或另改台词混用")
        inherited = continuity.relocated(a.reorder,read_file(parent),inherited)
    facts = inherit(a, inherited)
    continuity.speakers(facts)
    once = {k: getattr(a,k) for k in ONCE if getattr(a,k)}
    old_target = target
    if a.target is not None and not a.target.strip():
        raise ValueError("目标平台为空，未指定时省略 --target")
    target = read.platform_name(a.target or target)
    if link and old_target != target:
        link["old_target"] = old_target or "通用"
    reference_plan.validate(facts,once,target,old_target,inherited,a)
    declared = set(facts)
    missing = discover(parent, facts)
    if packet and declared!=set(facts):
        raise ValueError("接稿目录或原件旁多出未登记的清单，核对后明给 --asks 或 --avoid")
    paths = [p for p in (parent, a.file, a.brief, a.origin, a.adjudicated,
                         facts.get("asks"), facts.get("avoid")) if p]
    paths.extend(facts.get("note", []) + facts.get("asset", []))
    if packet:
        paths.append(link["handoff"])
    hashes = sources(paths)
    if packet and hashes[link["handoff"]]!=previous["sources"][link["handoff"]]:
        raise ValueError("取材时接稿记录发生变化")
    if link:
        if hashes[parent] != expected:
            raise ValueError("采用版本在取材期间发生变化")
        for field in ("asset", "note", "asks", "avoid"):
            if field in inherited and field not in (a.reset or []):
                value = inherited[field]
                for f in (value if isinstance(value,list) else [value]):
                    if hashes[f] != previous["sources"][f]:
                        raise ValueError("继承的原件已变化，核对新授权后重设 "+field+"　"+f)
    statement = a.text or ""
    if a.file:
        statement = (statement + "\n\n" + Path(a.file).read_text(encoding="utf-8-sig")).strip()
    if not statement.strip():
        raise ValueError("当次要求为空")
    goals = facts.get("goal", [])
    given = a.goal or []
    unmapped = shot_targets.inherited_positions(goals,given,previous,
                                                bool(a.shots or a.replace))
    # 只登记本次用于选材的条件下标。已读标记不落盘，不会传给另一位写手。
    current = {k:[i for i,s in enumerate(facts.get(k,[])) if s in (getattr(a,k) or [])]
               for k in ("goal","order","quote","lock","speaker")}
    carry = {k:previous[k] for k in ("links","link_pending","muted") if previous.get(k)}
    return dict(schema=SCHEMA, name=job.name, version=version(), task=task, text=statement,
                parent=parent, origin=link, target=target, facts=facts, once=once, request_file=a.file,
                changed=(a.reset or [])+(a.drop or []), reason=a.because, sources=hashes, absent=missing,
                topics=a.topic or [], current=current, unmapped=unmapped, **carry)


def validate(plan):
    if plan["version"] != version():
        raise ValueError("技能包已更新。show 版本名 --goals 可查旧条件。开新版本，已交稿用 --from，未交稿按原底本和授权重新取材，保留候选")
    check_sources(plan)


def current_facts(plan, field):
    values = plan["facts"].get(field, [])
    picked = plan.get("current", {}).get(field,range(len(values)))
    return [values[i] for i in picked]


def active_goals(plan, related=()):
    """本版指明的目标与原镜已有的有效目标。重排待对或别镜专用的位置不外推。"""
    selected = set()
    for key in ("shots","also"):
        if plan["once"].get(key):
            selected.update(numbers(plan["once"][key]))
    if not selected:
        selected = shot_targets.mentioned(plan["text"])
    selected.update(related)
    current = current_facts(plan,"goal")
    for i,g in enumerate(plan["facts"].get("goal",[])):
        if g in current or i in plan.get("unmapped",()):
            continue
        if any(selected.intersection(ids) for ids in shot_targets.scoped(g)[0]):
            current.append(g)
    return current


def mapped_rows(plan):
    return {shot_targets.named_row(g) for i,g in enumerate(plan["facts"].get("goal",[]))
            if i not in plan.get("unmapped",()) and shot_targets.scoped(g)[0]}-{None}


def whole_hints(plan, text, body, rows):
    """底稿与清单原文另行交给写手。聚焦检索只影响方法，没线索时回到全部依据。"""
    lookup = plan["once"].get("also")
    selected = set(numbers(lookup)) if lookup else set()
    mentioned = shot_targets.mentioned(plan["text"])
    relevant = []
    if body and (selected or mentioned):
        shots = shot_targets.index(deliver.shape(body))
        if selected-shots.keys():
            raise ValueError("--also 的父稿镜号无法定位　"+spans(selected-shots.keys()))
        relevant.extend(line for n,line in shots.items() if n in (selected|mentioned))
    if plan["task"]=="替字":
        return text
    request = plan["text"]
    rest = read.NEGATED.sub("", read.EXCLUDED.sub("",request))
    narrow = revision.focused(request,selected,mentioned,not re.search(r"\w",rest))
    if not body or not narrow:
        all_old = [body,*plan["facts"].get("goal",[]),*plan["facts"].get("order",[]),
                   *plan["facts"].get("lock",[]),*(read.ask_hint(r) for r in rows)]
        if plan["facts"].get("quote"):
            all_old.append("对白")
        return "\n\n".join(dict.fromkeys(filter(None,[text,*all_old])))
    refs = {shot_targets.named_row(g) for g in active_goals(plan)}
    mapped = mapped_rows(plan)
    relevant.extend(read.ask_hint(r) for r in rows if r["id"] in refs or
                    (r["id"] not in mapped and any(set(ids) & (selected|mentioned)
                                                     for ids in shot_targets.scoped(r["quote"])[0])))
    inquiry = "\n\n".join([text,*relevant])
    items = read.methods()
    topics = {key for t in plan["topics"] for key in read.resolve(t,items)}
    topics.update(m.title for m,_ in read.choose([],inquiry,items=items))
    for term in plan["topics"]:
        if not read.resolve(term,items):
            topics.update(m.title for m,_ in read.choose([],term,items=items))
    topics.discard(read.INTENT)
    # 仍有效的旧目标有时包含本次没重说的关系。只补与本次相交的原句。
    new_goals = set(active_goals(plan))
    for goal in plan["facts"].get("goal",[]):
        if goal in new_goals or shot_targets.scoped(goal)[0]:
            continue
        for sentence in re.split(r"[。！？；;\n]",goal):
            if any(m.title in topics for m,_ in read.choose([],sentence,items=items)):
                relevant.append(sentence)
    return "\n\n".join([text,*relevant])


def parent_mark(plan, token):
    """只给已验过回执的同一完整底稿签已读标记。外部原稿和局部摘录始终给出。"""
    if not plan.get("origin") or plan["once"].get("shots") or plan["task"]!="改稿":
        return token
    origin = plan["origin"]["receipt"]
    return token+"-p"+fingerprint([token,origin,plan["sources"][plan["parent"]]])[:16]


def common_mark(plan, token):
    """复用仅限同一包、平台、已核的父稿回执与原件。当前要求、效果和锁定项每次另列。"""
    if not plan.get("origin") or plan["task"]!="改稿":
        return token
    shared = {k:plan["facts"].get(k) for k in ("asks","avoid","asset","note")}
    data = [token,plan["version"],plan["target"],plan["origin"]["receipt"],shared,plan["sources"]]
    return token+"-c"+fingerprint(data)[:16]


def reuse_scope(plan, token):
    """只把确实完整可见的部分折叠。局改取回原镜，不能据局部凭据省去整稿。"""
    if not token or not read.SEEN.fullmatch(token):
        return None,False,False
    if "-p" not in token and "-c" not in token:
        return token,False,False
    head,sep,_ = token.partition("-c")
    common = bool(sep) and common_mark(plan,head)==token
    whole = "-p" in head and parent_mark(plan,head.partition("-p")[0])==head
    if (sep and not common) or not (common or whole) or not read.reuse(read.methods(),token)[0]:
        return None,False,False
    return token,whole,common and bool(plan["once"].get("shots"))


def gather(plan, show=False, goals_only=False, *, seen=None, explain=False, trace=None, footer=None):
    verified, issue = {}, False
    if goals_only and Job(plan["name"]).report.exists():
        try:
            _, verified = verify(Job(plan["name"]))
            plan = story_links.effective(plan, verified)
        except (OSError, ValueError, KeyError, TypeError):
            issue = True
    facts, once = plan["facts"], plan["once"]
    a = read.parser().parse_args([])
    a.task, a.target, a.topics = plan["task"], plan["target"], plan["topics"]
    a.seen, whole_seen, a.reuse_common = reuse_scope(plan, None if show else seen)
    a.explain = explain
    a.template = bool(facts.get("format") not in (None,"通用") or facts.get("mode") in ("白模","仅摄影") or once.get("operation"))
    designs = story_links.selected(plan,once.get("shots")) if a.task=="改稿" else {}
    related = {n for value in designs.values() for n in story_links.indices(value)}
    a.goals = active_goals(plan)
    a.linked = related
    a.linked_goals = [g for g in active_goals(plan,related) if g not in a.goals] if related else []
    a.mapped = mapped_rows(plan)
    a.directive = plan["text"]
    a.muted = plan.get("muted",())
    a.recorded = bool(plan.get("links"))
    a.positions = [g for i,g in enumerate(facts.get("goal",[])) if i not in plan.get("unmapped",())]
    hints = [plan["text"], *a.goals, *current_facts(plan,"order")]
    if designs and once.get("shots"):
        # 旧拍法不等于本次任务。只补有针对性的细项，避免把另一镜的对白、景别等一并展开。
        clues = "\n\n".join([*designs.values(),*a.linked_goals])
        specific = [label for _,_,chosen in read.pick([],clues) for label in chosen]
        a.topics = list(dict.fromkeys([*a.topics,*specific]))
    else:
        hints.extend(designs.values())
    if a.task!="替字":
        hints.extend(current_facts(plan,"lock"))
    if current_facts(plan,"quote"):
        hints.append("对白")
    a.text = "\n\n".join(hints)
    order = {"goal": "效果", "labels": "素材", "quote": "原话", "speaker": "发声人", "lock": "逐字",
             "order": "顺序", "count": "镜数", "total": "总长", "timeline": "连续排稿",
             "mode": "参考模式", "format": "指定格式", "reference": "参考职责与对应",
             "untimed": "无时码", "shot_seconds": "每镜秒数"}
    summary = [label+" "+("、".join(facts[k]) if isinstance(facts[k],list) else str(facts[k]))
               for k,label in order.items() if k in facts]
    rows = ["版本 "+plan["name"]+"　"+a.task+"　"+(a.target or "通用")]
    if once.get("reorder"):
        rows.append("只调序，旧镜号依次为 "+once["reorder"]+"。保留字句和镜长，按新位置重核呼应。")
    if show and not goals_only and Job(plan["name"]).report.exists():
        rows.append(f'以下是开稿时的材料。看交稿时补记的要求、设计和新位置用 scripts/video.py show "{plan["name"]}" --goals。')
    if show or plan.get("request_file"):
        rows.append("本次原话　"+plan["text"])
    if show and not goals_only and plan.get("topics"):
        # 交还上一位写手的取材依据。它不代表已经证实，更不随 --from 继承。
        items = read.methods()
        notes = [t for t in plan["topics"] if not read.resolve(t,items)]
        if notes:
            rows.append("取材补述，回原件核实，不新增授权　"+" / ".join(notes))
    if plan.get("origin"):
        rows.append("沿用 "+plan["origin"]["name"]+" 的已定要求，本次授权另算。")
        if "adopted" in plan["origin"]:
            rows.append("项目记录的采用依据　"+plan["origin"]["adopted"])
        if plan["origin"].get("old_target"):
            rows.append("从 "+plan["origin"]["old_target"]+" 换到 "+a.target+"，核对素材职责、台词与发声人、音效、语气、字幕标记和原定效果。")
    if plan.get("changed"):
        rows.append("本次重设 "+"、".join(plan["changed"])+"　"+(plan["reason"] or "撤回写手设计"))
    if facts.get("goal") and (len(facts["goal"])>1 and goals_only or
            a.task=="改稿" and not once.get("shots") and not once.get("replace")):
        summary[0] = "效果 "+" / ".join(f"G{i} {g}" for i,g in enumerate(facts["goal"],1))
    if summary:
        rows.append("　".join(summary))
    if stale := shot_targets.goal_note(facts.get("goal",[]),plan.get("unmapped",())):
        rows.append(stale)
    if goals_only or a.task=="改稿":
        rows.extend(story_links.describe(plan,None if goals_only else once.get("shots"),detail=goals_only))
    if once.get("shots"):
        if goals_only:
            rows.append("本次只改镜 "+once["shots"]+"，不授权下一版。")
    elif once.get("also"):
        rows.append("选方法时补看原镜 "+once["also"]+"，改动范围按原话。")
    if (not goals_only and a.task=="改稿" and not once.get("shots")
            and revision.LIMIT.search(plan["text"]) and shot_targets.mentioned(plan["text"])):
        rows.append("未限定可改行。若只准改指定镜头，按授权用 --shots 另起版本，仍可交整稿。")
    if facts.get("mode") in ("白模","仅摄影"):
        rows.append("白模按交接卡核站位、机位、动线、切点和角色对应。" if facts["mode"]=="白模"
                    else "只借点名的摄影维度。主体动作、站位、节奏和切点照原要求。")
    if once.get("voice_authorized"):
        rows.append("本次已获准改发声内容，不传给下一版。")
    if once.get("replace"):
        rows.append("只替换　"+" → ".join(once["replace"]))
    if once.get("brief"):
        rows.append("本次需严格审。依据　"+once["brief"])
    if goals_only:
        at = verified.get("at",[])
        if issue:
            rows.append("本版交稿记录无法核对，只列取材条件。")
        if at:
            rows.append("本版交稿另标的回看位置　"+" / ".join(at))
        if facts.get("asks"):
            rows.append("另有历史清单　"+facts["asks"])
            refs = {shot_targets.named_row(g) for g in [*facts.get("goal",[]),*at]}-{None}
            if refs:
                path = facts["asks"]
                if Path(path).is_file() and sha(read_file(path))==plan["sources"].get(path):
                    entries, _ = deliver.parse_asks(path)
                    rows.extend(r["id"]+" "+r["quote"] for r in entries if r["active"] and r["id"] in refs)
                else:
                    rows.append("清单已变化或缺失，未引用原文。")
        if "links" in verified or "goal_pending" in verified:
            rows.append("已合入交稿时的记录。设计供参考，实际采用、实投与原件状态另核。")
        else:
            rows.append("仅为取材时登记的要求。实际采用、实投与原件状态另核。")
        return "\n".join(rows)
    if a.reuse_common:
        rows.append("沿用本轮同一底稿的共用文字、清单、补件和操作说明。已核原件，缺上下文用 show "+plan["name"]+" 重取。")
    elif seen and not a.seen:
        rows.append("已读标记不适用，重新给出本次材料。")
    context_at = len(rows)
    if once.get("shots"):
        a.parent, a.shots, a.also = Path(plan["parent"]), once["shots"], once.get("also")
        for field in ("asks", "avoid", "note", "asset"):
            setattr(a, field, facts.get(field))
    else:
        body = ""
        if plan["parent"]:
            source = Path(plan["parent"])
            body = source.read_text(encoding="utf-8-sig")
            if whole_seen:
                rows.append("本轮已读同一底稿，已核回执和全文，清单照列。缺上下文用 show "+plan["name"]+"，补原镜加 --more 镜号。")
                wanted = shot_targets.mentioned(plan["text"])
                if once.get("also"):
                    wanted.update(numbers(once["also"]))
                if wanted:
                    rows.extend(m[0] for m in deliver.shape(body) if int(m["num"]) in wanted)
            else:
                rows.append("整稿取材　"+source.name+"\n"+body)
        notes,current = read.originals(rows,facts.get("asks"),facts.get("note"),facts.get("avoid"),body)
        a.text = whole_hints(plan,"\n\n".join([a.text,*notes]),body,current)
        if facts.get("asset"):
            a.text += "\n\n素材"
    tokens = []
    header = [read.run(a,managed=True,receipt_out=tokens,trace=trace)]
    if not a.reuse_common:
        header.extend("素材原件　"+f for f in facts.get("asset", []) if show or plan.get("origin") or not once.get("shots"))
    rows[context_at:context_at] = header
    # 命令和标记只能在最后一页整行出现。补读、查条件不提供交付标记。
    end = rows if footer is None else footer
    job = Job(plan["name"])
    if tokens:
        end.append(read.receipt_line(common_mark(plan,parent_mark(plan,tokens[0]))))
    if job.report.exists():
        end.append(f'已有交付，复核用 scripts/video.py verify "{job.name}"。若已采用，续改用 start 新版本 --from "{job.name}"，另给本次要求和授权范围。')
        return "\n".join(rows)
    suggested = (job.root/"候选.txt").as_posix()
    arg = "--prompt"
    delivery = "候选写整稿，交整稿"
    if once.get("shots"):
        delivery = "候选只写获准镜头的整行，"+("只交这些行" if once.get("partial") else "自动合回交整稿")
        if not once.get("partial"):
            arg = "--patch"
        rows.append(f'补看别镜用 scripts/video.py show "{plan["name"]}" --more 镜号，不扩大授权。')
    if facts.get("asks"):
        rows.append('写完才定位置，可在下面命令末加 --at "2,5:R3" 分别核两处，或 --at "2-5:R3" 合看一段。用实际镜号和要求编号。')
    if designs:
        end.append("已有设计沿用。重排核后加 --map D1=2,8，换拍法使旧联系失效才加 --drop D1，用实稿编号。")
    if a.task in ("新稿","改稿") and not once.get("shots"):
        if not facts.get("goal"):
            end.append('尚未单列用户要的效果。有明确原意就给下条命令加 --goal "用户希望观众感受到什么"，别混入自选拍法。')
        end.append('分开改会丢的设计加 --link "2-4,8:哪一眼或哪一声让前后联系成立"。按实稿写，可重复，没关联就省略。')
    end.append(f'{delivery}。另存到下列路径，重名另取。加 --preview 预检，核完去掉再交。scripts/video.py finish "{job.name}" {arg} "{suggested}"')
    return "\n".join(rows)


def tail_code(plan):
    return fingerprint(["材料末页",plan])[:12]


def packet(plan, a, text, job, footer):
    """续页只重建本次材料，不让写手每页重新输入原话和清单。"""
    if (plan["paged"] or len(text.encode())>a.page_bytes) and footer and \
            f'scripts/video.py finish "{job.name}"' in footer[-1]:
        footer[-1] += " --pages "+tail_code(plan)
    result = read.paginate(text,a,"\n".join(footer))
    # 仅替换程序自己的页尾，不处理材料里的文字。
    lead,sep,tail = result.rpartition("\n〔尚有内容，保留原参数续取 ")
    if sep and "\n" not in tail:
        more = f'scripts/video.py {a.command} "{job.name}" '
        if a.page_bytes != read.PAGE_BYTES:
            more += f"--page-bytes {a.page_bytes} "
        if a.command=="show" and a.changes:
            more += "--changes "
        if a.command=="start":
            if a.seen and read.SEEN.fullmatch(a.seen):
                more += "--seen "+a.seen+" "
            if a.explain:
                more += "--explain "
        result = lead+"\n〔尚有内容，续取 "+more+tail
    return result


def resume(a, job):
    plan = job.load()
    footer = []
    if a.goals:
        text = gather(plan, show=True, goals_only=True)
    else:
        validate(plan)
        if a.changes:
            if plan["task"]!="改稿":
                raise ValueError("逐行对照用于有父稿的改稿")
            verify(job,plan["version"],fresh=True)
            text = revision.compare(read_file(plan["parent"]).decode("utf-8-sig"),
                                    read_file(job.full(plan)).decode("utf-8-sig"),detail=True)
        elif a.more:
            shots = plan["once"].get("shots")
            if not plan["parent"]:
                raise ValueError("没有可补看的父稿")
            view = take(plan["parent"], shots or a.more, asks=plan["facts"].get("asks"),
                        avoid=plan["facts"].get("avoid"))
            text = view.more(a.more,limited=bool(shots))
        else:
            text = gather(plan, show=True, footer=footer)
        validate(plan)
    print(read.paginate(text,a) if a.goals or a.more else packet(plan,a,text,job,footer))


def start(a, job):
    footer = []
    if a.seen and not read.SEEN.fullmatch(a.seen):
        # 不把损坏的字符串写到续页命令。提示留在分页内容之外，后页摘要才一致。
        a.seen = None
        print("已读标记不完整，按未读重取。")
    if a.page>1 and not a.text and not a.file:
        # 允许照抄短命令，不接受在续页参数里悄悄加新条件。
        allowed = {"name","command","page","page_bytes","expect","seen","explain"}
        if any(v is not None and v is not False for k,v in vars(a).items() if k not in allowed):
            raise ValueError("续页按页尾命令取，不在中途换条件")
        plan = job.load()
        validate(plan)
        text = gather(plan,seen=a.seen,explain=a.explain,footer=footer)
        validate(plan)
        print(packet(plan,a,text,job,footer))
        return
    spec = make(a, job)
    trace = {"offered":{}}
    body = gather(spec,seen=a.seen,explain=a.explain,trace=trace,footer=footer)
    spec.update(trace)
    with job.writing():
        validate(spec)
        if job.spec.exists():
            prior = job.load()
            spec["paged"] = prior.get("paged")
            if prior != spec:
                raise ValueError("版本名已占用，原记录保留。用 show 续接或换新版本")
        else:
            if job.file.exists() or job.report.exists() or job.whole.exists():
                raise ValueError("版本名已使用，保留原稿，另起版本")
            if a.page!=1:
                raise ValueError("新任务从第一页取材")
            spec["paged"] = len(body.encode()) > a.page_bytes
            if a.seen and not spec["paged"]:
                # 沿用标记可能把多页压成一页。换助手需重取，仍须拿到完整底稿的末页。
                expanded = gather(spec,show=True,footer=[])
                spec["paged"] = len(expanded.encode())>a.page_bytes
        text = packet(spec,a,body,job,footer)
        if not job.spec.exists():
            reserve_json(job.spec, {"id":fingerprint(spec), "plan":spec})
    print(text)


def legacy(report, a, plan, draft):
    """仅用户选中的本地即梦格式另核格式，统一入口不把这些条件带给其他模型。"""
    once = reference_plan.parameters(plan)
    args = [sys.executable, "-B", "-X", "utf8", str(HERE/"check_prompt.py"), "--prompt", str(draft)]
    for k in ("baseline", "labels", "total", "asks", "avoid", "partial"):
        value = getattr(a, k)
        if value is not None and value is not False:
            args += ["--" + k] + ([] if value is True else [str(value)])
    for k in (*LEGACY, "operation"):
        if k in once:
            args += ["--task" if k == "operation" else "--" + k.replace("_","-")]
            if once[k] is not True:
                args.append(once[k])
    proc = subprocess.run(args, capture_output=True, encoding="utf-8", timeout=75)
    if not proc.stdout:
        raise ValueError("即梦格式检查未运行完成　"+proc.stderr[:200])
    result = json.loads(proc.stdout)
    report["format"] = result.get("effective_format", "即梦")
    # 留存检查器实际结果，供旧的告警复盘和交付检查用。通用核对仍单独报告。
    report["legacy"] = {k:result[k] for k in ("summary","effective_format","task","revision",
                        "checked_sha256","delivered_sha256","ok","stats","warnings","errors","checked") if k in result}
    for k in ("antipatterns","adjudicated_ids","mode","rewrite_authorized","asks_file",
              "hint_types","length_comparison","adjudicated","stats"):
        if k in result:
            report[k] = result[k]
    report["warnings"].extend(result.get("warnings", []))
    if proc.returncode or not result.get("ok"):
        report["errors"].extend(result.get("errors") or ["即梦格式检查未完成"])
    else:
        if any(result.get(k) != report[k] for k in ("checked_sha256", "delivered_sha256")):
            report["errors"].append("两种检查生成的整稿或交付正文不同，核对空行与合稿")
        report["checked"].append("即梦格式　"+str(report["format"]))


def evaluate(job, plan, a):
    """在内存中核对准确的局部和整稿，未通过不发布任何正文。"""
    moves = story_links.mapping(a.map)
    review = story_links.mapped_plan(story_links.extra_goals(plan,a.goal),moves)
    facts, once = review["facts"], plan["once"]
    raw = read_file(a.prompt)
    params = deliver.parser().parse_args(["--prompt",str(a.prompt)])
    params.baseline = Path(plan["parent"]) if plan["parent"] else None
    params.platform = plan["target"] or "通用"
    params.previous = (plan.get("origin") or {}).get("old_target")
    params.task = once.get("operation", plan["task"])
    for k in ("labels","order","quote","goal","lock","timeline","total","asks","avoid"):
        if k in facts:
            setattr(params, k, Path(facts[k]) if k in ("asks","avoid") else facts[k])
    params.shot_seconds = facts.get("shot_seconds")
    params.mode = facts.get("mode")
    params.current_quotes = current_facts(plan,"quote")
    params.shots, params.edit = facts.get("count"), once.get("shots")
    params.partial = once.get("partial", False)
    params.voice_authorized = once.get("voice_authorized", False)
    params.replace = once.get("replace")
    params.unmapped = review.get("unmapped", [])
    params.attention = sorted(shot_targets.mentioned(plan["text"]))
    params.at = a.at
    full = raw
    if params.partial:
        view = take(params.baseline, params.edit, asks=params.asks, avoid=params.avoid)
        full = view.merge(raw,view.key,params.voice_authorized,target=params.platform,previous=params.previous)
    use_local = reference_plan.legacy(plan,full)
    report = deliver.check(params,reorder=once.get("reorder"),
                           local_operation=once.get("operation") if use_local else "通用")
    if report["evidence"]["prompt_bytes"] != sha(raw):
        raise ValueError("候选稿在检查期间变化")
    if report["checked_sha256"] != sha(deliver.normalized(full.decode("utf-8-sig"))):
        raise ValueError("实际合回版本有变化")
    report["job"] = job.name
    report["plan_id"] = fingerprint(plan)
    report["evidence"]["plan"] = report["plan_id"]
    report["file_bytes"], report["full_bytes"] = sha(raw), sha(full)
    if use_local:
        legacy(report, params, plan, a.prompt)
    if not report["errors"]:
        story_links.record(review, report, full, a.link, moves, a.drop)
        if a.goal:
            report["goal_pending"] = review.get("unmapped",[])
        if report.get("links") or moves or a.goal or a.drop:
            keys = ("links","link_pending","goals","goal_pending","muted","retired_designs")
            report["evidence"]["relations"] = fingerprint({k:report[k] for k in keys if k in report})
    if not once.get("brief") and (a.review or a.independent):
        raise ValueError("严格审在取材时给 --brief 绑定原始要求")
    if once.get("brief"):
        params.brief = Path(once["brief"])
        params.review, params.independent = a.review, a.independent
        if use_local:
            if a.review and a.independent:
                import verify_delivery
                opts = argparse.Namespace(prompt=str(a.prompt), partial=params.partial,
                         requirements=str(params.brief), review=str(a.review),
                         independent_review=str(a.independent), output_scope="affected" if params.partial else "complete",
                         output=None, response=None, baseline=plan["parent"])
                detail = verify_delivery.evaluate(opts)
                if not detail.get("ready") or detail.get("checked_sha256") != report["checked_sha256"]:
                    report["errors"].extend(detail.get("errors") or ["即梦严格审结果或正文不一致"])
                report["strict"] = {k:detail[k] for k in ("ready","summary","checked_sha256",
                                     "requirements_sha256","quality_evidence","output_scope") if k in detail}
                report.update(kind="full",requirements_sha256=detail.get("requirements_sha256"),
                              author=sha(read_file(a.review)), independent=sha(read_file(a.independent)))
            else:
                report.update(kind="precheck")
        else:
            deliver.strict_review(report, params)
    if raw != read_file(a.prompt):
        raise ValueError("核对后候选稿变化")
    draft_focus.apply(review,full,report,a.checked,origin=plan)
    if plan["task"]=="改稿":
        attention = set(params.attention)
        for target in report.get("goal_targets",[]):
            if target["source"]=="本次":
                attention.update(numbers(target["range"]))
        changes = revision.compare(read_file(plan["parent"]).decode("utf-8-sig"),
                                   full.decode("utf-8-sig"),attention)
        report["changes"] = changes
    report["ready"] = not report["errors"] and report["kind"] != "precheck" and not report.get("resume")
    report["summary"] = ("文字核对通过" if report["ready"] else "尚未交付")+(
        f"（{len(report['errors'])} 处错误，{len(report['warnings'])} 处提醒，正文 {report['delivered_sha256'][:8]}）")
    if report.get("resume"):
        pending = list(dict.fromkeys(item["name"] for item in report["draft_focus"] if item["check"]))
        report["summary"] += "　待回看 "+str(len(pending))+" 类（"+"、".join(pending)+"），核对后才能交稿"
    if report["kind"]=="precheck":
        report["summary"] += "　尚待作者与独立复核"
    return raw, full, report


def candidate(job, plan, a):
    """仅改几行但要交整稿时，在本机按原件合回。作者不用再抄其余镜头。"""
    if not a.patch:
        return evaluate(job, plan, a)
    scope = plan["once"]
    if not scope.get("shots") or scope.get("partial"):
        raise ValueError("--patch 仅用于已指定镜号且交整稿的局改。其余情况用 --prompt")
    view = take(plan["parent"], scope["shots"], asks=plan["facts"].get("asks"),
                avoid=plan["facts"].get("avoid"))
    patch = read_file(a.patch)
    whole = view.merge(patch, view.key, scope.get("voice_authorized",False),
                       target=plan.get("target"),previous=(plan.get("origin") or {}).get("old_target"))
    with TemporaryDirectory(prefix="video-check-") as tmp:
        a.prompt = Path(tmp)/"merged.txt"
        newfile(a.prompt, whole)
        changed = evaluate(job, plan, a)
    if read_file(a.patch) != patch:
        raise ValueError("局部候选在合稿期间变化")
    return changed


def finish(a, job):
    plan = job.load()
    validate(plan)
    if (a.pages or plan["paged"]) and a.pages!=tail_code(plan):
        raise ValueError(f'多页材料未带本版末页标记。按上一页继续，缺上下文用 scripts/video.py show "{job.name}" 从头取，再用末尾的 finish 命令')
    src = a.prompt or a.patch
    if any(src.resolve() == x.resolve() for x in (job.file, job.whole, job.report, job.spec)):
        raise ValueError("候选文件与交付位置重合，请用单独的候选路径")
    raw, full, report = candidate(job, plan, a)
    if a.preview and report["ready"]:
        # 不写交付稿、不出回执。预检不能充当交付检查或独立审阅。
        if a.json:
            print(json.dumps(dict(report,ready=False,preview=True,can_finish=True),ensure_ascii=False))
        else:
            print("仅预检，未保存交付。核完改动、提醒和原意，再去掉 --preview 交稿。")
            print(report["summary"])
            details(job, report, preview=True)
        return 0
    if not report["ready"]:
        if a.preview:
            report.update(preview=True,can_finish=False)
        if a.json:
            print(json.dumps(report,ensure_ascii=False))
        else:
            print(("仅预检，未保存交付。" if a.preview else "")+report["summary"])
            if report["kind"] == "precheck":
                print("严格审待作者和独立复核。",report.get("binding", ""))
            for line in report["errors"]+report["warnings"]:
                print(line)
            if report.get("resume"):
                print("成稿补查。对照原意核以下变化与新增处，别为提示加戏。")
                print(*draft_focus.lines(report["draft_focus"]),sep="\n")
                print("不需要改就给原 finish 命令加 "+report["resume"]+"。改过稿则重新核。")
        return 1
    if report.get("package_id") != plan["version"]:
        raise ValueError("技能包变化或未通过版本核对")
    report["receipt_id"] = fingerprint(report)
    with job.writing():
        if job.load() != plan:
            raise ValueError("任务记录变化")
        if job.report.exists() or job.file.exists() or job.whole.exists():
            raise ValueError("此版本已有交付或未完成的写入，不覆盖。用 verify 核对，改稿另起版本")
        validate(plan)
        if plan["once"].get("partial"):
            newfile(job.whole,full)
        newfile(job.file,raw)
        reserve_json(job.report,report)
        _, verified = verify(job, version(), fresh=True)
        result(job, verified, a.json)
    return 0


def result(job, report, as_json):
    if as_json:
        print(json.dumps(dict(report, file=str(job.file), path=str(job.report)),ensure_ascii=False))
        return
    print(report["summary"],str(job.file))
    if report.get("strict") or report.get("legacy"):
        print((report.get("strict") or report["legacy"])["summary"])
    details(job,report)


def details(job,report,*,preview=False):
    if changes := report.get("changes"):
        print("实际改动　"+changes["where"]+"。交给用户前核对原意、已认可效果和前后呼应，允许换拍法。")
        print(*changes["preview"],sep="\n")
        if changes["more"]:
            if preview:
                print("仅显示部分。先与原件逐项对照。")
            else:
                print(f'以上只列部分。逐行对照用 scripts/video.py show "{job.name}" --changes')
    elif "changes" in report:
        print("与底稿正文相同，核对是否已回应本轮要求。")
    if report.get("draft_focus") and not report.get("focus_confirmed"):
        print("交付前回看新增处")
        print(*draft_focus.lines(report["draft_focus"]),sep="\n")
    if report.get("action_pairs"):
        print(*draft_focus.action_lines(report["action_pairs"]),sep="\n")
    if report.get("revisit"):
        print("词面没认出　"+"、".join(report["revisit"])+"。核画面或声音是否已做到，不要求补词。")
    for line in shot_targets.followup(report):
        print(line)
    if report.get("retired_designs"):
        print("本次撤回设计　"+"、".join(report["retired_designs"]))
    if report.get("links") and report["task"]!="替字":
        focus = set(report["link_review"]+report["link_pending"])
        visible = {d:v for d,v in report["links"].items() if d in focus}
        print(*story_links.describe(dict(report,links=visible)),sep="\n")
    for s in report["warnings"]:
        print("待核　"+s)


def paging(p):
    p.add_argument("--page",type=int,default=1)
    p.add_argument("--page-bytes",type=int,default=read.PAGE_BYTES,help="截断时调小，从第一页重新取")
    p.add_argument("--expect")


def parser():
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    subs=p.add_subparsers(dest="command",required=True)
    opts={}
    for op in ("start","show","finish","verify"):
        cmd=opts[op]=subs.add_parser(op,allow_abbrev=False)
        cmd.add_argument("name",help="本次稿件版本名，不带路径和扩展名")
        if op in ("start","show"):
            paging(cmd)
        else:
            cmd.add_argument("--json",action="store_true")
    h=subs.add_parser("handoff",allow_abbrev=False,help="核对已采用的本机稿，向获准项目目录另存接稿文件")
    h.add_argument("name")
    h.add_argument("--to",type=Path,required=True,help="已获准写入的项目目录")
    h.add_argument("--adopted",required=True,help="用户确认这版的原话或制作记录位置")
    h.add_argument("--goal",action="append",help="只补交稿后新确认的效果，随项目带走，不改原交稿")
    s=opts["start"]
    s.add_argument("--task",choices=["新稿","改稿","替字","操作"])
    s.add_argument("--text")
    s.add_argument("--target", help="按实际入口和模型填写。指定本地旧模板另加 --format")
    s.add_argument("--topic", action="append", help="补取具体方法或描述一条画面关系，可重复。仅供检索")
    s.add_argument("--seen",help="只在本轮仍完整可见时沿用短方法、同一已交底稿或共用材料。不随版本继承")
    s.add_argument("--explain",action="store_true",help="列出方法的命中线索")
    s.add_argument("--from",dest="source",help="用户点名的已交本机稿件版本")
    s.add_argument("--handoff",type=Path,help="另一台电脑的已采用版本接稿目录或接稿.json")
    for name in ("parent","file","asks","avoid","brief","origin","adjudicated"):
        s.add_argument("--"+name,type=path)
    for name in ("asset","note"):
        s.add_argument("--"+name,type=path,action="append")
    s.add_argument("--reorder",help="只调序，按新次序列全旧镜号，如 2,1,3")
    s.add_argument("--speaker",action="append",help="明确的台词序号和发声人，如 1:店员，可重复")
    for name in ("lock","quote","order"):
        s.add_argument("--"+name,action="append")
    s.add_argument("--goal",action="append",help="沿用效果。7,17:分别核，7-10:R3 一段合看清单 R3。只示意位置，不锁词")
    s.add_argument("--shots",help="本次获准改动哪些镜头")
    s.add_argument("--also",help="补看原镜号。整稿修改时用于选方法，不代替 --shots 的授权保护")
    s.add_argument("--labels")
    s.add_argument("--count",type=int,help="明确规定成稿镜头数量时使用")
    s.add_argument("--total",type=float)
    s.add_argument("--replace",nargs=2)
    s.add_argument("--reset", choices=PERSIST, action="append", help="本次获准撤销或重设的继承项")
    s.add_argument("--drop",action="append",help="只撤父稿单项，如 G2（第二条效果，需 --because）或 D1（写手设计）")
    s.add_argument("--because", help="与 --reset 或 --drop 一起给出用户的改动依据")
    for name in ("timeline","voice-authorized","partial","untimed","rewrite-authorized"):
        s.add_argument("--"+name,action="store_true")
    s.add_argument("--operation",choices=("生成","延长","编辑","衔接","修订"))
    s.add_argument("--mode",choices=reference_plan.MODES,help="全量白模或仅借摄影")
    s.add_argument("--format",choices=reference_plan.FORMATS,help="有明确交付模板才指定")
    s.add_argument("--reference",action="append",help="已确认的参考职责、角色对应或时长来源，可重复")
    s.add_argument("--reference-checked",action="store_true",help="仅本轮，变更后已逐项核过沿用的参考事实")
    s.add_argument("--shot-seconds")
    s.add_argument("--negative-exception")
    scope = opts["show"].add_mutually_exclusive_group()
    scope.add_argument("--goals", action="store_true", help="只看已登记原话与条件，不重新验证原件")
    scope.add_argument("--more", help="按本次取材的同一份原稿单独补看镜号")
    scope.add_argument("--changes",action="store_true",help="已核改稿与原底稿的实际变动，按行展开")
    f = opts["finish"]
    f.add_argument("--preview",action="store_true",help="只在内存预检，查看变动与提醒，保留本次版本供修订后交稿")
    draft = f.add_mutually_exclusive_group(required=True)
    draft.add_argument("--prompt", type=Path, help="实际要交付的全文或授权行")
    draft.add_argument("--patch", type=Path, help="仅输入获准镜头整行，自动合回并交完整稿")
    f.add_argument("--goal",action="append",help="补记本次用户已明确、开稿还没列的效果，不含自拟拍法")
    f.add_argument("--link",action="append",help="跨镜设计，如 2-4,8:两段为什么要一起看。可重复，只供联读")
    f.add_argument("--map",action="append",help="核对新稿后重标位置，如 D1=2-4,9 或 G2=1")
    f.add_argument("--drop",action="append",help="交稿时撤不再适用的写手设计，如 D1。不能从这里取消用户效果")
    f.add_argument("--pages",help="多页时沿用材料末尾给出的完整命令")
    f.add_argument("--checked",help="本次新增处已对照原件看过。仅在工具返回补查内容时使用")
    f.add_argument("--review",type=Path)
    f.add_argument("--independent",type=Path)
    f.add_argument("--at",action="append",help="本版才定的回看位置，如 2,5:R3 或 2-5:辨认动机，可重复。不改原条件")
    return p


def main():
    a=parser().parse_args()
    job=Job(a.name)
    if a.command=="start":
        start(a,job)
    elif a.command=="show":
        resume(a, job)
    elif a.command=="finish":
        return finish(a,job)
    elif a.command=="handoff":
        version()
        target = project_handoff.export(job, a.to, a.adopted, PERSIST, a.goal)
        print("已另存整稿和接稿依据，项目原件另核。下次用 start 新版本 --handoff",json.dumps(str(target),ensure_ascii=False))
    elif a.command=="verify":
        _,report=verify(job,version(),fresh=True)
        result(job,report,a.json)
    return 0


if __name__=="__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, AttributeError, RuntimeError, subprocess.SubprocessError) as exc:
        if "--json" in sys.argv[1:]:
            print(json.dumps({"ready":False,"errors":[str(exc)]},ensure_ascii=False))
            sys.exit(1)
        sys.exit("视频稿未完成　"+str(exc))
