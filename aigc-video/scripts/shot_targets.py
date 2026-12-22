"""把回看位置和改动授权分开。只核镜头行、词的位置和变化，不给画面打分。"""
from __future__ import annotations
from collections import defaultdict
import re

from scene import numbers, spans

UNIT = r"[0-9]{1,5}(?:\s*[-–—至]\s*[0-9]{1,5})?"
LIST = rf"{UNIT}(?:\s*[,，、和及]\s*{UNIT})*"
LABEL = re.compile(rf"(?:第\s*({LIST})\s*镜头?|镜头?\s*({LIST})(?!\d|[.:：]\d|\s*(?:秒|分钟|帧|[sS]\b)))")
PREFIX = re.compile(rf"^({LIST})\s*[：:]\s*(\S.*)$",re.S)
RATIO = re.compile(r"(?:16:9|21:9|4:3|3:4|3:2|2:3|1:1|2:1|1:2|4:5|5:4)(?=$|[\s，,、。.；;]|横|竖|屏|画幅|比例|宽|方形)")
REQ = re.compile(r"^(R\d+)(?![0-9A-Za-z])")


CN_NUMBER = r"(?:[一二三四五六七八九]?十[一二三四五六七八九]?|[一二三四五六七八九])"
CN_LIST = re.compile(rf"第\s*({CN_NUMBER}(?:\s*[-–—至到,，、和及]\s*第?{CN_NUMBER})*)\s*镜")


def labels(text):
    """只处理有明确序号标记的口述镜号。时间、镜数、版本号和素材序号保持原样。"""
    def digit(m):
        s = m[0]
        chars = "零一二三四五六七八九"
        a,sep,b = s.partition("十")
        if not sep:
            return str(chars.index(a))
        return str(10*(chars.index(a) if a else 1)+(chars.index(b) if b else 0))
    def convert(m):
        s = m[1].replace("到","至").replace("第","")
        return "第"+re.sub(CN_NUMBER,digit,s)+"镜"
    return CN_LIST.sub(convert, text)


def ranges(label):
    """逗号分开独立落点。短横线连接的是合起来看的一段。"""
    return [numbers(word) for word in re.split("[,，、和及]",label)]


def mentioned(text):
    """供选材和回看用，不据此变更授权。不从时间窗、镜数和版本号猜位置。"""
    out = set()
    for match in LABEL.finditer(labels(text)):
        try:
            for ids in ranges(match[1] or match[2]):
                out.update(ids)
        except ValueError:
            continue
    return out


def scoped(value):
    """只用明确前缀。引述中途的旧镜号或时间码不能绑定整条要求。"""
    text = value.strip()
    if match := PREFIX.match(text):
        # “16:9横屏”是画幅。“4:3人入画”仍是镜号和动作。
        if (re.match(r"\d\d(?!\d)|\d(?:秒|分|[:：]\d)",match[2])
                or RATIO.match(match[1]+":"+match[2])):
            return [],text
        return ranges(match[1]), match[2].strip()
    groups = []
    while match := LABEL.match(text):
        try:
            groups.extend(ranges(match[1] or match[2]))
        except ValueError:
            return [],value
        text = text[match.end():].lstrip(" ：:，,、和及")
    if groups:
        return groups, text
    return [], text


def named_row(goal):
    if m := REQ.match(scoped(goal)[1]):
        return m[1]
    return None


def inherited_positions(goals, given, previous, local):
    """全改可能重排。已待核的位置在下一次局改也不能自行恢复为已确认。"""
    stale = set(previous.get("unmapped", []))
    return [i for i,g in enumerate(goals) if scoped(g)[0] and g not in given
            and (not local or i in stale)]


def goal_note(goals, unmapped):
    if unmapped:
        return "效果沿用，旧镜号先按戏点重对　"+"、".join(
            spans(ids) for i,g in enumerate(goals) if i in unmapped for ids in scoped(g)[0])
    return ""


def followup(report):
    """只把位置和目标交还作者。具体画面可从对应镜头核，不再回传整稿。"""
    if report.get("goals"):
        yield "效果回看　"+" / ".join(report["goals"])
    if report.get("at"):
        yield "本版补标　"+" / ".join(report["at"])
    if report.get("goal_targets"):
        yield "逐处回看，连续范围合看。关键变化到结果，在画内能辨认或从声音听出吗？"
    elif report.get("attention"):
        yield "本轮关注镜 "+spans(report["attention"])+"，按实际内容对照原意。"
    if report.get("asks_checked"):
        yield count_line(report["asks_checked"])


