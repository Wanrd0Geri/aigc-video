#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""shot_sheets.py 自测：只用本机合成的小片，不联网。py -3 -B -X utf8 scripts/test_shot_sheets.py"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("shot_sheets.py")
sys.path.insert(0, str(SCRIPT.parent))
import shot_sheets as s  # noqa: E402

FFMPEG, _, np, _ = s.tools()


def clip(path, looks, seconds=1.0, size="320x180", audio=False):
    parts, joins = [], ""
    for i, look in enumerate(looks):
        parts += ["-f", "lavfi", "-i", f"{look}=s={size}:r=24:d={seconds}"]
        joins += f"[{i}:v]format=yuv420p,setsar=1[v{i}];"
    graph = joins + "".join(f"[v{i}]" for i in range(len(looks))) + f"concat=n={len(looks)}[v]"
    if audio:
        parts += ["-f", "lavfi", "-i", f"sine=d={seconds * len(looks)}"]
    cmd = [FFMPEG, "-v", "error", *parts, "-filter_complex", graph, "-map", "[v]"]
    cmd += ["-map", f"{len(looks)}:a"] if audio else []
    subprocess.run(cmd + ["-c:v", "libx264", str(path)], check=True, stdin=subprocess.DEVNULL)


def run(*args):
    done = subprocess.run([sys.executable, "-B", "-X", "utf8", str(SCRIPT), *map(str, args)], capture_output=True, text=True, encoding="utf-8")
    return done.returncode, done.stdout, done.stderr


