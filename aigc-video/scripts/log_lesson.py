#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
log_lesson.py — 向经验库追加一条记录，自动编号。

用法：
  python3 log_lesson.py --topic "景别与画外/画外人物" --phenomenon "写了陈伯仍在原位，陈伯进了特写" \
      --a "写画外人物状态→被拉进画面" --b "删掉该句→未出现" \
      --conclusion "画外人物不写" --confidence 已试 --source "0916 jimeng-...-3612.mp4"
可选：--date 2026-09-17  --file <经验库路径>
补充主库原记录：--supplement L0xx --source "新来源" [--conclusion-append "补充结论"]；与新增字段互斥。
`--topic` 必须写成 `分类/主题`，分类只能用 12 个固定分类之一，脚本强制校验，不合规不写入。
置信度只有两档：已试（本项目有能定位的成片或截图对得上，或用户本人的实测反馈——来源注明“用户实测，未绑定具体成片”并写日期）/ 未试（没有）。
只在获得当次授权后运行；来源要能定位（模型版本、提交稿、成片文件名）。
v31 起：编号从主库与同目录 archive.md 的合集里取最大值加一（归档只搬行、不腾编号）；写入后给三种非阻断提醒（stderr）：
  写法 A / B 超过 80 字（整句放案例库，这里只写关键短语）；结论超过 150 字符、来源超过 100 字符（v43 瘦身口径）；来源只有一条成片、结论又没标"单次观察"；
  主库里 `<!-- 整理于 … L0xx -->` 标记之后新增满 10 条（该跑「整理经验」了）。
