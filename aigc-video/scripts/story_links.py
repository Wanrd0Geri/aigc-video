"""随交稿保留跨镜设计。G 对应本版的已定效果，D 只表示写手的设计，均不授权改镜。"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re

import shot_targets
from scene import HEAD, lines, numbers, spans


def effective(plan, receipt):
    """本机续写、看要求、换机三个入口都从同一份已核交稿取最终位置。"""
    out = dict(plan)
    if "goal_pending" in receipt:
        out["facts"] = dict(plan["facts"], goal=receipt["goals"])
        out["unmapped"] = receipt["goal_pending"]
    for field in ("links","link_pending","muted"):
        if field in receipt:
            out[field] = receipt[field]
    return out


def remove(previous, drops, resets, because):
    """只变动点名项，留下其余完整条件和旧位置是否可信的状态。"""
    if not drops:
        if previous and "goal" in (resets or ()):
            old = set(previous.get("unmapped",()))
            withdrawn = [g for i,g in enumerate(previous["facts"].get("goal",())) if i not in old]
            return dict(previous,muted=retired(previous,withdrawn))
        return previous
    if not previous:
        raise ValueError("--drop 需要有记录的父稿")
    links = dict(previous.get("links",{}))
    goals = previous["facts"].get("goal",[])
    withdrawn = set()
    ignored = []
    for code in drops:
        if code in links:
            value = links.pop(code)
            if code not in previous.get("link_pending",()):
                ignored.append(value)
        elif re.fullmatch(r"G[1-9]\d*",code) and 1<=int(code[1:])<=len(goals):
            if "goal" in (resets or []):
                raise ValueError("撤单个效果不要同时重设整组")
            if not (because or "").strip():
                raise ValueError("撤销已定效果须给 --because 用户变更依据")
            withdrawn.add(int(code[1:])-1)
        else:
            raise ValueError("父稿未找到该项 "+code+"，核对 show 版本名 --goals")
    if len(set(drops))!=len(drops):
        raise ValueError("请勿重复撤销同一项")
    facts = dict(previous["facts"])
    keep = [i for i in range(len(goals)) if i not in withdrawn]
    if withdrawn:
        facts.pop("goal")
        if keep:
            facts["goal"] = [goals[i] for i in keep]
    old = set(previous.get("unmapped",()))
    ignored.extend(g for i,g in enumerate(goals) if i not in old and
                   (i in withdrawn or "goal" in (resets or ())))
    return dict(previous,facts=facts,links=links,muted=retired(previous,ignored),link_pending=[
        d for d in previous.get("link_pending",()) if d in links],
        unmapped=[n for n,i in enumerate(keep) if i in old])


def retired(previous, values):
    """只保留取消的数字范围，防止相似词重新猜出同一对。显式点名仍可联读。"""
    positions = set(previous.get("muted",()))
    for value in values:
        ids = indices(value)
        if len(ids)>1:
            positions.add(spans(ids))
    return sorted(positions)


def indices(value):
    groups,_ = shot_targets.scoped(value)
    return {n for group in groups for n in group}


def selected(record, shots=None):
    """只联读直接相交的一层。待重对的旧编号不参与检索。"""
    picked = set(numbers(shots)) if shots else None
    return {d:s for d,s in record.get("links",{}).items()
            if d not in record.get("link_pending",()) and
            (picked is None or picked.intersection(indices(s)))}


def describe(record, shots=None, *, detail=False):
    links = selected(record,shots)
    stale = record.get("link_pending",())
    if links:
        yield "写手设计，可换，不扩大授权。拿掉解释按原速看，中间来得及吗，观众凭哪一眼或哪一声看懂联系？　"+" / ".join(k+" "+v for k,v in links.items())
    if stale:
        labels = (d+" "+record["links"][d] if detail or not shots else d for d in stale)
        yield "设计位置待对，按戏点核后用 --map 重标　"+" / ".join(labels)


def parse(value, *, design=True):
    groups,why = shot_targets.scoped(value)
    if not groups or (design and sum(map(len,groups))<2) or not why.strip():
        raise ValueError("联读写成 2-4,8:两处合起来能看懂什么。单镜效果用 --goal 或 --at")
    all_ids = [n for group in groups for n in group]
    if len(set(all_ids))!=len(all_ids):
        raise ValueError("同一条关联的镜段重复或重叠")
    return ",".join(spans(g) for g in groups)+":"+why.strip()


def mapping(values):
    result = {}
    for arg in values or ():
        code,sep,pos = arg.partition("=")
        if not sep or not re.fullmatch(r"[DG][1-9]\d*",code) or code in result:
            raise ValueError("位置写成 --map D1=2-3,8 或 --map G1=2，不重复")
        numbers(pos)
        result[code] = pos
    return result


def extra_goals(plan, additions):
    """写完才补记的用户效果仍进同一份清单，和回看位置、设计分别记录。"""
    if not additions:
        return plan
    if plan["task"] not in ("新稿","改稿") or any(not g.strip() for g in additions):
        raise ValueError("只在创作稿中补记非空的用户效果")
    goals = list(plan["facts"].get("goal",()))
    for value in additions:
        if value.strip() not in goals:
            goals.append(value.strip())
    return dict(plan,facts=dict(plan["facts"],goal=goals))


def mapped_plan(plan, moves):
    """只在本次复核中替换位置。原委托、回执绑定及位置以外的要求不变。"""
    ids = [int(k[1:])-1 for k in moves if k.startswith("G")]
    if not ids:
        return plan
    goals = list(plan["facts"].get("goal",()))
    for i in ids:
        if i>=len(goals):
            raise ValueError("找不到对应的已定效果 G"+str(i+1))
        old,text = shot_targets.scoped(goals[i])
        if not text or (old and len(old)!=len(shot_targets.ranges(moves[f"G{i+1}"]))):
            raise ValueError("重标位置不能合并独立落点或丢弃目标，若目标变更按新授权开版")
        goals[i] = parse(moves[f"G{i+1}"]+":"+text,design=False)
    return dict(plan,facts=dict(plan["facts"],goal=goals),
                unmapped=[i for i in plan.get("unmapped",[]) if i not in ids])


def bodies(data):
    """原稿或成稿无法按单行唯一定位时，不按行号猜。"""
    try:
        raw,index,_ = lines(data)
    except ValueError:
        return {}
    return {n:HEAD.fullmatch(raw[i].rstrip("\r\n"))["body"].strip() for n,i in index.items()}


def unique_moves(old, new):
    before,after = defaultdict(list),defaultdict(list)
    for n,s in old.items():
        before[s].append(n)
    for n,s in new.items():
        after[s].append(n)
    return {ns[0]:after[s][0] for s,ns in before.items() if len(ns)==len(after[s])==1}


def shifted(value, match):
    groups,text = shot_targets.scoped(value)
    updated = []
    for group in groups:
        ids = [match.get(n) for n in group]
        if None in ids or ids!=list(range(ids[0],ids[0]+len(ids))):
            return None
        updated.append(spans(ids))
    return ",".join(updated)+":"+text


def record(plan, report, full, additions, moves, drops):
    """按合回稿检查位置。未获用户确认的设计永远不写进效果或锁定项。"""
    if not (plan.get("links") or plan.get("muted") or additions or moves or drops):
        return
    if (additions or moves or drops) and plan["task"] not in ("新稿","改稿"):
        raise ValueError("仅创作稿可登记或重标设计")
    if drops:
        if any(d not in plan.get("links",{}) for d in drops):
            raise ValueError("交稿时只可撤已有设计 D。改已定效果须另开版本，给用户变更依据")
        plan = remove(plan,drops,None,None)
        report["muted"] = plan["muted"]
        report["retired_designs"] = list(drops)
    current = bodies(full)
    links = dict(plan.get("links",{}))
    pending = set(plan.get("link_pending",()))
    local = plan["once"].get("shots")
    changed = set()
    if (links or plan.get("muted")) and not local and not plan["once"].get("replace"):
        match = unique_moves(bodies(Path(plan["parent"]).read_bytes()),current)
        if plan.get("muted"):
            report["muted"] = [spans(match[n] for n in numbers(s)) for s in plan["muted"]
                               if set(numbers(s))<=match.keys()]
        for code,value in links.items():
            new = shifted(value,match)
            if new is None or code in pending:
                pending.add(code)
            else:
                links[code] = new
    def valid(text):
        missing = indices(text)-current.keys()
        if missing:
            raise ValueError("合回稿中不能唯一定位镜 "+spans(missing)+"，检查实稿编号")
    for code,pos in moves.items():
        if code.startswith("G"):
            valid(plan["facts"]["goal"][int(code[1:])-1])
            report["goal_pending"] = plan["unmapped"]
            continue
        if code not in links:
            raise ValueError("没有可重标的设计 "+code)
        why = shot_targets.scoped(links[code])[1]
        links[code] = parse(pos+":"+why)
        valid(links[code])
        pending.discard(code)
        changed.add(code)
    prior = set(drops or ()) | {d for d in plan.get("changed",[]) if re.fullmatch(r"D[1-9]\d*",d)}
    for arg in additions or ():
        text = parse(arg)
        valid(text)
        if text in plan["facts"].get("goal",()) and len(shot_targets.scoped(text)[0])>1:
            continue
        # 同一句设计重标时沿用旧编号。不要每轮复制一条。
        why = shot_targets.scoped(text)[1]
        same = [k for k,v in links.items() if shot_targets.scoped(v)[1]==why]
        if same and links[same[0]]!=text and same[0] not in pending:
            raise ValueError("这条设计已有其他位置，请核重排后用 --map "+same[0]+"=镜号")
        code = same[0] if same else "D"+str(1+max((int(k[1:]) for k in prior|links.keys()),default=0))
        links[code] = text
        changed.add(code)
        pending.discard(code)
    if links or drops:
        report["links"] = links
        report["link_pending"] = sorted(pending)
        touched = selected(report,local)
        report["link_review"] = sorted(set(touched)|changed)
