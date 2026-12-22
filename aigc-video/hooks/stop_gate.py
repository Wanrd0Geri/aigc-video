#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
可选 Stop 钩子（Claude Code 和 Codex 共用）。不自动安装。
已登记 TXT 链接与 video.py verify 共用文件复核。下述规则只适用于能识别的内联稿。
内联检查在模型准备结束回复时运行。
要么有一份本轮的 ready=true 报告（全套的 verify_delivery 报告，或轻量路径的 check_prompt --report 报告），
要么由钩子当场代跑 scripts/check_prompt.py。比对的是提示词正文本身的 SHA-256，不是那行"交付校验通过"。

宿主：
  Claude Code  ~/.claude/settings.json→
    {"hooks": {"Stop": [{"hooks": [{"type": "command",
      "command": "python3 -X utf8 hooks/stop_gate.py", "timeout": 30}]}]}}
    阻止 = 退出码 2 + stderr（Claude Code 会把 stderr 交给模型继续处理）。
  Codex        ~/.codex/hooks.json → Stop 事件挂同目录的 codex_stop_adapter.py（它转好会话记录格式后调用本脚本；按官方 hooks 文档，Stop 钩子必须输出 JSON）。
    阻止 = stdout 输出 {"decision": "block", "reason": "..."}。
两边传入的 stdin JSON 都可能有 transcript_path、last_assistant_message、session_id、stop_hook_active。

旧式内联稿识别范围：
  - 成品一律放 ```text 代码块（无语言标签、```prompt 同等对待）；这些代码块里像提示词的内容都要验收。
  - 引用旧稿用 ```quote，概念草案用 ```draft，工具输出用 ```diff/```json/```bash/```sh：一律不验收，也不受"原样粘贴"约束。
  - 代码块之外的纯文本只识别完整稿（结构式五个【】标题至少出现 3 个，或四段 / 五段 / 六段稿出现至少 3 个段落标题）。局部镜头和操作命令放在代码块里识别。
    表头、例外说明、变更摘要、待你定的问题写在代码块外。
  - 算哈希前先删掉单元里的"交付校验通过（正文 xxxxxxxx｜需求 xxxxxxxx）"和首尾空行，再按 verify_delivery
    的方式规范化（按行拆分再用换行拼回）。