并发写入靠同目录的 `.lock` 文件互斥（macOS 用 fcntl，Windows 用 msvcrt），只保证本机；跨机器靠 git 合并与 `merge_lessons.py`。
"""
import argparse, datetime, errno, os, re, sys, time
from contextlib import contextmanager
if os.name == "nt":
    import msvcrt
    fcntl = None
else:
    import fcntl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lint_lessons import cats_hint, topic_error, archive_path_for  # 12 个分类的唯一代码副本在 lint_lessons.py（与 README 同步）
from build_lessons_index import build_index, protect_package

CONF = ["已试", "未试"]
SECTION = "## 七、诊断新增"
WAY_LIMIT = 80          # 写法 A / B 列的建议上限（字），超过只提醒。可调
CONCL_LIMIT = 150       # 结论列的提醒目标（字符），超过只提醒。可调
SOURCE_LIMIT = 100      # 来源列的提醒目标（字符），超过只提醒。可调
TIDY_EVERY = 10         # 整理标记之后新增满这么多条就提醒跑「整理经验」。可调
TIDY_MARK = re.compile(r"<!--\s*整理于\s*(\d{4}-\d{2}-\d{2})\s*L(\d{3,})\s*-->")
# 来源里像成片定位的东西：mp4 / mov / jimeng-… / 视频节点… / 截图；数到一个且没写"对照 / 两跑 / 三版"就算单条成片
SOURCE_FILE = re.compile(r"\.mp4|\.mov")
SOURCE_NAME = re.compile(r"jimeng-\d{4}-\d{2}-\d{2}-\d+|视频节点\s?\d+|截图")
SOURCE_MULTI = re.compile(r"对照|两跑|两次|三版|三跑|多版|各跑|[2-9]\s*条|[两三四五六七八九]条"
                          # v47：缩写的多条来源——版本区间（v09–v12、v9~v12）、版本列举（v09/v10、v11、v12）、「X.mp4 对 v11」「v07 对 v09」。
                          # 版本号限 1–3 位、后面不跟数字（v3-20261015 是日期后缀，不算区间）；「对」前面要是 .mp4 / .mov 或版本号
                          # （对比图.mp4、针对 v3、背对 v3 不算）
                          r"|[vV]\d{1,3}\s*[–—~～至到-]\s*[vV]?\d{1,3}(?!\d)|[vV]\d{1,3}\s*[/／、,，]\s*[vV]\d{1,3}(?!\d)"
                          r"|(?:\.mp4|\.mov|[vV]\d{1,3}(?!\d))\s*对\s*(?:[vV]\d{1,3}(?!\d)|(?![vV]\d{4})[^\s对]+\.mp4)")


def reminders(a, text_after):
    """写入后的非阻断提醒，返回字符串列表。"""
    out = []
    for name, val in (("写法A", a.a), ("写法B", a.b)):
        if val != "—" and len(val) > WAY_LIMIT:
            out.append(f"{name} 列 {len(val)} 字，超过 {WAY_LIMIT} 字：这里只写关键短语，整句放案例库（references/cases/my-cases.md）")
    if len(a.conclusion) > CONCL_LIMIT:
        out.append(f"结论列 {len(a.conclusion)} 字符，超过 {CONCL_LIMIT}：只写什么条件下怎么写有效和证据边界，过程叙述放 archive「整理搬出的叙述」节")
    if len(a.source) > SOURCE_LIMIT:
        out.append(f"来源列 {len(a.source)} 字符，超过 {SOURCE_LIMIT}：只留能定位的文件名、日期和评价原话")
    hits = len(SOURCE_FILE.findall(a.source)) or len(SOURCE_NAME.findall(a.source))   # 有扩展名按扩展名数，没有再按文件名样式数
    single = hits <= 1 and not SOURCE_MULTI.search(a.source) and "用户实测" not in a.source
    if single and "单次观察" not in a.conclusion:
        out.append("来源只有一条成片、结论没标「单次观察」：只有一次的观察可能是生成波动，结论开头写「单次观察」；"
                   "整理时会提醒复核，有第二个来源再用 --supplement 补到这条")
    m = list(TIDY_MARK.finditer(text_after))
    if m:
        last = int(m[-1].group(2))
        nums = [int(n) for n in re.findall(r"^L(\d{3,})\s*\|", text_after, re.M)]
        added = len([n for n in nums if n > last])
        if added >= TIDY_EVERY:
            out.append(f"整理标记 L{last:03d} 之后主库已新增 {added} 条（≥{TIDY_EVERY}）：该跑「整理经验」了"
                       "（python3 scripts/review_lessons.py，改完更新标记）")
    return out


@contextmanager
def exclusive_lock(lk):
    """lk 以 a+b 打开。Windows 锁固定的第 0 字节（锁文件为空时先写一个字节）；其他平台用 flock。"""
    if fcntl is None:
        lk.seek(0, os.SEEK_END)
        if lk.tell() == 0:
            lk.write(b"\0")
            lk.flush()
        while True:
            lk.seek(0)
            try:
                msvcrt.locking(lk.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                time.sleep(0.05)
    else:
        fcntl.flock(lk, fcntl.LOCK_EX)
    try:
        yield
    finally:
        if fcntl is None:
            lk.seek(0)
            msvcrt.locking(lk.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(lk, fcntl.LOCK_UN)


def main():
    ap = argparse.ArgumentParser()
    new_fields = ("topic", "phenomenon", "a", "b", "conclusion", "confidence")
    for k in new_fields:
        ap.add_argument(f"--{k}")
    ap.add_argument("--source", required=True)
    ap.add_argument("--platform",help="实际入口，例如即梦画布")
    ap.add_argument("--model",help="模型名、版本及档位")
    ap.add_argument("--mode",help="参考方式、分辨率和时长等可比条件")
    ap.add_argument("--evidence",help="官方说明、同题对照、单次观察、文字回放或推测")
    ap.add_argument("--supplement", metavar="L0xx", help="补充主库已有编号的来源；不新增编号")
    ap.add_argument("--conclusion-append", help="补充模式中追加结论，不替换原结论")
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--file", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "references", "lessons", "seedance-2.5.md"))
    a = ap.parse_args()
    if a.supplement:
        if not re.fullmatch(r"L\d{3,}", a.supplement):
            ap.error("--supplement 必须是主库经验编号 L0xx")
        if any(getattr(a, k) is not None for k in new_fields):
            ap.error("--supplement 与 --topic/--phenomenon/--a/--b/--conclusion/--confidence 互斥")
    else:
        if a.conclusion_append is not None:
            ap.error("--conclusion-append 只能与 --supplement 一起使用")
        missing = [k for k in new_fields if k != "b" and getattr(a, k) is None]
        if missing:
            ap.error("新增记录缺少参数：" + ", ".join("--" + k for k in missing))
        a.b = "—" if a.b is None else a.b
        err = topic_error(a.topic)
        if err:
            sys.exit(f"--topic 必须写成 `分类/主题`：{err}\n" + cats_hint())
        if a.confidence not in CONF:
            sys.exit(f"置信度必须是 {CONF} 之一")
    if not a.source.strip():
        ap.error("--source 不能为空")
    context = [a.platform,a.model,a.mode,a.evidence]
    is_main = os.path.realpath(a.file)==os.path.realpath(ap.get_default("file"))
    if is_main or any(x is not None for x in context):
        if any(x is not None and (not x.strip() or re.search(r"[〔〕|\n\r]",x)) for x in context):
            ap.error("入口、模型、模式与证据类型一项一行，不能含竖线或〔〕")
        platform,model,mode,kind = (x.strip() if x else "未核" for x in context)
        a.source = f"〔入口={platform}，模型={model}，模式={mode}，依据={kind}〕"+a.source
    values = [a.date, a.source, a.conclusion_append, *(getattr(a, k) for k in new_fields)]
    if any("\n" in x or "\r" in x or " | " in x for x in values if x is not None):
        sys.exit("条目字段不能含换行或字段分隔符")
    path = os.path.abspath(a.file)
    try:
        protect_package(path)
        protect_package(os.path.join(os.path.dirname(path),"index.md"))
    except ValueError as exc:
        ap.error(str(exc))
    # 同目录 .lock 文件互斥：读主库、读 archive、取号、写入与重建索引都在锁内完成；merge_lessons.py 写入时拿同一把锁（锁文件路径两边写法一致，改一边要两边一起改）
    lock_path = os.path.join(os.path.dirname(path), "." + os.path.basename(path) + ".lock")
    with open(lock_path, "a+b") as lk, exclusive_lock(lk):
        text = open(path, encoding="utf-8").read()
        if a.supplement:
            lines = text.splitlines(keepends=True)
            matches = [i for i, line in enumerate(lines) if re.match(re.escape(a.supplement) + r"\s*\|", line)]
            if len(matches) != 1:
                ap.error(f"{a.supplement} 不在主库或编号重复；归档条目与不存在的编号不能补充")
            i = matches[0]
            original = lines[i].rstrip("\r\n")
            parts = original.split(" | ")
            if len(parts) != 9:
                ap.error(f"{a.supplement} 不是九字段条目，未写入")
            parts[8] += "；" + a.source
            if a.conclusion_append is not None:
                parts[6] += f"【补充 {a.date}：{a.conclusion_append}】"
            lines[i] = " | ".join(parts) + lines[i][len(original):]
            text = "".join(lines)
            nid = a.supplement
        else:
            nums = [int(n) for n in re.findall(r"^L(\d{3,})\s*\|", text, re.M)]
            apath = archive_path_for(path)
            if apath:   # 归档只搬行、不腾编号：取号要把 archive 里的编号一起算上
                nums += [int(n) for n in re.findall(r"^L(\d{3,})\s*\|", open(apath, encoding="utf-8").read(), re.M)]
            nid = f"L{(max(nums) + 1) if nums else 1:03d}"
            line = f"{nid} | {a.date} | {a.topic} | {a.phenomenon} | {a.a} | {a.b} | {a.conclusion} | {a.confidence} | {a.source}"
            if SECTION not in text:
                text = text.rstrip("\n") + f"\n\n{SECTION}\n\n"
            text = text.rstrip("\n") + "\n" + line + "\n"
        # 原子替换：先写同目录临时文件，再 os.replace；出错删掉临时文件
        tmp = path + ".tmp." + str(os.getpid())
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
        index = os.path.join(os.path.dirname(path), "index.md")
        try:
            count = build_index(path, index)
        except (OSError, UnicodeError, ValueError) as exc:
            print(nid)
            print(f'索引更新失败：主库已写入 {nid}（{path}），索引 {index} 尚未更新：{exc}。'
                  f'请用 build_lessons_index.py --file "{path}" 重建，再运行 lint_lessons.py。', file=sys.stderr)
            sys.exit(1)
    print(nid)
    print(f'主库已更新（{path}），build_lessons_index.py 已自动更新索引（{count} 条）：{index}；请运行 lint_lessons.py。', file=sys.stderr)
    for r in ([] if a.supplement else reminders(a, text)):
        print("提醒：" + r, file=sys.stderr)


if __name__ == "__main__":
    main()
