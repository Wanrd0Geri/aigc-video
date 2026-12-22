"""本机稿件与检查记录。按版本名定位，不按助手、修改时间或相似文件名猜。"""
from __future__ import annotations

from contextlib import contextmanager
import json
from deliver import normalized
from pathlib import Path
import re
import unicodedata

from log_lesson import exclusive_lock
from scene import file_hash, read_file, sha
from video_paths import LOCAL, safe_output, gate_dir

SCHEMA = "video-job/1"


def key(value):
    value = unicodedata.normalize("NFC", value)
    if (not re.fullmatch(r"[\w][\w .()（）-]{0,93}", value) or value[-1] in " ."
            or value.lower().endswith(".txt")
            or re.fullmatch(r"(?i)(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", value)
            or len(value.encode()) > 200):
        raise ValueError("版本名用短的场次和版本，不带路径、扩展名或特殊符号")
    return value


def inside(*parts):
    out = LOCAL
    for part in ("", *parts):
        out = out / part
        if out.is_symlink():
            raise ValueError("本机记录含外部链接，请核对原件")
    if safe_output(out) != out or not out.is_relative_to(LOCAL):
        raise ValueError("本机记录路径异常")
    return out


class Job:
    def __init__(self, name):
        self.name = key(name)
        self.root = inside("任务", self.name)
        self.spec = inside("任务", self.name, "要求.json")
        self.file = inside("稿件", self.name + ".txt")
        self.whole = inside("任务", self.name, "合回.txt")
        self.report = gate_dir() / ("交稿-" + self.name + ".json")
        if self.report.is_symlink():
            raise ValueError("交稿报告不能经链接指向其他文件")

    @contextmanager
    def writing(self):
        lock = inside("任务", "写入.lock")
        lock.parent.mkdir(parents=True, exist_ok=True)
        with lock.open("a+b") as handle, exclusive_lock(handle):
            yield

    def load(self):
        outer = json.loads(read_file(self.spec))
        if not isinstance(outer, dict) or not isinstance(outer.get("plan"), dict):
            raise ValueError("没有完整的要求记录")
        record = outer["plan"]
        if (record.get("name") != self.name or record.get("schema") != SCHEMA
                or fingerprint(record) != outer.get("id")):
            raise ValueError("要求记录被改动或版本名不匹配，取原记录核对")
        return record

    def full(self, plan):
        return self.whole if plan["once"].get("partial") else self.file


def fingerprint(obj):
    return sha(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                          allow_nan=False))


def sources(paths):
    return {str(p): file_hash(p) for p in dict.fromkeys(paths)}


def check_sources(plan):
    for path, expected in plan["sources"].items():
        p = Path(path)
        if not p.is_file() or file_hash(p) != expected:
            raise ValueError("取材后原件已变化或缺失，核对后用新版本取稿　" + str(p))
    for path in plan["absent"]:
        if Path(path).exists():
            raise ValueError("取材后新增了清单，先看变更，再开新版　" + path)


def by_path(path):
    """识别本包导出的父稿。交付的是一镜时，下轮按合回的整稿取材。"""
    p = Path(path).expanduser().resolve()
    if p.parent == inside("稿件") and p.suffix == ".txt":
        j = Job(p.stem)
        if j.spec.exists() or j.report.exists():
            return j
    if p.parent.parent == inside("任务") and p.name == "合回.txt":
        return Job(p.parent.name)
    return None


def verify(job, current=None, *, fresh=False):
    """复核已输出的字节和版本。历史稿可作来源，不冒充当前版本的检查。"""
    plan = job.load()
    report = json.loads(read_file(job.report))
    if not isinstance(report, dict):
        raise ValueError("交稿报告缺失")
    stamp = report.pop("receipt_id", None)
    if not stamp or stamp != fingerprint(report):
        raise ValueError("交稿报告内容有变")
    report["receipt_id"] = stamp
    if (report.get("workspace") != "aigc-video" or not report.get("package_id")
            or report["package_id"] != plan["version"] or report.get("ready") is not True
            or report.get("errors") or report.get("job") != job.name
            or report.get("plan_id") != fingerprint(plan)
            or report.get("kind") != ("full" if plan["once"].get("brief") else "light")):
        raise ValueError("交付的版本、要求或检查结果不匹配")
    if current is not None and report["package_id"] != current:
        raise ValueError("检查对应另一版技能包，历史记录可查，当前交付须重新核对")
    if fresh:
        check_sources(plan)
    for path, raw, field in [(job.file, "file_bytes", "delivered_sha256"),
                                  (job.full(plan), "full_bytes", "checked_sha256")]:
        content = read_file(path)
        if sha(content) != report[raw] or sha(normalized(content.decode("utf-8-sig"))) != report[field]:
            raise ValueError("交付文件或合回整稿已变化　" + str(path))
    return plan, report
