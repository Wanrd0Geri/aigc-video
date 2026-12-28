#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
shot_sheets.py <视频> [更多视频] --out <新目录> [--expect 镜数] [--cuts 1.2,3.4] [--frames 4]

把片子按镜头排成编号拼图，只回传几行摘要，逐帧数据留在文件里。只读原片，不联网，不评好坏。
产出（每条片一个子目录）：
  总览.png      每镜一格，给总控和导演快速认镜
  逐镜_01.png…  每镜一行起，首格是切进来后的第一帧，末格是切走前的最后一帧，中间约每 0.8 秒一格，每行开头都标镜号
  逐镜.json     每镜起止时间、起止帧、每格对应的帧号
秒数按每一帧实际的显示时间算，变帧率的片子也对得上。两个切点挨得太近时并成一个，附近几帧标「近」照样贴出来。
证据边界：格子之间发生的事看不到，接触瞬间、节奏、口型和声音要回原片看；自动切点会漏、会多，--expect 对不上时先核切点。
自动切点宁可多切也少漏，特效糊满画面时会多出一两镜，片尾露出的参考板也算一镜；镜号以拼图为准，要和稿子的镜号对，先看总览。
坏片、解码不完整、有几条画面轨的不出拼图，原片不动。
退出码：0 做完；2 参数、依赖或读片出错。
"""
import argparse
import json
import math
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
for folder in (HERE.parents[1] / "aigc-video" / "scripts",):
    if (folder / "extract_frames.py").is_file():
        sys.path.insert(0, str(folder))

COLS, CELL, PAD, LABEL, PAGE = 4, 384, 6, 22, 1560   # 每行格数、格宽、间距、字条高、单页最高
MIN_SHOT = 0.12                                       # 比这还短的切点间隔并掉，免得闪光被当成切镜，附近的帧仍贴出来
CHANGE, JUMP = 0.78, 1.55                             # 切点线，按两条暗色打戏定的，换画风先核切点
STEP = 0.8                                            # 长镜头约每几秒一格
LIMIT = 600                                           # 单次读片最多跑几秒
MAX_SECONDS = 180                                     # 单条上限，整场成片请先切段


class Bad(Exception):
    pass


def tools():
    try:
        from extract_frames import find_tool
    except ImportError as error:
        raise Bad(f"找不到同包的抽帧器 aigc-video/scripts/extract_frames.py（{error}）")
    found = [find_tool("ffmpeg"), find_tool("ffprobe")]
    if not all(found):
        raise Bad("需要 ffmpeg 和 ffprobe，没找到。先说明，不自行安装。")
    try:
        import numpy
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as error:
        raise Bad(f"需要 Pillow 和 NumPy：{error}")
    return found[0], found[1], numpy, (Image, ImageDraw, ImageFont)


def call(cmd):
    try:
        done = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=LIMIT)
    except subprocess.TimeoutExpired:
        raise Bad("读片超时")
    if done.returncode:
        raise Bad(done.stderr.decode("utf-8", "replace").strip()[-300:] or "读片失败")
    return json.loads(done.stdout)


def probe(ffprobe, video):
    """返回片子信息和每一帧的显示时间（秒，从片头算）。"""
    base = [ffprobe, "-v", "error", "-protocol_whitelist", "file", "-of", "json"]
    data = call(base + ["-show_streams", "-show_format", str(video)])
    pictures = [s for s in data.get("streams", []) if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")]
    if len(pictures) != 1:
        raise Bad("没有画面轨" if not pictures else f"有 {len(pictures)} 条画面轨，先核对原件要看哪条")
    v = pictures[0]
    seconds = float(data["format"].get("duration") or 0)
    if seconds > MAX_SECONDS:
        raise Bad(f"片长 {seconds:.0f} 秒，超过 {MAX_SECONDS} 秒，先切段再做")
    packets = call(base + ["-select_streams", str(v["index"]), "-show_entries", "packet=pts_time,flags", str(video)]).get("packets", [])
    if str(v.get("nb_frames", "")).isdecimal() and len(packets) < int(v["nb_frames"]):
        raise Bad(f"片子不完整：标着 {v['nb_frames']} 帧，只读到 {len(packets)} 帧")
    shown = [p for p in packets if "D" not in p.get("flags", "")]
    if not shown or any("pts_time" not in p for p in shown):
        raise Bad("读不出每一帧的时间")
    begin = float(data["format"].get("start_time") or 0)
    times = sorted(float(p["pts_time"]) - begin for p in shown)
    if seconds <= 0:
        raise Bad("读不出时长")
    # 手机竖拍的片子，编码是横的，靠旋转信息立起来；像素也可能不是正方形
    turn = next((s["rotation"] for s in v.get("side_data_list", []) if "rotation" in s), 0)
    wide, high = v["width"], v["height"]
    sar = [int(x) for x in re.findall(r"\d+", v.get("sample_aspect_ratio") or "1:1")]
    if len(sar) == 2 and all(sar):
        wide = round(wide * sar[0] / sar[1])
    if round(abs(float(turn))) % 180 == 90:
        wide, high = high, wide
    return {"宽": wide, "高": high, "帧率": round(len(times) / seconds, 3), "秒": round(seconds, 2), "画面轨": v["index"],
            "音轨": sum(s.get("codec_type") == "audio" for s in data["streams"])}, times


def frames_of(ffmpeg, video, info, count, np):
    """一帧一帧往外给缩小的画面，不把整条片装进内存。解码有一点错就停，帧数对不上也停。"""
    height = max(2, round(CELL * info["高"] / info["宽"] / 2) * 2)
    size, got = CELL * height * 3, 0
    with tempfile.TemporaryFile() as errors:
        run = subprocess.Popen([ffmpeg, "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file", "-i", str(video),
                                "-map", f"0:{info['画面轨']}", "-fps_mode", "passthrough", "-vf", f"scale={CELL}:{height}:flags=lanczos,setsar=1",
                                "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors)
        timer = threading.Timer(LIMIT, run.kill)
        timer.start()
        try:
            while len(raw := run.stdout.read(size)) == size:
                yield np.frombuffer(raw, dtype=np.uint8).reshape(height, CELL, 3)
                got += 1
            code = run.wait()
        finally:
            timer.cancel()
            run.kill()
            run.stdout.close()
            run.wait()
        errors.seek(0)
        said = errors.read().decode("utf-8", "replace").strip()
    if code or said or raw or got != count:
        raise Bad(f"画面没有完整解码（应有 {count} 帧，解出 {got} 帧）" + (f"：{said[-200:]}" if said else ""))


def cut_frames(frames, np):
    """切点：这一格和上一格构图、颜色都变了，而且变得比前后几格突然。暗戏、快打也能用，闪光和特效遮满画面时会多报。"""
    diff, change, before = [], [], None
    for frame in frames:
        h, w = frame.shape[:2]
        tiny = frame[: h // 9 * 9, : w // 16 * 16].reshape(9, h // 9, 16, w // 16, 3).mean((1, 3), dtype=np.float32)
        layout = tiny.mean(2) - tiny.mean()
        thin = frame[::2, ::2]
        shades = np.concatenate([np.bincount(thin[..., c].ravel() >> 3, minlength=32) for c in range(3)]) / thin.size
        if before is None:
            diff.append(0.0)
            change.append(0.0)
        else:
            size = np.linalg.norm(layout) * np.linalg.norm(before[1]) + 1e-6
            diff.append(float(np.abs(tiny - before[0]).mean()))
            change.append(1 - float((layout * before[1]).sum() / size) + float(np.abs(shades - before[2]).sum()))
        before = (tiny, layout, shades)
    n, diff = len(diff), np.array(diff)
    found = []
    for i in range(1, n):
        near = np.r_[diff[max(1, i - 5): i], diff[i + 1: i + 6]]
        jump = diff[i] / (np.median(near) + 0.5) if len(near) else 0
        if change[i] >= CHANGE and jump >= JUMP:
            found.append((i, float(change[i] * jump)))
    return found


def merge_close(cuts, times):
    """cuts：[(帧号, 变化量)]。挨得太近的几个切点只留变化最大的那个，另外返回被并掉的，供看片时核对。"""
    kept, dropped = [], []
    for n, size in sorted(cuts):
        if kept and times[n] - times[kept[-1][0]] < MIN_SHOT:
            small = (n, size) if size <= kept[-1][1] else kept.pop()
            dropped.append(small[0])
            if small[0] != n:
                kept.append((n, size))
        else:
            kept.append((n, size))
    return [n for n, _ in kept], dropped


def manual_cuts(seconds, times, end):
    """手填的切点照单全收，只换算成最近的那一帧。"""
    found = set()
    for t in seconds:
        n = min(range(len(times)), key=lambda i: abs(times[i] - t)) if math.isfinite(t) and 0 < t < end else 0
        if n == 0:
            raise Bad(f"切点 {t:g} 秒不在片子里，要大于 0、小于 {end:.2f}")
        found.add(n)
    return sorted(found)


def shots_from(cuts, total):
    starts = [0, *cuts]
    return [(a, b - 1) for a, b in zip(starts, starts[1:] + [total])]


def pick(first, last, times, per_shot, close=()):
    """首尾必取，中间按时间等间隔，长镜头按 STEP 一直加；被并掉的切点连同前后一帧也取。"""
    span = times[last] - times[first]
    want = min(last - first + 1, max(per_shot, round(span / STEP) + 1))
    inside = range(first, last + 1)
    chosen = {first, last}
    for i in range(1, want - 1):
        chosen.add(min(inside, key=lambda n: abs(times[n] - times[first] - span * i / (want - 1))))
    near = {n for c in close for n in (c - 1, c, c + 1) if first <= n <= last}
    return sorted(chosen | near), near


def font(ImageFont, size):
    for name in ("msyh.ttc", "PingFang.ttc", "/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/STHeiti Medium.ttc", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def draw(rows, frames, pil, path):
    """rows：每行是 [(帧号, 字条), …]。"""
    Image, ImageDraw, ImageFont = pil
    height = next(iter(frames.values())).shape[0]
    step = height + LABEL + PAD
    sheet = Image.new("RGB", (COLS * (CELL + PAD) + PAD, len(rows) * step + PAD), (18, 20, 24))
    pen, face = ImageDraw.Draw(sheet), font(ImageFont, 15)
    for r, row in enumerate(rows):
        for c, (n, label) in enumerate(row):
            x, y = PAD + c * (CELL + PAD), PAD + r * step
            pen.text((x + 3, y + 1), label, fill=(255, 214, 102) if label.startswith("镜") else (210, 214, 220), font=face)
            sheet.paste(Image.fromarray(frames[n]), (x, y + LABEL))
    sheet.save(path)


def one(video, out, args, kit):
    ffmpeg, ffprobe, np, pil = kit
    info, times = probe(ffprobe, video)
    total, end = len(times), max(info["秒"], times[-1])
    if args.cuts is not None:
        cuts, close = manual_cuts(args.cuts, times, end), []
    else:
        cuts, close = merge_close(cut_frames(frames_of(ffmpeg, video, info, total, np), np), times)
    record, rows, cover, wanted = [], [], [], set()
    for i, (a, b) in enumerate(shots_from(cuts, total), 1):
        stop = times[b + 1] if b + 1 < total else end
        chosen, near = pick(a, b, times, args.frames, close)
        for k in range(0, len(chosen), COLS):
            rows.append([(n, (f"镜{i:02d}{'续' if k else ''}  " if j == 0 else "") + f"{times[n]:.2f}s  帧{n}" + ("  近" if n in near else ""))
                         for j, n in enumerate(chosen[k:k + COLS])])
        cover.append(((a + b) // 2, f"镜{i:02d}  {times[a]:.2f}–{stop:.2f}s"))
        wanted |= {*chosen, (a + b) // 2}
        record.append({"镜": i, "起秒": round(times[a], 3), "止秒": round(stop, 3), "起帧": a, "止帧": b, "取帧": chosen})
    frames = {n: f for n, f in enumerate(frames_of(ffmpeg, video, info, total, np)) if n in wanted}
    out.mkdir(parents=True)
    per_page = max(1, PAGE // (next(iter(frames.values())).shape[0] + LABEL + PAD))
    pages = []
    for k in range(0, len(rows), per_page):
        name = f"逐镜_{k // per_page + 1:02d}.png"
        draw(rows[k:k + per_page], frames, pil, out / name)
        pages.append(name)
    draw([cover[k:k + COLS] for k in range(0, len(cover), COLS)], frames, pil, out / "总览.png")
    data = {"原片": str(video), **info, "帧数": total, "镜数": len(record), "切点来源": "手填" if args.cuts is not None else "自动，要核",
            "并掉的切点帧": close, "拼图": pages, "镜头": record}
    (out / "逐镜.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    odd = args.expect is not None and args.expect != len(record)
    print(f"{video.name}：{info['秒']} 秒，{info['宽']}×{info['高']}，{info['帧率']:g} 帧/秒，{'有' if info['音轨'] else '无'}音轨，"
          f"{len(record)} 镜" + (f"（稿子 {args.expect} 镜，对镜号前先看总览）" if odd else ""))
    print("  切点(秒)：" + " ".join(f"{s['起秒']:.2f}" for s in record[1:])
          + (f"；另有 {len(close)} 处切点挨得太近，已并掉，看标「近」的格子" if close else ""))
    print(f"  拼图：{out}  总览.png + {len(pages)} 张逐镜")


def numbers(text):
    try:
        found = [float(x) for x in re.split(r"[,，\s]+", text.strip()) if x]
        if not found:
            raise ValueError
        return found
    except ValueError:
        raise argparse.ArgumentTypeError("切点写成秒数，用逗号隔开")


def main():
    p = argparse.ArgumentParser(description="按镜头排编号拼图")
    p.add_argument("videos", nargs="+")
    p.add_argument("--out", required=True)
    p.add_argument("--expect", type=int)
    p.add_argument("--cuts", type=numbers, help="自动切点不准时手填，单位秒")
    p.add_argument("--frames", type=int, default=COLS)
    args = p.parse_args()
    try:
        if len(args.videos) > 1 and (args.cuts is not None or args.expect is not None):
            raise Bad("--cuts 和 --expect 一次只对一条片")
        if not 2 <= args.frames <= 12:
            raise Bad("--frames 填 2 到 12")
        kit, root = tools(), Path(args.out).resolve()
        for name in args.videos:
            video = Path(name).resolve()
            if not video.is_file():
                raise Bad(f"找不到视频：{video}")
            out = root / video.stem
            if out.exists():
                raise Bad(f"目录已存在，换一个新目录：{out}")
            one(video, out, args, kit)
        return 0
    except (Bad, OSError, ValueError, KeyError) as error:
        print(f"没做成：{error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
