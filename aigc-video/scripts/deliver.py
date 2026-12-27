#!/usr/bin/env python3
"""通用视频稿的事实检查。保留原格式，报告只写本机记录区。即梦 2.5 本地格式用 check_prompt.py。"""
from __future__ import annotations
import argparse
import collections
from pathlib import Path
import hashlib
import json
import math
import os
import re
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from video_paths import report_path, reserve_json
from report_metadata import report_metadata
from scene import HEAD, VOICE, lines, read_file, take, numbers
import platform_rules
import reference_plan
import revision
from check_prompt import parse_asks, parse_avoid, label_scan_text
import shot_targets

LABEL = re.compile(r"(?:图片?|视频|音频)\s*[0-9]+")
PATH = re.compile(r"(?i)(?:file://|/Users/|/home/|/private/|/tmp/|[A-Z]:[\\/])")
TIMING = re.compile(r"[（(【]\s*(\d+(?:\.\d+)?)\s*(?:秒|s)?\s*[-~—–至]\s*(\d+(?:\.\d+)?)\s*(?:秒|s)?\s*[)）】]")
# 明确“全片”和带画幅、片种的首行声明。场内时间、单镜时间和台词不推成片长。
SECONDS = rf"(\d+(?:\.\d+)?|{shot_targets.CN_NUMBER})\s*(?:秒|[sS](?![a-zA-Z]))"
TOTAL = re.compile(r"(?:^|[，,。；;、：:｜|/【（( \t])(?:视频|本片|全片|整片|成片)?(?:总时长|总长|全片时长|片长|全片|成片时长|本片时长)\s*[:：为]?\s*"
                   + SECONDS + r"(?!后|前|内|时|钟后|左右|以上|以下|到|至|[~～—-])")
HEADER = re.compile(r"^" + SECONDS + r"[ \t，,、｜|/。]*(?=(?:\d{1,2}\s*[:：]\s*\d{1,2}(?!\d)|横(?:屏|幅|画幅|版)|竖(?:屏|幅|画幅|版)|写实.{0,8}(?:电影|短片)|视频[，,。]|动画短片))")


CLOCK_WINDOW = re.compile(r"[（(【]\s*(\d+)[：:]([0-5]\d(?:\.\d+)?)\s*[-~—–至到]\s*"
                          r"(\d+)[：:]([0-5]\d(?:\.\d+)?)\s*[)）】]")

def budget_window(head,*,timeline=False):
    """只读标题里的排稿时间。明确要求连续排稿时，也认省略单位的秒数。"""
    m = TIMING.search(head)
    if m and (timeline or re.search(r"秒|s",m[0])):
        return m[0],float(m[1]),float(m[2])
    m = CLOCK_WINDOW.search(head)
    if m:
        return m[0],float(m[1])*60+float(m[2]),float(m[3])*60+float(m[4])


def declarations(full):
    """只比较明确数值。没认出时提示核参数，避免为检查改文风。"""
    def seconds(s):
        if re.fullmatch(shot_targets.CN_NUMBER,s):
            s = shot_targets.labels("第"+s+"镜")[1:-1]
        return float(s)
    found = []
    for i,line in enumerate(full.strip().splitlines()):
        if HEAD.fullmatch(line):
            break
        line = re.sub(r'「[^」]*」|“[^”]*”|『[^』]*』|"[^"]*"', "引文", line)
        if i==0:
            line = re.sub(r"^(?:画面[｜|]\s*)?全长(?=\s*[:：为]?\s*"+SECONDS+r")","总长",line)
        found.extend(seconds(m[1]) for m in TOTAL.finditer(line))
        if i==0 and (match:=HEADER.match(line)):
            found.append(seconds(match[1]))
    return found

def quoted_count(text, q):
    """只认底稿中确实被整对引号包住的原话，不给普通词串强加引号。"""
    return sum(text.count(left+q+right) for left,right in ('「」','『』','“”','""','‘’','{}'))


def normalized(text):
    rows=text.splitlines()
    while rows and not rows[0].strip():
        rows.pop(0)
    while rows and not rows[-1].strip():
        rows.pop()
    return "\n".join(rows)
