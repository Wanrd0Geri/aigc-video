#!/usr/bin/env python3
"""结构式检查走真实 CLI；真稿只在仓库外回归。"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent.parent
CASES = ROOT / "tests/check_cases"
BASE = (CASES / "structured_prompt.txt").read_text(encoding="utf-8")
FOUR = (CASES / "control_valid.txt").read_text(encoding="utf-8")
CLOSING = "全片不添加BGM，不添加字幕。"
BAN = "禁止镜头之间用叠化过渡。"
PART = next(line for line in BASE.splitlines() if line.startswith("镜头2"))
FIELDS = """[分镜]
镜头1｜0-2秒｜节奏：开场停一拍。
机位：固定机位。
起幅：大殿的门槛在画面下方。
过程：主角迈过门槛。
镜头2｜2-4秒｜节奏：停一拍。
机位：固定机位。
接上一镜：上一镜的响声在这里变轻。
落幅：石门横在画面中央。
全片不添加BGM，不添加字幕。
"""


class StructuredPrompt(unittest.TestCase):
    def check(self, prompt=BASE, *args, baseline=None, ask=None, code=0):
        with tempfile.TemporaryDirectory() as tmp:
            files = Path(tmp)
            draft = files / "draft.txt"
            draft.write_text(prompt, encoding="utf-8")
            cmd = [sys.executable, "-X", "utf8", str(ROOT / "scripts/check_prompt.py"), "--prompt", str(draft), *args]
            if baseline is not None:
                parent = files / "parent.txt"
                parent.write_text(baseline, encoding="utf-8")
                cmd += ["--baseline", str(parent)]
            if ask is not None:
                asks = files / "asks.txt"
                asks.write_text(f"# 父稿 v1 = parent.txt\nR1 | 10:00 | 保留动作音 | {ask} | 有效\n", encoding="utf-8")
                cmd += ["--asks", str(asks)]
            result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=15)
            self.assertEqual(result.returncode, code, result.stderr + result.stdout)
            return json.loads(result.stdout)

    WHITEBOX = (
        "视频1是粗颗粒度白模参考，仅提供站位、动线、运镜与切镜，不采用白模的外观、材质和场景。",
        "蓝色人形对应图1中的少年。",
        "镜头1：固定机位，中景，少年停在画面左侧，抬眼望向窗外。",
        "背景采用图2中的山路。",
        "最终画面采用国风漫画风格，保持角色一致性。",
    )

    def whitebox(self, sentences, *args, **kwargs):
        prompt = "\n".join([*sentences, CLOSING])
        return self.check(prompt, "--mode", "白模", "--untimed", *args, **kwargs)

    def test_whitebox_official_order(self):
        draft = self.WHITEBOX
        for role in (draft[0], draft[0].replace("粗颗粒度", "细颗粒度")):
            result = self.whitebox((role, *draft[1:]))
            self.assertEqual(result["effective_format"], "参考句序")
            self.assertFalse(any("白模句序" in w or "AP09" in w for w in result["warnings"]), result)
        # 官方句序也可以写成一段自然文。
        prose = "".join(draft).replace("镜头1：", "起幅，")
        self.assertFalse(any("白模句序" in w for w in self.whitebox([prose])["warnings"]))

    def published_whitebox_example(self):
        manual = (ROOT / "references/seedance-operations.md").read_text(encoding="utf-8")
        return manual.split("完整示例（白模决定镜头时长）", 1)[1].split("```text\n", 1)[1].split("\n```", 1)[0]

    def test_whitebox_published_example(self):
        result = self.check(self.published_whitebox_example(), "--mode", "白模", "--untimed", "--labels", "视频1,图1,图2,图3")
        self.assertEqual(result["warnings"], [])

    def test_whitebox_style_word_in_shot(self):
        example = self.published_whitebox_example()
        self.assertIn("晨光擦过老妇人的脸", example)
        draft = example.replace("晨光擦过老妇人的脸", "写实的晨光擦过老妇人的脸")
        result = self.check(draft, "--mode", "白模", "--untimed", "--labels", "视频1,图1,图2,图3")
        self.assertEqual(result["warnings"], [])

    def test_whitebox_missing_or_reversed(self):
        draft = self.WHITEBOX
        for i, name in enumerate(("视频1职责声明", "颜色或形体", "按时间线", "背景用哪张图", "最终画面风格")):
            with self.subTest(missing=name):
                warnings = self.whitebox(draft[:i] + draft[i + 1:])["warnings"]
                self.assertTrue(any("缺少" + name in w for w in warnings), warnings)
        for i in range(4):
            swapped = list(draft)
            swapped[i:i + 2] = reversed(swapped[i:i + 2])
            with self.subTest(swap=i):
                order = [w for w in self.whitebox(swapped)["warnings"] if "句序颠倒" in w]
                names = ("视频1职责声明", "颜色或形体", "按时间线", "背景用哪张图", "最终画面风格")
                self.assertEqual(len(order), 1, order)
                self.assertIn(names[i], order[0])
                self.assertIn(names[i + 1], order[0])
        for wrong in (draft[0].replace("材质和", ""), draft[0].replace("站位、动线、运镜与切镜", "参考")):
            self.assertTrue(any("缺少视频1职责声明" in w for w in self.whitebox((wrong, *draft[1:]))["warnings"]))
        self.assertTrue(any("缺少颜色或形体" in w for w in self.whitebox(
            (draft[0], draft[1].replace("对应", "就是"), *draft[2:]))["warnings"]))

    def test_whitebox_ap09_searches_whole_draft_and_inherits_parent(self):
        old = (CASES / "ap_baimo_lens.txt").read_text(encoding="utf-8")
        old = old.replace(CLOSING, "画面采用胶片质感，保持角色一致性。\n" + CLOSING)
        result = self.check(old, "--mode", "白模", baseline=old)
        self.assertEqual(result["effective_format"], "四段")
        self.assertFalse(any("AP09" in w or "白模句序" in w for w in result["warnings"]))
        self.whitebox(self.WHITEBOX, baseline=old, code=1)
        self.whitebox(self.WHITEBOX, "--format", "参考句序", baseline=old)
        missing = self.whitebox([*self.WHITEBOX[:-1], "最终画面采用国风漫画风格。"])
        self.assertTrue(any("AP09" in w for w in missing["warnings"]))

    def test_whitebox_partial_keeps_background_and_style(self):
        parent = "\n".join([*self.WHITEBOX, CLOSING])
        for source in (parent, parent.replace("。\n背景", "。背景")):
            result = self.check(self.WHITEBOX[2].replace("窗外", "门口"), "--mode", "白模", "--partial",
                                "--lock", self.WHITEBOX[3], "--lock", self.WHITEBOX[4], baseline=source)
            self.assertEqual(result["effective_format"], "参考句序")

    def test_camera_reference_keeps_default_checks(self):
        draft = "\n".join(("只参考视频1的横移。", self.WHITEBOX[2], *self.WHITEBOX[3:], CLOSING))
        result = self.check(draft, "--format", "参考句序")
        self.assertEqual(result["mode"], "默认")
        self.assertFalse(any("白模句序" in w or "AP09" in w for w in result["warnings"]))
        self.check(draft.replace(CLOSING, ""), "--format", "参考句序", code=1)

    def test_camera_contract_infers_format(self):
        for move in ("运镜", "横移", "推镜", "摇镜", "跟拍", "摄影机运动"):
            with self.subTest(move=move):
                draft = "\n".join((f"严格保持视频1的{move}，其余不采用。", *self.WHITEBOX[2:], CLOSING))
                result = self.check(draft)
                self.assertEqual(result["mode"], "默认")
                self.assertEqual(result["effective_format"], "参考句序")

    def test_c1_auto_explicit_and_inherited_format(self):
        self.assertEqual(self.check(FOUR)["effective_format"], "四段")
        for args in ((), ("--format", "结构式")):
            result = self.check(BASE, *args)
            self.assertEqual(result["effective_format"], "结构式")
            self.assertTrue(any("结构式" in line for line in result["checked"]))
        result = self.check(BASE, "--format", "继承", baseline=BASE)
        self.assertEqual(result["effective_format"], "结构式")
        result = self.check(BASE, baseline=FOUR, code=1)
        self.assertTrue(any("没有继承父稿" in e for e in result["errors"]))
        self.check(FOUR, "--format", "结构式", code=1)

    def test_c2_optional_ban_required_sections_and_last_line(self):
        no_ban = BASE.replace(f"【严禁】\n{BAN}\n\n", "")
        self.check(no_ban)
        self.check(BASE.replace("【分镜】", "【分镜:自然段】"))
        for bad, expected in (
            (BASE.replace("【参考图：资产绑定】\n", ""), "缺少段落标题：【参考图】"),
            (BASE.replace("【分镜】\n", ""), "缺少段落标题：【分镜】"),
            (BASE.replace("【分镜】", "【严禁】\n【分镜】"), "段落标题重复：【严禁】"),
            (BASE.replace(f"【严禁】\n{BAN}\n\n", "").replace("【分镜】", f"【严禁】\n{BAN}\n【分镜】"), "段落标题顺序不对"),
            (BASE + "补一句。\n", "固定句不在正文最后一行"),
            (no_ban.replace(CLOSING, f"{BAN}\n{CLOSING}"), "倒数第二行"),
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, "\n".join(self.check(bad, code=1)["errors"]))

    def test_c3_scope_timing_density_and_shot_labels(self):
        scoped = BASE.replace(BAN, BAN + "\n镜头4（8-9秒）：严禁出现黑框。")
        result = self.check(scoped, "--total", "8", "--density-line", "8")
        self.assertEqual(result["stats"]["shots"], 3)
        self.assertEqual(result["stats"]["total_seconds"], 8)
        self.assertIn("镜2 字数密度", "\n".join(result["checked"]))
        self.assertIn("【分镜】里没有 6 字以上的复读短语", result["checked"])
        self.assertTrue(any("超过参考线 8" in w for w in result["warnings"]))
        self.assertIn("时码不连续", "\n".join(self.check(BASE.replace("3-6秒", "4-6秒"), code=1)["errors"]))
        self.assertIn("时码总和", "\n".join(self.check(BASE, "--total", "9", code=1)["errors"]))
        labeled = BASE.replace("摄影机向前推近。", "机位：摄影机向前推近。过程：主角过门。")
        warning = next(w for w in self.check(labeled)["warnings"] if "镜内标签" in w)
        self.assertIn("过程：", warning)
        self.assertFalse(any("镜内标签" in w for w in self.check(labeled, baseline=labeled)["warnings"]))
        local_label = BASE.replace("摄影机向前推近。", "摄影机向前推近。接上一镜：飞剑落到门外。")
        self.assertTrue(any("接上一镜：" in w and "镜内标签" in w for w in self.check(local_label)["warnings"]))

    def test_c3_one_take_inside_one_shot_is_local(self):
        local = BASE.replace("摄影机向前推近。", "一镜到底，摄影机向前推近。")
        self.assertFalse(any("一镜到底却有多个镜头标题" in w for w in self.check(local)["warnings"]))
        for global_take in (BASE.replace("3D渲染", "一镜到底，3D渲染"),
                            BASE.replace("摄影机向前推近。", "全片用一镜到底，摄影机向前推近。")):
            self.assertTrue(any("一镜到底却有多个镜头标题" in w for w in self.check(global_take)["warnings"]))

    def test_c3_partial_protects_timing_unchanged_asks_and_suffix(self):
        part = PART.replace("剑尖磕石一声。", "剑尖敲石两声。") + "\n"
        result = self.check(part, "--partial", "--unchanged", "1,3", baseline=BASE, ask="剑尖敲石两声")
        self.assertEqual(result["stats"]["shots"], 3)
        self.assertIn("未改镜头 [1, 3] 与父稿逐字一致", result["checked"])
        self.assertTrue(any(BAN.rstrip("。") in w for w in result["warnings"]))
        result = self.check(part.replace("3-6秒", "4-6秒"), "--partial", "--unchanged", "2", baseline=BASE, ask="缺失的声音", code=1)
        for expected in ("与父稿", "被标为未改", "没有落点"):
            self.assertIn(expected, "\n".join(result["errors"]))
        changed_tail = BASE.replace(BAN, "只保留硬切。")
        self.check(changed_tail, "--unchanged", "3", baseline=BASE)
        result = self.check(part + "【严禁】\n" + BAN, "--partial", baseline=BASE, code=1)
        self.assertTrue(any("收尾" in e for e in result["errors"]))
        bad_title = part.replace("镜头2（3-6秒）：", "镜头2｜3-6秒｜")
        result = self.check(bad_title, "--partial", baseline=BASE, code=1)
        self.assertTrue(any("第 1 行用了全角竖线" in e for e in result["errors"]))

    def test_c3_inherited_pipe_field_lines_and_new_reference_errors(self):
        result = self.check(FIELDS, "--unchanged", "1,2", baseline=FIELDS)
        self.assertEqual(result["stats"]["shots"], 2)
        self.assertEqual(result["stats"]["total_seconds"], 4)
        self.assertFalse(any("镜内标签" in w or "冒号" in w for w in result["warnings"]))
        changed = FIELDS.replace("上一镜的响声在这里变轻。", "上一镜的响声在这里消失。")
        result = self.check(changed, baseline=FIELDS, code=1)
        self.assertIn("引用性措辞：上一镜", result["errors"])
        self.assertTrue(any("接上一镜：" in w and "镜内标签" in w for w in result["warnings"]))
        retimed = FIELDS.replace("2-4秒", "2-5秒")
        self.assertIn("全角竖线", "\n".join(self.check(retimed, baseline=FIELDS, code=1)["errors"]))

    def test_c4_synopsis_optional_claims_and_mismatch(self):
        self.check(BASE.replace("总时长8秒，3个镜头，", ""))
        result = self.check(BASE.replace("总时长8秒，3个镜头", "总时长9秒，4个镜头"), code=1)
        for expected in ("总时长9秒", "4个镜头"):
            self.assertTrue(any("剧情概述" in e and expected in e for e in result["errors"]))

    def test_c5_assets_bound_by_line_and_platform_labels(self):
        labels = "图1,图片2,图3,图4,图5,视频1,音频1"
        all_types = BASE.replace("【剧情概述", "视频1：门柱的样子。\n音频1：铜铃音。\n【剧情概述", 1)
        self.assertIn("素材", "\n".join(self.check(all_types, "--labels", labels)["checked"]))
        bad = all_types.replace("巨钟样子参考图5", "巨钟样子参考图5，钟声参考音频9")
        result = self.check(bad, "--labels", labels, code=1)
        for expected in ("【参考图】", "使用了但未声明的素材"):
            self.assertTrue(any("音频9" in e and expected in e for e in result["errors"]))
        refs = BASE.replace("图3：大殿，飞檐下挂着一排铜铃。", "图3：大殿，只用于镜头1。\n图片3：飞檐，只在镜头2出现。")
        result = self.check(refs)
        self.assertTrue(any("图3" in w and "两行" in w for w in result["warnings"]))
        self.assertEqual(sum("样子参考图3" in w for w in result["warnings"]), 2)
        only_mention = BASE.replace("图3：大殿，飞檐下挂着一排铜铃。", "大殿参考图3。")
        self.assertIn("【参考图】", "\n".join(self.check(only_mention, code=1)["errors"]))

    def test_c6_global_shot_local_time_and_legacy_sections(self):
        safe = BASE.replace("方向：暖光", "方向：风格：暖光").replace("铜钟余音渐低。", "第2秒，铜钟余音渐低。")
        result = self.check(safe)
        self.assertFalse(any("【摄影与连续性】" in w and "时间" in w or "风格段里有时序" in w for w in result["warnings"]))
        timed = BASE.replace("方向：暖光", "方向：第2秒暖光")
        self.assertTrue(any("【摄影与连续性】" in w and "第2秒" in w for w in self.check(timed)["warnings"]))

    def test_c7_bans_use_one_line_and_require_whole_exception(self):
        text = BASE.replace(BAN, "保持硬切；禁止溶解。")
        self.assertEqual(sum(w.startswith("否定句：") for w in self.check(text)["warnings"]), 1)
        self.assertFalse(any(w.startswith("否定句：") for w in self.check(text, "--negative-exception", "保持硬切；禁止溶解。")["warnings"]))
        result = self.check(text, "--negative-exception", "保持硬切", code=1)
        self.assertIn("整句一致", "\n".join(result["errors"]))
        many = BASE.replace(BAN, "\n".join([BAN, "画框只用圆角。", "保留石阶。", "禁止黑框。", "禁止标记。", "禁止雾幕。"])).replace("铃声响一声。", "铃声响一声。不要任何声音。")
        result = self.check(many, "--negative-exception", BAN)
        self.assertTrue(any("【严禁】有 6 行" in w for w in result["warnings"]))
        self.assertTrue(any(w.startswith("否定句：不要任何声音") for w in result["warnings"]))
        self.assertEqual(sum(w.startswith("否定句：") for w in result["warnings"]), 6)

    def test_c8_pipes_and_allowed_colons(self):
        good = BASE.replace("铜钟余音渐低。", "台词语言：中文普通话。主角低声说：{听：钟响了。}")
        self.assertFalse(any("冒号" in w for w in self.check(good)["warnings"]))
        extra = good.replace("方向：暖光", "方向：补充：暖光").replace("布纹细密", "布纹：细密")
        self.assertEqual(sum("冒号" in w for w in self.check(extra)["warnings"]), 2)
        for text in (BASE, FOUR):
            with self.subTest(structured=text == BASE):
                bad = text.replace("下", "｜下", 1) if text == BASE else text.replace("柔光", "柔｜光")
                self.assertIn("全角竖线", "\n".join(self.check(bad, code=1)["errors"]))
                self.check(bad, baseline=bad)

    def test_c9_operations_warn_and_keep_existing_required_checks(self):
        for task, command in (
            ("编辑", "编辑视频1。视频1是唯一编辑母版，保持人物动作不变。"),
            ("延长", "向后延长视频1。要求延长自然、动作衔接流畅，禁止生硬切镜、禁止物体凭空出现。"),
            ("衔接", "无缝衔接视频1和视频2，不修改视频1和视频2。"),
        ):
            with self.subTest(task=task):
                structure = BASE.replace("【剧情概述", "视频1：素材原片。\n" + ("视频2：后续原片。\n" if task == "衔接" else "") + "【剧情概述", 1)
                structure = structure.replace("总时长8秒", command + "\n总时长8秒")
                result = self.check(structure, "--task", task)
                self.assertTrue(any("操作命令用四段装法，见 seedance-operations 第 0.5 节" in w for w in result["warnings"]))
        op = (CASES / "extend_ok.txt").read_text(encoding="utf-8")
        self.assertFalse(any("操作命令用四段装法" in w for w in self.check(op, "--task", "延长")["warnings"]))
        result = self.check(BASE, "--task", "编辑", code=1)
        self.assertTrue(any("编辑命令" in e for e in result["errors"]))


if __name__ == "__main__":
    unittest.main()