判定：
  1. 取最后一条助手消息（优先 last_assistant_message，否则读 transcript_path）。两者都拿不到 → 无法验收，阻止一次。
  2. 从 transcript 里取最后一条**用户真正打的**消息的时间 T_user（跳过 role=user 的工具返回行和钩子自己的拦截提示；`timestamp` ISO 字段；该条没有时间字段就退回 transcript 文件 mtime）。
  3. 按上面的契约取出所有交付单元，各自算 SHA-256，然后走**三层判定**：
     第 1 层｜有本轮报告 → 通过。在 AIGC_GATE_DIR（默认 本机记录根目录下的检查目录）里找 ready=true 且 delivered_sha256 或
       checked_sha256 相等的报告（全套的 verify_delivery 报告，或轻量路径 check_prompt --report 写的 kind="light" 报告；
       kind 缺失视为全套）；报告还必须满足 created_at（缺失时用文件 mtime）≥ T_user，且 payload 与报告都带 session_id
       时两者相等。找到了就通过。报告存在但早于本轮 / 属于别的会话 → 直接阻止（旧稿冒充本轮），不代跑。
     第 2 层｜没有报告，单元是**结构式或四段的完整稿** → 钩子自己跑一遍 scripts/check_prompt.py
       （把规范化后的正文写进临时文件；按新稿检查，不传 --format，由脚本自动识别结构式或四段；任务类型用 check_prompt.infer_task_from_text
       从结构式的【剧情概述】或四段的情节段开头推断——向后延长 / 向前延长 / 续写 / 延续视频N → 延长，编辑 / 替换 / 删除 / 增加 / 移除紧挨着视频N → 编辑，无缝衔接 → 衔接，
       否则生成；与 check_prompt 没给 --task 时同一个函数，认得 a-b秒 标题，镜内的“雨势增加”不会把生成稿推成编辑）。
       钩子不知道素材集合、逐字锁、总时长和父稿，所以不传 --labels / --lock / --total / --baseline。
       有错误 → 阻止并把错误原文列给模型，要求修好后自己跑 `check_prompt.py --report <目录>/<时间戳>.json` 再交付；
       无错误 → 放行，但用 systemMessage 说明"这份稿由钩子代跑机械检查通过……作者本轮没有自己跑检查"，并附代跑的
       "待裁定提醒 N 条"和前三条摘要（钩子只看错误，提醒仍要作者逐条裁定）。
     第 3 层｜没有报告，单元是**局部镜头、不带四段外壳的裸操作命令，或带概述段 / 结尾段的五段 / 六段旧壳** → 直接阻止：
       局部镜头要带 --baseline（再加 --partial）自己跑 `check_prompt.py --report`；裸操作命令要套四段外壳并自己带 --report；
       旧壳稿提示生成新稿用结构式、操作命令用四段，修改旧稿带 --baseline 出报告（沿用父稿的格式）。
     拿不到 T_user（没有 transcript）时退回 24 小时窗口，并在放行时用 systemMessage 说明"本轮绑定较弱"。
  4. 回复里每一条"交付校验通过（正文 xxxxxxxx｜需求 xxxxxxxx）"都必须与某份已匹配报告成对一致（正文短哈希与
     checked/delivered 前 8 位一致，且需求短哈希是同一份报告的）；对不上就阻止，不再默默忽略。交付行本身不是放行依据，
     可以不显示（prompt-only）。
  5. 回复里每一条机械检查行（check_prompt 的 summary）的短哈希，都必须对得上本轮（created_at ≥ T_user、会话相容）的某份 light
     报告（delivered_sha256 或 checked_sha256 前 8 位）；对不上就阻止（不要手写检查行）。“check_prompt 通过（…）”行还要求那份
     报告 ready=true；“check_prompt 有 N 处错误（…）”行认 ready=false 的报告（自检如实抄错误结果是合法的），错误条数也要一致。
     代跑通过的单元没有报告，所以那种情况下也不许自己写这行。全套报告匹配的单元不要求有这行。
  6. stop_hook_active=true（已经被本钩子拦过一次）：仍然检查；仍不通过时不再阻止（防死循环），改为放行并附系统消息
     "本次交付未经放行验收"，由用户看到。这是失败降级，不是硬阻断：Stop 钩子不能撤回已经显示出来的文字。
