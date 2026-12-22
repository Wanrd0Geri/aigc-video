"""区分用户确认的参考事实、当前采用的模板与本轮专用授权。"""
from __future__ import annotations
import math
import re
from pathlib import Path
import check_prompt
from platform_rules import local

FIELDS = ("mode","format","shot_seconds","untimed","reference")
MODES = ("白模","仅摄影","默认")
FORMATS = ("通用","结构式","参考句序","四段","五段","六段","继承")
LOCAL_ONLY = ("negative_exception","origin","adjudicated","rewrite_authorized")

def carried(plan):
    """兼容已交旧版。只挑已有事实，不从原任务的自由文字推断许可。"""
    facts = dict(plan["facts"])
    for field in FIELDS:
        if field in plan.get("once",{}) and field not in facts:
            facts[field] = plan["once"][field]
    return dict(plan,facts=facts)

def durations(value):
    if not isinstance(value,str) or not re.fullmatch(r"\s*\d+(?:\.\d+)?(?:\s*[,，]\s*\d+(?:\.\d+)?|\s+\d+(?:\.\d+)?)*\s*",value):
        raise ValueError("--shot-seconds 按镜头顺序给出秒数，如 3.5,4")
    seconds = [float(x) for x in re.split(r"[,，\s]+",value.strip())]
    if not all(math.isfinite(x) and x>0 for x in seconds):
        raise ValueError("每镜秒数应为正的有限数")
    return seconds

def validate(facts,once,target,old_target,old,args):
    mode, fmt = facts.get("mode"), facts.get("format")
    if ("mode" in facts and mode not in MODES) or ("format" in facts and fmt not in FORMATS):
        raise ValueError("未识别的参考模式或格式，先核两端版本")
    if "reference" in facts and not (isinstance(facts["reference"],list) and facts["reference"] and
            all(isinstance(v,str) and v.strip() and "\n" not in v for v in facts["reference"])):
        raise ValueError("每条 --reference 写一行已知的素材职责或角色对应")
    if "untimed" in facts and facts["untimed"] is not True:
        raise ValueError("无时码设置须来自交接记录")
    if "shot_seconds" in facts:
        seconds = durations(facts["shot_seconds"])
        if "count" in facts and len(seconds)!=facts["count"]:
            raise ValueError("每镜秒数与已定镜数不一致")
    if facts.get("untimed") and facts.get("timeline"):
        raise ValueError("无时码与连续排稿冲突，先核时长依据")
    if (fmt not in (None,"通用") or any(k in once for k in LOCAL_ONLY)) and not local(target):
        raise ValueError("本地旧模板专用于即梦旧稿。换入口时核原约定，按授权用 --reset format --because 依据")
    if fmt=="通用" and (any(k in once for k in LOCAL_ONLY) or local(target) and (once.get("operation") or mode in ("白模","仅摄影"))):
        raise ValueError("通用格式不能跳过明确指定的旧操作、白模、参考句序或裁定检查")
    if fmt=="继承" and not (args.source or args.parent or args.handoff):
        raise ValueError("继承格式须给父稿")
    if not any(k in old for k in ("mode","reference","untimed","shot_seconds")):
        return
    changed = (target!=old_target or args.reorder or any(k in (args.reset or ()) for k in
               ("asset","labels","mode","reference","count","total","note")))
    carrying = [k for k in ("mode","reference","untimed","shot_seconds")
                if k in old and k in facts and k not in (args.reset or ())]
    if changed and carrying and not args.reference_checked:
        raise ValueError("参考来源、模型、时长或镜序变化。重核职责、对应、切点及每镜秒数；"
                         "原条件仍成立才加 --reference-checked，有变化按授权 --reset 相应字段并给 --because")

def legacy(plan,full):
    """平台名称不指定模板。仅明确指令、实际旧稿或完整的旧约定触发专检。"""
    if not local(plan["target"]):
        return False
    facts,once=plan["facts"],plan["once"]
    if any(k in once for k in (*LOCAL_ONLY,"operation")):
        return True
    if facts.get("format")=="通用":
        return False
    if facts.get("format") or facts.get("mode") in ("白模","仅摄影"):
        return True
    source = Path(plan["parent"]).read_text(encoding="utf-8-sig") if plan["parent"] else full.decode("utf-8-sig")
    lines=source.splitlines()
    if not plan["parent"] and not (check_prompt.CLOSING_NEW_RE.search(source) or check_prompt.CLOSING_OLD_RE.search(source)):
        # 新写的分区也可以是自选结构。已登记的旧约定和既有旧稿在上面或后面另核。
        return False
    kind=check_prompt.known_format(lines)
    if kind=="结构式":
        # 旧工具只要看见一个标题就认成结构式。仅局部使用段名并不承诺整套模板。
        names={r[0] for r in check_prompt.structure_ranges(lines)}
        return set(check_prompt.STRUCTURE_LABELS[:4])<=names
    return kind in ("四段","五段","六段")

def parameters(plan):
    opts = dict(plan["once"])
    for k in FIELDS:
        if k in plan["facts"] and k!="reference":
            opts[k]=plan["facts"][k]
    if opts.get("mode")=="仅摄影":
        opts.pop("mode")
        if not plan["parent"]:
            opts.setdefault("format","参考句序")
    return opts