class Sheets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def data(self, stem, out="拼图"):
        return json.loads((self.dir / out / stem / "逐镜.json").read_text(encoding="utf-8"))

    def test_cuts_and_edges(self):
        clip(self.dir / "三镜.mp4", ["testsrc", "smptebars", "rgbtestsrc"], audio=True)
        code, text, err = run(self.dir / "三镜.mp4", "--out", self.dir / "拼图", "--expect", 3)
        self.assertEqual((code, err), (0, ""))
        got = self.data("三镜")
        self.assertEqual([x["起帧"] for x in got["镜头"]], [0, 24, 48])
        self.assertEqual([x["止帧"] for x in got["镜头"]], [23, 47, 71])
        for shot in got["镜头"]:
            self.assertEqual((shot["取帧"][0], shot["取帧"][-1]), (shot["起帧"], shot["止帧"]))
        self.assertIn("有音轨，3 镜", text)
        self.assertNotIn("稿子", text)
        self.assertLessEqual(len(text.splitlines()), 3)

    def test_expect_note_and_manual_cuts(self):
        clip(self.dir / "一镜.mp4", ["testsrc"], seconds=2)
        code, text, _ = run(self.dir / "一镜.mp4", "--out", self.dir / "拼图", "--expect", 2)
        self.assertEqual(code, 0)
        self.assertIn("稿子 2 镜", text)
        code, _, _ = run(self.dir / "一镜.mp4", "--out", self.dir / "手填", "--cuts", "0.5，1.25")
        self.assertEqual((code, [x["起帧"] for x in self.data("一镜", "手填")["镜头"]]), (0, [0, 12, 30]))

    def test_portrait_and_many(self):
        clip(self.dir / "竖.mp4", ["testsrc"], size="180x320")
        clip(self.dir / "横.mp4", ["smptebars"])
        code, text, _ = run(self.dir / "竖.mp4", self.dir / "横.mp4", "--out", self.dir / "拼图")
        self.assertEqual(code, 0)
        self.assertEqual((self.data("竖")["高"], self.data("横")["宽"]), (320, 320))

    def test_refuses(self):
        clip(self.dir / "片.mp4", ["testsrc"])
        (self.dir / "坏.mp4").write_bytes(b"not a video")
        self.assertEqual(run(self.dir / "坏.mp4", "--out", self.dir / "a")[0], 2)
        self.assertEqual(run(self.dir / "没有.mp4", "--out", self.dir / "a")[0], 2)
        self.assertFalse((self.dir / "a" / "坏").exists())
        self.assertEqual(run(self.dir / "片.mp4", "--out", self.dir / "b")[0], 0)
        self.assertEqual(run(self.dir / "片.mp4", "--out", self.dir / "b")[0], 2)

    def make(self, name, *args):
        path = self.dir / name
        subprocess.run([FFMPEG, "-v", "error", *map(str, args), str(path)], check=True, stdin=subprocess.DEVNULL)
        return path

    def test_close_cuts(self):
        """挨得太近的切点并成一个，附近的帧仍然贴出来；手填的一个都不并。"""
        times = [n / 24 for n in range(72)]
        self.assertEqual(s.merge_close([(23, 1.0), (24, 5.0), (60, 2.0)], times), ([24, 60], [23]))
        self.assertEqual(s.merge_close([(24, 5.0), (25, 1.0), (26, 1.0)], times), ([24], [25, 26]))
        chosen, near = s.pick(24, 71, times, 4, [25, 26])
        self.assertTrue({24, 25, 26, 27, 71} <= set(chosen))
        self.assertEqual(near, {24, 25, 26, 27})
        self.assertEqual(s.manual_cuts([1, 1.08], times, 3), [24, 26])
        self.assertEqual(s.shots_from([24, 60], 72), [(0, 23), (24, 59), (60, 71)])

    def test_bad_manual_cuts(self):
        clip(self.dir / "片.mp4", ["testsrc"])
        for bad in ("5", "0", "nan", "，"):
            self.assertEqual(run(self.dir / "片.mp4", "--out", self.dir / "c", "--cuts", bad)[0], 2, bad)
        self.assertFalse((self.dir / "c").exists())

    def test_truncated(self):
        """尾巴被截掉的片子，开头照样能放，也不能当成好片。"""
        whole = self.make("整.mp4", "-f", "lavfi", "-i", "testsrc=s=320x180:r=24:d=2", "-movflags", "+faststart")
        data = whole.read_bytes()
        (self.dir / "残.mp4").write_bytes(data[: int(len(data) * 0.93)])
        self.assertEqual(run(whole, "--out", self.dir / "a")[0], 0)
        code, _, err = run(self.dir / "残.mp4", "--out", self.dir / "a")
        self.assertEqual((code, (self.dir / "a" / "残").exists()), (2, False), err)

    def test_long_shot_keeps_step(self):
        times = [n / 24 for n in range(24 * 60)]
        chosen, _ = s.pick(0, len(times) - 1, times, 4)
        self.assertLessEqual(max(times[b] - times[a] for a, b in zip(chosen, chosen[1:])), 0.9)
        rows_first = chosen[::s.COLS]
        self.assertGreater(len(rows_first), 10)

    def test_variable_frame_rate(self):
        """前 1 秒每秒 12 帧，后 1 秒每秒 24 帧：第 1 秒就是第 12 帧。"""
        path = self.make("变.mp4", "-f", "lavfi", "-i", "testsrc=s=320x180:r=24:d=2", "-vf", "select='gte(t,1)+not(mod(n,2))'", "-fps_mode", "vfr")
        self.assertEqual(run(path, "--out", self.dir / "a", "--cuts", "1")[0], 0)
        shot = self.data("变", "a")["镜头"][1]
        self.assertEqual((shot["起帧"], shot["起秒"], shot["止帧"]), (12, 1.0, 35))

    def test_rotated_and_two_pictures(self):
        flat = self.make("横.mp4", "-f", "lavfi", "-i", "testsrc=s=320x180:r=24:d=1")
        up = self.make("立.mp4", "-display_rotation", "90", "-i", flat, "-c", "copy")
        self.assertEqual(run(up, "--out", self.dir / "a")[0], 0)
        self.assertEqual((self.data("立", "a")["宽"], self.data("立", "a")["高"]), (180, 320))
        two = self.make("两轨.mp4", "-i", flat, "-i", flat, "-map", "0:v", "-map", "1:v", "-c", "copy")
        code, _, err = run(two, "--out", self.dir / "a")
        self.assertEqual(code, 2)
        self.assertIn("2 条画面轨", err)


if __name__ == "__main__":
    unittest.main()