def sha(data):
    return hashlib.sha256(data if isinstance(data,bytes) else data.encode('utf-8')).hexdigest()
def clean_label(s):
    return re.sub(r"\s+", "", s).replace("图片","图")
def shape(text):
    return [m for row in text.splitlines() if (m:=HEAD.fullmatch(row))]

def locked_order(full,shots,request):
    """只检查已明确的文字先后。不猜同义或重复指代，不把时间当作审美。"""
    match=re.fullmatch(r"(?:(\d+)\s*[:：])?(.+)",request.strip())
    if not match:
        raise ValueError("顺序写成可选镜号加两处原文，如 2:落杯>转身")
    terms=[v.strip() for v in match[2].split('>')]
    if len(terms)<2 or not all(terms) or len(set(terms))!=len(terms):
        raise ValueError("顺序锚点需要至少两处不同的原文")
    text=full
    if match[1]:
        rows=[m['body'] for m in shots if int(m['num'])==int(match[1])]
        if len(rows)!=1:
            return "找不到唯一完整镜头行"
        text=rows[0]
    end=0
    for word in terms:
        point=text.find(word)
        if point<0 or text.find(word,point+1)>=0:
            return "锚点缺失或不唯一，须核原文与具体动作　"+word
        if point<end:
            return "锚点颠倒或重叠，须核动作先后　"+word
        end=point+len(word)
    return ""