def word_map(shots, groups):
    return [[n for n,body in shots.items() if any(term in body for term in words)] for words in groups]


def index(shots):
    return {int(x["num"]):x["body"] for x in shots if x["body"].strip()}


def count_line(rows):
    n=sum(bool(row.get("scopes")) for row in rows)
    return f"清单 {len(rows)} 条，其中 {n} 条另查所指镜头。其余只查全文，效果仍须核。"


def review(goals, rows, before, current, full, warnings, *, unmapped=(), attention=(), at=()):
    """返回可复核的落点，不把在别处找到的词当作指定镜头的证据。"""
    links, narrowed = defaultdict(list), defaultdict(list)
    targets, active, focus = [], [], set(attention)
    for i,goal in enumerate([*goals,*at]):
        locations, detail = scoped(goal)
        ref = named_row(goal)
        if i>=len(goals) and (not locations or not detail):
            raise ValueError("--at 要写本版的镜号和回看内容，例如 2,5:R3 或 2-5:听清谁先开口")
        if ref and ref not in rows:
            warnings.append(f"{ref} 在有效清单中无法定位，回原要求核对")
        kind = "旧稿待对" if i in unmapped else "本次"
        if ref and not locations and focus:
            locations,kind = [sorted(focus)],"本轮关注"
        for ids in locations:
            entry = {"goal":goal, "range":spans(ids), "source":kind,
                     "missing_shots":sorted(set(ids)-current.keys())}
            if entry["missing_shots"] and i not in unmapped:
                warnings.append(f"效果「{goal}」未定位到完整镜头行 {spans(entry['missing_shots'])}，核重排或跨行原稿")
            targets.append(entry)
            if ref:
                links[ref].append((ids,entry["source"]))
    for rid,row in rows.items():
        groups = row["groups"]
        missing = [g for g in groups if not any(term in full for term in g)]
        positions = word_map(current,groups)
        record = {"id":rid,"missing":missing,"groups":groups,"visible_in":positions,"scopes":[]}
        if missing:
            warnings.append(f"{rid} 待人核　{row['quote']}　未找到 {missing}。检查同义表达和真正遗漏")
        # 旧清单开头的镜号只当线索。重排后本次指明的映射优先。
        scopes = [(s,k) for s,k in links[rid] if k=="本次"] or links[rid]
        scopes = scopes or [(s,"清单原号待对") for s in scoped(row["quote"])[0]]
        for ids,kind in scopes:
            wanted = set(ids)
            here = [sorted(wanted.intersection(seen)) for seen in positions]
            outside = [g for g,hit in zip(groups,here) if not hit and g not in missing]
            unknown = sorted(wanted-current.keys())
            record["scopes"].append({"range":spans(ids), "source":kind, "missing_shots":unknown,
                                     "visible_in":here, "only_elsewhere":outside})
            if outside:
                names = "、".join("|".join(g)+"（"+("镜"+spans(loc) if loc else "镜头行外")+"）"
                                 for g,loc in zip(groups,positions) if g in outside)
                warnings.append(f"{rid}（{kind}）镜 {spans(ids)} 以外才找到 {names}。核同义表达、改拍或漏写")
            if unknown and kind=="清单原号待对":
                warnings.append(f"{rid} 清单原号 {spans(unknown)} 未定位，按现在的戏点复核")
        if before and not scopes:
            # 当老清单没有镜号时，指出原来多处现在只余一处、或改动处被别处代答的风险。
            # 平移、合镜和改机位都可能合理。不要求用词、次数或镜号相同。
            for group,old,new in zip(groups,word_map(before,groups),positions):
                if group in missing or not old:
                    continue
                lost = set(old) - set(new)
                if (len(old)>len(new) and len(new)<=1) or (focus & lost and not focus.intersection(new)):
                    now = spans(new) if new else "仅镜头行外"
                    narrowed[f"{'|'.join(group)} 原{spans(old)}→现{now}"].append(rid)
        record["scope"] = "分段另核" if scopes else "只查全文"
        active.append(record)
    if narrowed:
        warnings.append("原词在部分镜头消失，按戏点核是否仍成立，勿照旧号补词　"+
                        " / ".join("、".join(ids)+" "+name for name,ids in narrowed.items()))
    return active, targets