退出码：0 放行；2 阻止（Claude Code）。Codex 模式下阻止用 JSON decision=block、退出码 0。
边界：报告文件不是运行签名；能拦住"改稿不重查""没跑检查""多贴一份""旧稿冒充本轮""假交付行""手写检查行"，
拦不住手工伪造报告文件。代跑只覆盖机械文本不变量，不核对素材标签、锁定台词、总时长与父稿——所以代跑通过也要带提示。
"""
import hashlib, json, os, re, subprocess, sys, tempfile, time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECKER = ROOT / "scripts" / "check_prompt.py"
# 命令区与任务类型推断复用 check_prompt（与 verify_delivery 同样的 import 方式）；导入失败时不传 --task，让 check_prompt 自己推断
sys.path.insert(0, str(ROOT / "scripts"))
sys.dont_write_bytecode = True
try:
    import check_prompt as CP
except Exception:   # 钩子不能因为导入失败而崩掉；代跑时退回让脚本自己推断
    CP = None
from video_paths import gate_dir
GATE_DIR = gate_dir()
FENCE = re.compile(r"```(?P<lang>[^\n]*)\n(?P<body>(?:.|\n)*?)\n```", re.M)
RECEIPT = re.compile(r"交付校验通过（正文 ([0-9a-f]{8})｜需求 ([0-9a-f]{8})）")
RECEIPT_ANY = re.compile(r"交付校验通过（正文 [0-9a-f]{8}｜需求 [0-9a-f]{8}）")
SHOT_HEAD = re.compile(r"(?m)^\s*(镜头\s*\d+\s*[（(:：]|【阶段[一二三四五六七八九十\d]+】|第[一二三四五六七八九十\d]+阶段|\d+(?:\.\d+)?\s*(?:s|秒)?\s*[-–—~到]\s*\d+(?:\.\d+)?\s*(?:s|秒)\s*[:：])")
SECTION = re.compile(r"(?m)^\s*(主体|概述|场景|风格|情节|结尾)\s*[：:]")
STRUCTURED_SECTION = CP.STRUCTURE_HEADER if CP is not None else re.compile(
    r"^\s*【\s*(参考图|剧情概述|摄影与连续性|分镜|严禁)\s*(?:[：:][^】]*)?】\s*$"
)
STRUCTURED_CLOSING = CP.CLOSING_NEW_RE if CP is not None else re.compile(
    r"全片\s*不添加\s*BGM\s*，\s*不添加字幕"
)
OLD_SHELL = re.compile(r"(?m)^\s*(概述|结尾)\s*[：:]")   # 五段 / 六段旧壳的标志：代跑不认，按第 3 层打回
VERB = "编辑|延长|续写|衔接|替换|删除|增加"
# 素材引用：提示词里写 视频N（软件里再 @），旧稿的 @视频N 也认；仍要求动词邻近，免得把闲聊里的"视频1"当成命令
VIDEO_REF = r"@?视频\s?\d+"
OPERATION = re.compile(VIDEO_REF + r"[^\n]{0,40}(?:" + VERB + r")|(?:" + VERB + r")[^\n]{0,40}" + VIDEO_REF)
# 只有这些语言标签的围栏不验收：引用旧稿、概念草案、工具输出。其余（text/prompt/无标签/未知）都是成品候选。
NON_DELIVERY_LANGS = {"quote", "draft", "diff", "json", "bash", "sh"}
DAY = 86400
# 代跑的时限：宿主（SETUP.md）给钩子 30 秒，代跑要在这之内结束
CHECK_TIMEOUT = 25
# 机械检查行（check_prompt 的 summary）：取“通过 / 有 N 处错误”和 sha 短哈希，用来核对它不是手写的
CHECK_LINE = re.compile(r"check_prompt\s*(通过|有\s*(\d+)\s*处错误)（[^）\n]*?sha\s*([0-9a-f]{8})[^）\n]*）")
SELF_RUN_NOTE = ("aigc-video 守门：这份稿由钩子代跑机械检查通过（未核对素材标签、锁定台词、总时长与父稿），"
                 "作者本轮没有自己跑检查。")


def structured_titles(body):
    return {match.group(1) for line in body.splitlines() if (match := STRUCTURED_SECTION.match(line))}


def is_structured_draft(body):
    return len(structured_titles(body)) >= 3


def is_full_draft(body):
    """按标题识别完整稿，检查器再核对标题是否齐全。"""
    return is_structured_draft(body) or len(SECTION.findall(body)) >= 3


def infer_task(body):
    """代跑时按正文推断 check_prompt 的 --task（钩子拿不到用户给的任务类型）：复用 check_prompt.infer_task_from_text，
    读结构式的【剧情概述】或四段的情节段开头。导入失败时返回 None，代跑不传 --task，由 check_prompt 自己推断。"""
    return CP.infer_task_from_text(body) if CP is not None else None


def run_checker(body):
    """钩子代跑 scripts/check_prompt.py，按新稿检查，自动识别结构式或四段（不传 --format）。返回 (状态, 错误列表, 提醒列表)：
    'ok' 无错误；'errors' 有错误（错误列表是错误原文）；'unavailable' 根本没跑起来（错误列表是原因）。"""
    if not CHECKER.exists():
        return "unavailable", [f"找不到检查脚本 {CHECKER}"], []
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as fh:
            fh.write(body + "\n")
            tmp = fh.name
        cmd = [sys.executable, "-X", "utf8", str(CHECKER), "--prompt", tmp]
        task = infer_task(body)
        if task:
            cmd += ["--task", task]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=CHECK_TIMEOUT)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return "unavailable", [f"代跑 check_prompt.py 失败：{exc}"], []
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    try:
        data = json.loads(proc.stdout)
    except (json.JSONDecodeError, ValueError):
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        return "unavailable", [f"check_prompt.py 的输出读不懂（退出码 {proc.returncode}）：{detail[-1][:200] if detail else '无输出'}"], []
    errors = [e for e in (data.get("errors") or []) if isinstance(e, str)]
    warnings = [w for w in (data.get("warnings") or []) if isinstance(w, str)]
    return ("ok" if not errors else "errors"), errors, warnings


def digest(text):
    return hashlib.sha256(("\n".join(text.splitlines())).encode("utf-8")).hexdigest()


def normalize(body):
    """删掉交付行与首尾空行，剩下的就是要核对哈希的正文。"""
    lines = []
    for raw in body.splitlines():
        line = RECEIPT_ANY.sub("", raw)
        if line != raw and not line.strip():
            continue
        lines.append(line)
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)


def looks_like_prompt(body):
    # 固定句：新句"全片不添加BGM，不添加字幕"与旧句"不添加字幕，不添加背景音乐"都认
    return bool(SHOT_HEAD.search(body) or is_full_draft(body) or OPERATION.search(body)
                or ("不添加字幕" in body and ("不添加背景音乐" in body or "BGM" in body)))


def delivery_units(text):
    """代码块内部与外部一起取：成品候选代码块 + 代码块外连续的提示词段落。"""
    units = []
    for m in FENCE.finditer(text):
        lang = m.group("lang").strip().lower()
        lang = lang.split()[0] if lang else ""
        if lang in NON_DELIVERY_LANGS:
            continue
        if looks_like_prompt(m.group("body")):
            units.append(m.group("body"))
    rest = FENCE.sub("\n", text)
    plain_runs = []
    run = []
    structured = False
    parts = re.split(r"(\n[ \t]*\n)", rest)
    for i in range(0, len(parts), 2):
        para = parts[i]
        starts_structured = bool(structured_titles(para))
        if starts_structured and run and not structured:
            plain_runs.append("".join(run))
            run = []
        structured = structured or starts_structured
        if structured or SECTION.search(para) or (run and looks_like_prompt(para)):
            if run:
                run.append(parts[i - 1] if structured else "\n\n")
            run.append(para if structured else para.strip("\n"))
            # 结构式每段可以再分自然段，保留原有空行，遇到固定句才结束这一份。
            closing = structured and any(STRUCTURED_CLOSING.match(line.strip()) for line in para.splitlines())
            if not (closing and is_structured_draft("".join(run))):
                continue
        if run:
            plain_runs.append("".join(run))
            run = []
            structured = False
    if run:
        plain_runs.append("".join(run))
    units.extend(body for body in plain_runs if is_full_draft(body))
    return units


def parse_time(value):
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(raw).timestamp()
    except ValueError:
        return None


def read_transcript(path):
    """返回解析后的行列表；读不到返回 None。"""
    if not path:
        return None
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    rows = []
    for ln in lines:
        try:
            rows.append(json.loads(ln))
        except json.JSONDecodeError:
            continue
    return rows


def entry_role(obj):
    m = obj.get("message", obj)
    return m.get("role") if isinstance(m, dict) else None


HOOK_FEEDBACK_MARKS = ("Stop hook feedback", "aigc-video 放行钩子", "aigc-video 守门",
                       "aigc-video 放行钩子", "aigc-video 守门")  # 也辨认已安装版的反馈


def is_real_user_message(obj):
    """只有用户真正打的那条才算"本轮用户消息"。
    Claude Code 的 transcript 里工具返回（tool_result）也是 role=user 的行，钩子自己上一次的拦截提示也会以
    user 身份出现；这两类都发生在作者跑完检查之后，拿它们的时间去和报告比，会把本轮刚生成的报告误判成"早于本轮"。"""
    if entry_role(obj) != "user":
        return False
    m = obj.get("message", obj)
    content = m.get("content") if isinstance(m, dict) else None
    if isinstance(content, list):
        if any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
            return False
        if not any(isinstance(c, dict) and c.get("type") in ("text", "image") for c in content):
            return False
    text = entry_text(obj).lstrip()
    if any(text.startswith(mark) or mark in text[:80] for mark in HOOK_FEEDBACK_MARKS):
        return False
    return True


def entry_text(obj):
    m = obj.get("message", obj)
    content = m.get("content", []) if isinstance(m, dict) else []
    if isinstance(content, str):
        return content
    return "\n".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")


def last_user_time(rows, path):
    """最后一条 user 消息的时间；该条没有时间字段时退回 transcript 文件 mtime（偏严，不放宽）。"""
    if rows is None:
        return None
    for obj in reversed(rows):
        if not is_real_user_message(obj):
            continue
        m = obj.get("message", obj)
        stamp = obj.get("timestamp") or (m.get("timestamp") if isinstance(m, dict) else None)
        t = parse_time(stamp)
        if t is not None:
            return t
        try:
            return Path(path).stat().st_mtime
        except OSError:
            return None
    return None


def last_assistant_text(payload, rows):
    msg = payload.get("last_assistant_message")
    if isinstance(msg, str) and msg.strip():
        return msg
    if rows is None:
        return None
    for obj in reversed(rows):
        if entry_role(obj) == "assistant":
            return entry_text(obj)
    return None


def load_reports():
    """24 小时内的全部报告 [(报告, created_at)]，ready=true 与 ready=false 都返回：交付单元只认 ready=true 的，
    “check_prompt 有 N 处错误”这种检查行认本轮 ready=false 的 light 报告（自检如实抄错误结果）。"""
    out = []
    if not GATE_DIR.exists():
        return out
    now = time.time()
    for p in sorted(GATE_DIR.glob("*.json")):
        try:
            mtime = p.stat().st_mtime
            rep = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError):
            continue
        if not isinstance(rep, dict):
            continue
        created = rep.get("created_at")
        created = float(created) if isinstance(created, (int, float)) else mtime
        if not -60 <= now - created <= DAY:
            continue
        out.append((rep, created))
    return out


def check_files(text, t_user, session_id):
    """已登记的 TXT 走和命令行相同的复核。普通链接、资料和历史查询不调用其他工具。"""
    from urllib.parse import unquote
    from video_paths import LOCAL, KIT
    from math import isfinite
    message = unquote(text).replace("\\", "/")
    base = (LOCAL/"稿件").as_posix()+"/"
    if base not in message:
        return []
    from job_files import Job, verify
    from health import compare_saved
    pattern = re.escape(base) + r"([\w .()（）-]{1,94}?)\.txt(?=$|[\s)）>\]，。、,])"
    linked = []
    for name in set(re.findall(pattern, message)):
        job = Job(name)
        _,rep = verify(job, compare_saved(KIT)["id"], fresh=True)
        stamp = rep.get("created_at")
        if (not isinstance(stamp, (int,float)) or not isfinite(stamp) or
                time.time()-stamp>DAY or stamp>time.time()+60 or (t_user is not None and stamp<t_user)):
            raise ValueError("交稿报告不是本轮。查历史可用 show --goals，重新交付请按本轮要求另开版本核对")
        if session_id and rep.get("session_id") and rep["session_id"]!=session_id:
            raise ValueError("交稿报告来自另一个会话。请在本会话核对")
        linked.append(rep)
    return linked


def check(text, t_user, session_id):
    """返回 (ok, 原因, 系统提示列表)。系统提示只在放行时输出（例如代跑通过的告知）。"""
    try:
        linked = check_files(text,t_user,session_id)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return False, "本机交付文件未通过复核　"+str(exc), []
    units = delivery_units(text)
    receipts = RECEIPT.findall(text)
    # 机械检查行只在成品候选区域里认：引用/草案/工具输出围栏（```json、```bash 等）里的 summary 不算交付行
    scan = FENCE.sub(lambda m: "\n" if (m.group("lang").strip().lower().split() or [""])[0] in NON_DELIVERY_LANGS else m.group(0), text)
    check_lines = CHECK_LINE.findall(scan)
    if not units and not receipts and not check_lines:
        return True, "", []
    reports = load_reports()
    ready_reports = [(r, ts) for r, ts in reports if r.get("ready") is True]
    matched, notes = list(linked), []
    for i, body in enumerate(units, 1):
        norm = normalize(body)
        h = digest(norm)
        same = [(r, ts) for r, ts in ready_reports
                if r.get("delivered_sha256") == h or r.get("checked_sha256") == h]
        stale = session_bad = False
        invalid = []
        good = []
        for rep, ts in same:
            if t_user is not None and ts < t_user:
                stale = True
                continue
            rs = rep.get("session_id")
            if session_id and rs and rs != session_id:
                session_bad = True
                continue
            if "job" in rep:
                try:
                    from job_files import Job, verify
                    from health import compare_saved
                    current = verify(Job(rep["job"]), compare_saved(ROOT.parent)["id"], fresh=True)[1]
                    if current != rep or h != rep["delivered_sha256"]:
                        raise ValueError("实际交付范围或报告不一致")
                except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
                    # 同一份整稿既可能是某次局改的合稿，也可能是另一次完整交付。
                    # 继续找与实际交付匹配的本轮报告，不能靠目录先后决定。
                    invalid.append(str(exc))
                    continue
            good.append(rep)
        if good:                                        # 第 1 层：本轮报告对得上
            matched.extend(good)
            continue
        if invalid:
            return False, "交付版本需重核　"+invalid[0], notes
        if stale:
            return False, (f"第 {i} 份提示词（正文哈希 {h[:8]}）的检查报告早于本轮用户消息，请为本轮要求重新检查："
                           "旧稿曾经通过不能证明它满足当前要求；轻量路径重跑 check_prompt.py --report，"
                           "全套路径重新建 requirements.json 并重跑 verify_delivery.py。"), notes
        if session_bad:
            return False, (f"第 {i} 份提示词（正文哈希 {h[:8]}）的检查报告来自另一个会话（session_id 不一致），"
                           "请在本会话为本轮要求重新运行检查脚本。"), notes
        if not is_full_draft(norm):                     # 第 3 层：局部镜头或裸操作命令
            if SHOT_HEAD.search(norm):
                return False, (f"第 {i} 份提示词（正文哈希 {h[:8]}）是局部镜头，在 {GATE_DIR} 里没有本轮"
                               "ready=true 且正文一致的检查报告；钩子拿不到父稿，代跑没有意义。"
                               "请自己跑：python3 scripts/check_prompt.py --prompt <正文.txt> --baseline <父稿.txt>"
                               "（只交部分镜头再加 --partial）--report " + str(GATE_DIR) + "/<时间戳>.json，"
                               "然后原样粘贴检查过的正文。改过稿必须重跑。"), notes
            return False, (f"第 {i} 份提示词（正文哈希 {h[:8]}）是不带四段外壳的裸操作命令，在 {GATE_DIR} 里没有本轮"
                           "ready=true 且正文一致的检查报告。操作命令要套四段外壳并自己带 --report：主体 / 场景 / 风格 / 情节，"
                           "命令句与官方必填句写在情节段开头的命令区，末尾只留固定句；然后跑 python3 scripts/check_prompt.py "
                           "--prompt <正文.txt> --task <编辑|延长|衔接> --report " + str(GATE_DIR) + "/<时间戳>.json，"
                           "原样粘贴检查过的正文。修改旧稿里的操作命令按父稿外壳，再加 --baseline <父稿.txt>。"), notes
        if OLD_SHELL.search(norm) and not is_structured_draft(norm):
            return False, (f"第 {i} 份提示词（正文哈希 {h[:8]}）带概述段或结尾段（五段 / 六段旧壳），在 {GATE_DIR} 里没有本轮"
                           "ready=true 且正文一致的检查报告。生成新稿用结构式，操作命令用四段。"
                           "修改旧稿请自己带 --baseline 出报告：python3 scripts/check_prompt.py --prompt <正文.txt> "
                           "--baseline <父稿.txt> --report " + str(GATE_DIR) + "/<时间戳>.json，然后原样粘贴检查过的正文。"), notes
        state, detail, warns = run_checker(norm)        # 第 2 层：结构式或四段完整稿，钩子代跑
        if state == "errors":
            listed = "\n".join("- " + e for e in detail)
            return False, (f"第 {i} 份提示词（正文哈希 {h[:8]}）没有本轮检查报告，钩子代跑 scripts/check_prompt.py "
                           f"发现 {len(detail)} 处错误：\n{listed}\n"
                           "修好后自己跑 `python3 scripts/check_prompt.py --prompt <正文.txt> --report "
                           + str(GATE_DIR) + "/<时间戳>.json` 再交付。"), notes
        if state == "unavailable":
            return False, (f"第 {i} 份提示词（正文哈希 {h[:8]}）没有本轮检查报告，钩子也没能代跑机械检查"
                           f"（{detail[0] if detail else '原因不明'}）。请自己跑 `python3 scripts/check_prompt.py "
                           "--prompt <正文.txt> --report " + str(GATE_DIR) + "/<时间戳>.json` 再交付。"), notes
        # 代跑只看错误；提醒照样要作者逐条裁定，把条数和前三条摘要带给用户
        brief = "；".join(w[:40] + ("…" if len(w) > 40 else "") for w in warns[:3])
        notes.append(SELF_RUN_NOTE + f"第 {i} 份代跑的待裁定提醒 {len(warns)} 条"
                     + (f"，前三条：{brief}" if warns else "") + "（钩子只看错误，提醒仍要作者逐条裁定）。")
    for pre_body, pre_req in receipts:
        if not any((str(r.get("checked_sha256", "")).startswith(pre_body)
                    or str(r.get("delivered_sha256", "")).startswith(pre_body))
                   and str(r.get("requirements_sha256", "")).startswith(pre_req) for r in matched):
            return False, (f"交付行与放行报告不一致，不要手写交付行（正文 {pre_body}｜需求 {pre_req} 对不上本轮任何一份已匹配报告）；"
                           "照抄 verify_delivery.py --response 生成的成品。"), notes
    # 机械检查行：认本轮（created_at ≥ T_user、会话相容）的 light 报告；“通过”行要求 ready=true，
    # “有 N 处错误”行认 ready=false 的报告且错误条数一致（自检如实抄错误结果是合法的）
    def this_turn(rep, ts):
        rs = rep.get("session_id")
        return (t_user is None or ts >= t_user) and not (session_id and rs and rs != session_id)
    turn_light = [r for r, ts in reports if r.get("kind") == "light" and this_turn(r, ts)]
    for kind, n_err, pre in check_lines:
        def same_sha(r):
            return str(r.get("delivered_sha256", "")).startswith(pre) or str(r.get("checked_sha256", "")).startswith(pre)
        if kind == "通过":
            ok_line = any(same_sha(r) and r.get("ready") is True for r in turn_light)
        else:
            ok_line = any(same_sha(r) and r.get("ready") is not True and len(r.get("errors") or []) == int(n_err)
                          for r in turn_light)
        if not ok_line:
            return False, (f"机械检查行与 check_prompt 报告不一致，不要手写检查行（「{kind}」这行的 sha {pre} 对不上本轮任何一份"
                           + ("ready=true 的" if kind == "通过" else "错误条数一致的")
                           + " check_prompt 报告）；照抄 `check_prompt.py --report …` 真实输出的那行 summary。"), notes
    if receipts and len(receipts) < len(units) and len(units) > 1:
        return False, f"回复里有 {len(units)} 份提示词，但交付行只有 {len(receipts)} 条；每份提示词都要各自放行。", notes
    return True, "", notes


def main():
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        payload = {}
    codex_mode = "last_assistant_message" in payload or "turn_id" in payload or payload.get("hook_event_name") == "Stop" and "cwd" in payload and "transcript_path" in payload and payload.get("transcript_path") is None
    path = payload.get("transcript_path")
    rows = read_transcript(path)
    text = last_assistant_text(payload, rows)
    t_user = last_user_time(rows, path)
    weak = rows is None and text is not None and bool(delivery_units(text) or RECEIPT.findall(text))  # 没有交付单元就不提示
    if text is None:
        ok, reason, notes = False, "读不到最后一条助手消息（transcript_path 不可读且没有 last_assistant_message），无法核对是否有未验收的提示词。", []
    else:
        ok, reason, notes = check(text, t_user, payload.get("session_id"))
    if ok:
        msgs = []
        if weak:
            msgs.append("aigc-video 放行钩子：本轮绑定较弱（无 transcript，拿不到本轮用户消息时间），只按 24 小时窗口核对了正文哈希。")
        msgs.extend(dict.fromkeys(notes))
        if msgs:
            print(json.dumps({"systemMessage": " ".join(msgs)}, ensure_ascii=False))
        elif codex_mode:
            print("{}")
        return 0
    if payload.get("stop_hook_active"):
        # 已拦过一次仍不通过：放行但明确告诉用户，不把失败改写成通过
        print(json.dumps({"systemMessage": "aigc-video 放行钩子：本次回复里的提示词未通过放行验收（" + reason + "）。这份稿只能算待验证候选。"}, ensure_ascii=False))
        return 0
    if codex_mode:
        print(json.dumps({"decision": "block", "reason": "aigc-video 放行钩子：" + reason}, ensure_ascii=False))
        return 0
    print("aigc-video 放行钩子：" + reason, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