def check(a, *, reorder=None, local_operation="通用"):
    errors,warnings,checked=[],[],[]
    raw=read_file(a.prompt)
    draft=normalized(raw.decode('utf-8-sig'))
    full=draft
    previous=getattr(a,"previous",None) or a.platform
    original=read_file(a.baseline) if a.baseline else None
    before=normalized(original.decode("utf-8-sig")) if original is not None else None
    ask=a.asks
    avoid=a.avoid
    evidence={"prompt_bytes":sha(raw)}
    if a.edit:
        if not before:
            raise ValueError("限定镜号需完整父稿")
        view=take(a.baseline,a.edit,asks=ask,avoid=avoid)
        if original!=view.body:
            raise ValueError("读取期间父稿变化")
        ask=view.asks
        if 'avoid' in view.aux:
            avoid=view.aux['avoid'][0]
        if a.partial:
            patch=draft
        else:
            rows,idx,_=lines(raw)
            if set(idx)!=set(view.shots):
                raise ValueError("整稿镜号集合改变")
            patch="\n".join(rows[i].rstrip("\r\n") for n,i in idx.items() if n in view.edit)
        merged=view.merge(patch,view.key,a.voice_authorized,target=a.platform,previous=previous)
        if a.partial:
            full=normalized(merged.decode("utf-8-sig"))
        elif merged!=raw:
            errors.append("整稿与授权镜按原样合回不符。核对未授权行、共享段、行尾与编码")
        checked.append("镜号、标题、授权外原文和共享段")
        warnings.extend(revision.shared_context(before,full,a.edit))
    elif a.partial:
        raise ValueError("只交局部要带 --baseline 和 --edit")
    if a.replace:
        if before is None:
            raise ValueError("精确替换需父稿")
        old,new=a.replace
        if not old or old==new or old not in before:
            raise ValueError("替换目标缺失或新旧相同")
        if a.edit:
            expected=view.raw[:]
            for n in view.edit:
                pos=view.shots[n]
                head=view.headers[n]
                expected[pos]=head+expected[pos][len(head):].replace(old,new)
            target=normalized("".join(expected))
            if target==before:
                raise ValueError("目标词不在获准镜头正文内")
        else:
            target=before.replace(old,new)
        if target!=full:
            errors.append("指定词替换以外还有改动，或授权范围内同词未换全")
        checked.append("授权范围逐字替换" if a.edit else "全文逐字替换")
    if before is not None:
        evidence["parent_bytes"]=sha(original)
        expected_text = before
        if reorder:
            import continuity
            expected_text = continuity.moved_text(reorder, original)
            issues = continuity.check_order(reorder, original, raw, TIMING)
            errors.extend(issues)
            if not issues:
                checked.append("只按授权调镜序，镜内原话、动作、时长与镜外文字")
        original_words,new_words = platform_rules.voice_pair(expected_text,full,previous,a.platform)
        warnings.extend(platform_rules.brace_changes(expected_text,full,previous,a.platform))
        if not a.voice_authorized and original_words!=new_words:
            kind = "原有花括号" if VOICE.search(before) and platform_rules.sound_style(previous) in ("seed","old") else "可辨认的"
            errors.append(kind+"台词的次序、次数或原话发生变化，核发声人与标记")
        if not a.edit and not a.replace and not reorder and before!=full:
            warnings.append("全文改稿未指定逐镜范围，逐处核授权、保留项和非花括号台词")
        if not ask and a.baseline.with_name("asks.txt").is_file():
            ask=a.baseline.with_name("asks.txt")
    if a.voice_authorized and not a.baseline:
        raise ValueError("改发声内容须先给父稿")
    if not draft:
        errors.append("没有正文")
    if PATH.search(full) or "\x00" in full or "```" in full:
        errors.append("正文出现路径、空字符或代码围栏")
    if re.search(r'[{}]',VOICE.sub('',full)) or any(not x.strip()for x in VOICE.findall(full)):
        errors.append("花括号未配对或为空")
    warnings.extend(platform_rules.sound_notes(full,a.platform,previous))
    shots=shape(full)
    for constraint in a.order or []:
        issue=locked_order(full,shots,constraint)
        if issue:
            errors.append(f"顺序 {constraint}　{issue}")
        else:
            checked.append("已核原句次序　"+constraint)
    ids=[int(x['num'])for x in shots]
    if len(set(ids))!=len(ids) or ids!=sorted(ids):
        errors.append("镜号重复或倒序")
    if any(not x['body'].strip() for x in shots):
        warnings.append("出现跨行或空镜，核实每个标题后有完整画面")
    if a.shots is not None:
        if a.shots<1 or len(ids)!=a.shots:
            errors.append(f"指定 {a.shots} 镜，识别到 {len(ids)} 个单行镜头标题")
    if a.total is not None and (not math.isfinite(a.total) or a.total<=0):
        raise ValueError("总时长须为正数")
    stated=declarations(full)
    totals=stated.copy()
    if a.total is not None:
        totals.append(a.total)
    if totals and (not all(math.isfinite(t) and t>0 for t in totals) or max(totals)-min(totals)>0.0001):
        errors.append("总时长声明不一致或非正")
    windows=[TIMING.search(m['head'])for m in shots]
    # 总时长与每镜连续是两种约束。只检查镜头标题的排稿秒数，不取正文内的素材时码。
    budgets = [budget_window(m["head"],timeline=a.timeline) for m in shots]
    if not a.timeline and a.task in ("编辑","延长","衔接"):
        budgets = []
    if (not a.timeline and not totals and a.shot_seconds and budgets and budgets[0] and budgets[0][1]>0
            and re.search(r"源片|素材|视频\s*\d",shots[0]["body"])):
        warnings.append("标题可能是源片区间，按交接卡人工核对排稿时间")
        budgets = []
    if not a.timeline and totals and budgets:
        cap = min(totals)
        for n,span in zip(ids,budgets):
            if span:
                label,start,stop=span
                if stop<=start or stop>cap+0.0001:
                    errors.append(f"镜头 {n} 排稿时间窗 {label} 无效或超出全片 {cap:g} 秒")
        if any(budgets):
            checked.append("可识别的镜头标题秒数与总长上限，未要求逐镜连续")
    if getattr(a,"shot_seconds",None):
        seconds=reference_plan.durations(a.shot_seconds)
        if ids and len(seconds)!=len(ids):
            errors.append("每镜秒数与可识别的镜头数不符，核交接卡与镜序")
        elif budgets:
            # 白模卡记精确值。由文字分配整秒时，各镜向上取整，不能给所有镜头放宽一秒。
            rounded = getattr(a,"mode",None)=="白模" and all(
                span and span[1].is_integer() and span[2].is_integer() for span in budgets)
            for n,span,seconds_on_card in zip(ids,budgets,seconds):
                if not span:
                    continue
                expected = math.ceil(seconds_on_card) if rounded else seconds_on_card
                if abs(span[2]-span[1]-expected)>0.005:
                    errors.append(f"镜头 {n} 排稿时间窗 {span[0]} 与交接卡不符，应为 {expected:g} 秒")
        if totals and sum(seconds)>min(totals)+max(0.0001,0.005*len(seconds)):
            errors.append("交接卡各镜秒数合计超出全片时长，核单位和镜序")
        if not ids:
            warnings.append("没有可用的镜头标题，逐项对照交接卡的镜序与秒数")
    if a.timeline:
        if a.total is None or not shots or not all(windows):
            errors.append("要求连续时间窗时须给 --total 和每个单行镜头的时间窗")
        else:
            last=0
            for n,m in zip(ids,windows):
                start,stop=float(m[1]),float(m[2])
                if abs(start-last)>0.0001 or stop<=start or not math.isfinite(stop):
                    errors.append(f"镜头 {n} 的排稿预算不连续或无效")
                last=stop
            if abs(a.total-last)>0.0001:
                errors.append("排稿终点与所给时长不一致")
            checked.append("明确指定的排稿时间窗")
    required=collections.Counter(a.lock or [])
    for text,n in required.items():
        if not text.strip():
            raise ValueError("逐字锁不能为空")
        if full.count(text)<n:
            errors.append(f"缺少逐字锁或次数不足　{text}")
    if required:
        checked.append("逐字内容及最低出现次数")
    if a.quote:
        if any(not q.strip() for q in a.quote):
            raise ValueError("台词不能为空")
        speech = platform_rules.speech_text(full,a.platform)
        counts = collections.Counter(a.quote)
        whole = set(counts) if before is None else ()
        if before is not None and a.voice_authorized:
            whole = getattr(a,"current_quotes",a.quote)
        bailian = platform_rules.profile(a.platform)[0]=="百炼"
        kept = collections.Counter()
        if bailian and a.edit and previous==a.platform:
            # 只豁免合回时原样保留、原本就有发声线索的旧标记，不拿音效或字幕抵台词。
            for n,i in view.shots.items():
                if n not in view.edit:
                    kept.update(w for m,k,w in platform_rules.quoted(view.raw[i],"wan")
                                if k=="voice" and m[0][0] in '{"')
        for q,pos,hits,spoken in platform_rules.quote_positions(speech,a.quote,whole=whole):
            if pos<0:
                marks = ("{"+q+"}",'"'+q+'"')
                if bailian and not hits and any(mark in full for mark in marks):
                    msg = f"百炼原话「{q}」应放在「」内，花括号标音效，英文双引号标字幕"
                    if kept[q] and q not in whole:
                        kept[q]-=1
                        warnings.append("授权外保留旧标记，投放前核对。"+msg)
                    else:
                        errors.append(msg)
                else:
                    errors.append("原话缺失、整句有变或次序不符　"+q)
            elif q in whole and q in counts:
                expected=counts.pop(q)
                if spoken>expected:
                    errors.append(f"原话「{q}」登记 {expected} 次，辨认出 {spoken} 次发声")
                elif hits>expected:
                    warnings.append(f"原话「{q}」另有引用，核是否重复发声")
                elif hits<expected:
                    warnings.append(f"原话「{q}」未全部识别为独立引语，人工核对整句、次数与发声人")
        checked.append("原话在文字中的顺序，发声归属另核")
        if before is not None and not a.voice_authorized:
            for q in dict.fromkeys(a.quote):
                count=quoted_count(platform_rules.speech_text(before,previous),q)
                if count and quoted_count(speech,q)!=count:
                    errors.append(f"原稿独立引语内容或次数变化　{q}　核有无加词、转述或重复")
    used={clean_label(m) for m in LABEL.findall(label_scan_text(full,local_operation,before))}
    promised=sorted(set(clean_label(s)for s in re.split(r"[,，、]",a.labels or "")if s.strip()))
    if a.labels is not None:
        if any(not LABEL.fullmatch(s) for s in promised):
            raise ValueError("素材集合仅接受图N、视频N、音频N。其他语法用 --lock 和原件核定")
        if set(promised)!=used:
            errors.append(f"素材指代与清单不同　声明 {promised}，正文 {sorted(used)}")
        checked.append("素材标签集合，非素材内容")
    elif used:
        warnings.append("未提供素材集合，核实际上传顺序和职责")
    active={}
    if ask:
        data=read_file(ask)
        rows,bad=parse_asks(ask)
        errors.extend(bad)
        if data!=read_file(ask):
            raise ValueError("要求清单变动")
        evidence['asks_bytes']=sha(data)
        for row in rows:
            if not row['active']:continue
            if any(not g for g in row['groups']):
                errors.append(row['id']+" 有空关键词组")
            active[row["id"]]=row
    focus = numbers(a.edit) if a.edit else getattr(a,"attention",[])
    unmapped = getattr(a,"unmapped",[])
    active, targets = shot_targets.review(a.goal or [], active,
        shot_targets.index(shape(before or "")),shot_targets.index(shots),full,warnings,
        unmapped=unmapped,attention=focus,at=a.at or [])
    if active:
        checked.append(shot_targets.count_line(active))
    if unmapped:
        warnings.append(shot_targets.goal_note(a.goal,unmapped))
    if not avoid and (ask or a.baseline):
        auto=(ask or a.baseline).with_name("avoid.txt")
        if auto.is_file():avoid=auto
    if avoid:
        data=read_file(avoid)
        stops=parse_avoid(avoid)
        if stops is None:
            raise ValueError("停用清单不可读")
        for term, reason in stops:
            if term in full:
                errors.append("出现明确停用的写法　"+term)
        if data!=read_file(avoid):
            raise ValueError("停用清单变动")
        evidence['avoid_bytes']=sha(data)
    if read_file(a.prompt)!=raw or (a.baseline and read_file(a.baseline)!=original):
        raise ValueError("检查时正文或父稿变化")
    if a.edit and view.key!=take(a.baseline,a.edit,asks=a.asks,avoid=a.avoid).key:
        raise ValueError("合稿依据已变化")
    ok=not errors
    summary=f"文字核对{'通过' if ok else '未通过'}（{len(errors)} 处错误，{len(warnings)} 处提醒，正文 {sha(draft)[:8]}）"
    return dict(**report_metadata(),kind="light",task=a.task,ready=ok,format="通用",platform=a.platform,
                partial=bool(a.partial),created_at=time.time(),session_id=os.environ.get("AIGC_SESSION_ID"),
                checked_sha256=sha(full),delivered_sha256=sha(draft),baseline_sha256=sha(before) if before is not None else None,
                labels=promised,locks=len(a.lock or []),order=a.order or [],asks_checked=active,evidence=evidence,
                goals=a.goal or [],at=a.at or [],goal_targets=targets,attention=focus,
                checked=checked,errors=errors,warnings=warnings,summary=summary,
                limits="仅核文本与所给事实。时窗只核明确排稿约束，未证明语义、平台可用性或片中效果。")

