"""随项目携带已采用的整稿与创作依据。两台电脑各自核原件与本轮许可。"""
from __future__ import annotations

import json
from pathlib import Path, PurePosixPath, PureWindowsPath

import deliver
import reference_plan
import story_links
from job_files import fingerprint, key, verify
from scene import newfile, read_file, sha
from video_paths import KIT, reserve_json, safe_output

FORMAT = "video-handoff/1"
DOCUMENT = "接稿.json"
BODY = "底稿.txt"
FOLD = ".接稿"
FILES = ("asks","avoid","asset","note")


def clean_name(s):
    """存储为相对项目目录的路径。在两种系统上均不能越界。"""
    if (not isinstance(s,str) or not s or PurePosixPath(s).is_absolute() or PureWindowsPath(s).anchor
            or "\\" in s or ":" in s or any(p in ("",".","..") or p.endswith((" ",".")) for p in s.split("/"))):
        raise ValueError("接稿原件路径不适用，核对项目目录")
    return s


def project_file(path, folder, digest):
    p = Path(path).resolve()
    result = dict(name=clean_name(p.name),sha256=digest)
    if p.is_relative_to(folder):
        result["relative"] = clean_name(p.relative_to(folder).as_posix())
    return result


def export(job, dest, adopted, persist, goals=None):
    if not adopted.strip() or "\n" in adopted or "\r" in adopted:
        raise ValueError("按已确认采用的版本，给出一行用户原话或制作记录定位")
    plan, receipt = verify(job)
    plan = reference_plan.carried(plan)
    if plan["task"]=="操作":
        if (plan["facts"].get("mode") not in ("白模","仅摄影") or
                not deliver.shape(read_file(job.full(plan)).decode("utf-8-sig"))):
            raise ValueError("操作类仅可交接已采用的白模或借摄影分镜，不传提交权限")
        plan = dict(plan,task="新稿")  # 本轮操作与权限不进入接稿包
    plan = story_links.extra_goals(story_links.effective(plan,receipt),goals)
    folder = safe_output(dest)
    if not folder.is_dir() or Path(dest).expanduser().is_symlink() or folder.is_relative_to(KIT):
        raise ValueError("请明确指定已有且获准写入的项目目录，不放在技能包里")
    root = folder / (job.name+FOLD)
    if root.exists() or root.is_symlink():
        raise ValueError("已存在同名接稿目录，先核已采用的版本，不覆盖　"+str(root))
    facts, sources = {}, {}
    for k,v in plan["facts"].items():
        if k not in persist:
            raise ValueError("未识别的历史要求 "+k)
        if k in FILES:
            files = v if isinstance(v,list) else [v]
            sources[k] = [project_file(f,folder,plan["sources"][f]) for f in files]
        else:
            facts[k] = v
    data = dict(format=FORMAT,name=job.name,adopted=adopted.strip(),target=plan["target"],
                facts=facts,sources=sources,full_bytes=receipt["full_bytes"],
                unmapped=plan.get("unmapped",[]),links=plan.get("links",{}),
                link_pending=plan.get("link_pending",[]),muted=plan.get("muted",[]))
    if deliver.PATH.search(json.dumps(data,ensure_ascii=False)):
        raise ValueError("交接条件含本地绝对路径，核原要求与采用依据，勿传本机信息")
    full = read_file(job.full(plan))
    if sha(full)!=data["full_bytes"]:
        raise ValueError("采用稿在交接时发生变化")
    root.mkdir()
    newfile(root/BODY, full)
    reserve_json(root/DOCUMENT, dict(id=fingerprint(data),record=data))
    # 写出的两份文件须配套，不能把同步未完的文件当成成功交接。
    if opened(root)[0]!=data:
        raise ValueError("接稿记录和交付不一致")
    return root


def recognized(parent):
    if parent:
        p = Path(parent)
        if p.name==BODY and (p.parent.name.endswith(FOLD) or (p.parent/DOCUMENT).exists()):
            return p.parent
    return None


def opened(path):
    given = Path(path).expanduser()
    if given.is_symlink():
        raise ValueError("请直接指定原接稿目录或接稿.json")
    root = given if given.is_dir() else given.parent
    if not given.is_dir() and given.name not in (DOCUMENT,BODY):
        raise ValueError("使用完整接稿目录或其中的接稿.json")
    if root.is_symlink() or any((root/n).is_symlink() for n in (BODY,DOCUMENT)):
        raise ValueError("交接文件不能用软链接代替")
    root = root.resolve()
    raw = read_file(root/DOCUMENT)
    outer = json.loads(raw)
    rec = outer.get("record")
    if not isinstance(rec,dict) or outer.get("id")!=fingerprint(rec) or rec.get("format")!=FORMAT:
        raise ValueError("接稿记录有变化或格式无法识别，先核来源")
    if not rec["adopted"].strip() or root.name!=key(rec["name"])+FOLD:
        raise ValueError("接稿目录名、版本或采用依据不匹配")
    if sha(read_file(root/BODY))!=rec["full_bytes"]:
        raise ValueError("采用稿与接稿记录不一致，核原件或等待同步完成")
    return rec, root, sha(raw)


def rebind(ref, project, field):
    name = clean_name(ref["name"])
    if "relative" in ref:
        rel = clean_name(ref["relative"])
        p = project / rel
        if p.name!=name or not p.resolve().is_relative_to(project):
            raise ValueError("接稿引用超出项目目录或文件名不一致")
        if p.is_file():
            return str(p.resolve())
    raise ValueError("接稿还缺原件 "+name+"，用 --"+field+" 按原顺序指定本机文件，内容须一致")


def receive(path, args, persist):
    data, root, stamp = opened(path)
    facts = dict(data["facts"])
    if not set(facts)<=set(persist)-set(FILES) or not set(data["sources"])<=set(FILES):
        raise ValueError("接稿含本版未识别的条件或许可，核版本")
    hashes = {str(root/DOCUMENT):stamp}
    for field,refs in data["sources"].items():
        many = field in ("note","asset")
        if not refs or (not many and len(refs)!=1):
            raise ValueError("原件数量不匹配　"+field)
        if field in (args.reset or ()):
            facts[field] = None  # inherit 仍须核授权再移除或替换。
            continue
        items = getattr(args,field)
        if not items:
            paths = [rebind(r,root.parent,field) for r in refs]
        else:
            paths = items if many else [items]
        if len(paths)!=len(refs):
            raise ValueError("请按原顺序给齐 --"+field)
        for f,ref in zip(paths,refs):
            if hashes.setdefault(f,ref["sha256"])!=ref["sha256"]:
                raise ValueError("同一路径指向不同原件")
        facts[field] = paths if many else paths[0]
    previous = dict(facts=facts,sources=hashes,target=data["target"],unmapped=data["unmapped"],
                    links=data["links"],link_pending=data["link_pending"],muted=data.get("muted",[]))
    origin = dict(name=data["name"],receipt=fingerprint(data),adopted=data["adopted"],handoff=str(root/DOCUMENT))
    return previous, str(root/BODY), data["full_bytes"], origin