def strict_review(report, a):
    """只在明确约定完整审查时使用。可核对记录对应哪一版，不能证明评者身份或审美。"""
    touches=any((a.brief,a.review,a.independent))
    if not touches:
        return
    if not a.brief:
        raise ValueError("完整审查须有原始需求文件 --brief")
    brief=read_file(a.brief)
    if not brief.strip():
        raise ValueError("需求文件为空")
    payload={k:report[k] for k in ("checked_sha256","delivered_sha256","evidence","platform","task","warnings","errors")}
    payload["requirements_sha256"]=sha(brief)
    payload["conditions"]={k:v for k,v in vars(a).items()if k in ("labels","edit","lock","quote","order","goal","at","shots","total","timeline","replace","partial","voice_authorized")}
    if a.shot_seconds:
        payload["conditions"]["shot_seconds"]=a.shot_seconds
        if getattr(a,"mode",None)=="白模":
            payload["conditions"]["mode"]="白模"
    binding=sha(json.dumps(payload,ensure_ascii=False,sort_keys=True))
    report.update(binding=binding,requirements_sha256=sha(brief))
    if not (a.review or a.independent):
        report["ready"]=False
        report["kind"]="precheck"
        report["summary"]="仅预检，待作者和独立复核。"+report["summary"]
        return
    if not (a.review and a.independent):
        raise ValueError("完整审查须有作者核对和独立复核两份记录")
    reviewers=[]
    for who,path in (("作者",a.review),("独立复核",a.independent)):
        data=read_file(path)
        obj=json.loads(data)
        if not isinstance(obj,dict) or obj.get("binding")!=binding:
            raise ValueError(who+"记录与正文、原始需求或检查条件不符")
        identity=obj.get("reviewer")
        evidence=obj.get("evidence")
        if not isinstance(identity,str) or not identity.strip() or not isinstance(evidence,str) or not evidence.strip():
            raise ValueError(who+"缺评者或判断依据")
        reviewers.append(identity.strip().casefold())
        if obj.get("unresolved")!=[]:
            report["errors"].append(who+"未标明待解决项为空")
        if who=="作者":
            judged=obj.get("warnings",[])
            if not isinstance(judged,list) or not all(isinstance(x,dict) and isinstance(x.get("why"),str) and x["why"].strip() for x in judged):
                raise ValueError("提醒要逐条给出依据")
            if collections.Counter(x.get("message")for x in judged)!=collections.Counter(report["warnings"]):
                raise ValueError("提醒记录与本轮实际提醒不一致")
        report[who]=sha(data)
    if len(set(reviewers))!=2 or a.review.resolve()==a.independent.resolve():
        raise ValueError("复核者须独立于作者")
    report["ready"]=not report["errors"]
    report["kind"]="full"
    report["summary"]=("通用稿完整核对通过" if report["ready"] else "完整核对未通过")+"（正文 "+report["delivered_sha256"][:8]+"，需求 "+sha(brief)[:8]+"）"

def parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--prompt',type=Path,required=True)
    p.add_argument('--task',default='生成')
    p.add_argument('--platform',default='未指定')
    p.add_argument('--previous',help='跨平台迁移时的原稿入口与模型')
    for n in ("baseline","asks","avoid","report","brief","review","independent"):
        p.add_argument("--"+n,type=Path)
    p.add_argument('--lock',action='append')
    p.add_argument('--quote',action='append')
    p.add_argument('--goal',action='append',help='复核效果，7,17:分两处看，7-10:R3 一段合看清单 R3。不锁词')
    p.add_argument('--at',action='append',help='只标本稿回看位置，如 2,5:R3')
    p.add_argument('--order',action='append',help='已锁定且唯一的动作原文顺序，可写 2:落杯>转身。可重复')
    p.add_argument('--labels')
    p.add_argument('--shots',type=int,help="只在使用标准镜头行且锁定镜数时传")
    p.add_argument('--edit',help="获准修改的原镜号，如 3,5-7")
    p.add_argument('--replace',nargs=2,metavar=('旧词','新词'))
    p.add_argument('--voice-authorized',action='store_true')
    p.add_argument('--partial',action='store_true')
    p.add_argument('--total',type=float)
    p.add_argument('--timeline',action='store_true',help="仅在要求全片连续排稿时")
    p.add_argument('--json',action='store_true')
    p.add_argument('--shot-seconds',help='按交接卡镜序给出秒数')
    return p

def main(argv=None):
    a=parser().parse_args(argv)
    report=check(a)
    strict_review(report,a)
    dest=report_path(a.report)
    reserve_json(dest,report)
    if a.json:
        print(json.dumps(dict(report,path=str(dest)),ensure_ascii=False))
    else:
        print(report['summary'])
        for line in shot_targets.followup(report):
            print(line)
        if 'binding' in report:print('复核绑定 '+report['binding'])
        for label in ('errors','warnings'):
            for msg in report[label]:
                print(msg)
        print(dest)
    return int(bool(report['errors']))
if __name__=='__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit('未完成核对　'+str(exc))
