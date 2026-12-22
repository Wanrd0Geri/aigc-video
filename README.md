![aigc-video · 提示词导演](assets/banner.jpg)

<div align="center">

# aigc-video

[![Changelog](https://img.shields.io/badge/%E5%8F%98%E6%9B%B4%E8%AE%B0%E5%BD%95-v2.0.4-f2b84b.svg)](aigc-video/CHANGELOG.md)
[![Models](https://img.shields.io/badge/即梦_·_Seedance_·_可灵_·_HappyWan-不限一家-1f6feb.svg)](aigc-video/references/platforms.md)
[![Hosts](https://img.shields.io/badge/Claude_Code_·_Codex_·_Gemini-共用一份-blueviolet.svg)](#安装)
[![Lessons](https://img.shields.io/badge/经验库-持续积累-2ea043.svg)](aigc-video/references/lessons/)
[![Lexicon](https://img.shields.io/badge/词库-镜头·动作·光线·表演·特效-2ea043.svg)](aigc-video/references/lexicon/)

<br>

**告诉它人物、场景、动作和想要的感受，它写出能直接拿去生成的视频提示词。**

<br>

它先想观众这一刻看到什么、什么时候看懂，再定机位、动作、表演和声音。<br>
写法跟着戏走，不套固定格式；同一份稿可以拿去不同的视频模型。<br>
成片发回给它，它先说这场戏成不成立，再说哪里没拍出来、最少改哪几句。

```bash
git clone https://github.com/Wanrd0Geri/aigc-video ~/Documents/Codex/aigc-video
bash ~/Documents/Codex/aigc-video/install.sh
```

[能做什么](#能做什么) · [两个入口](#两个入口) · [八条原理](#八条原理) · [安装](#安装) · [更新记录](aigc-video/CHANGELOG.md)

</div>

---

## 能做什么

| 你说 | 你拿到 |
|---|---|
| 写一条新片：人物、场景、动作、时长、素材 | 一份完整提示词，按这场戏选写法 |
| 只说感受：「太平了」「不够帅」 | 指出缺什么，给具体拍法和理由；方向明确或你说「你定」，就直接写 |
| 只要分镜，先不写提示词 | 分镜；你点头后再写全文 |
| 「只改第 4 镜」 | 交回整份新稿，其他镜头一字不动；定过的台词和说话人会再核一遍 |
| 延长、编辑、首尾帧、宫格、白模、参考运镜 | 按平台实际要求写好的操作命令 |
| 发回成片或截图，说说你的看法 | 先判断想要的感受成不成立，再给最小改法；只看不改也行 |
| 「整理经验」 | 哪些值得留、能合并、互相冲突；你同意才改 |

直接这样说就行：

```
「少年主角站在积雪的大殿屋脊上，远处是极光下的山城；他一沉一蹬跃起，金臂在空中划出一道光，
  落在更高一层的屋脊上压低身子抬眼。6 秒单镜，国风写实 CG，运镜你定，别拖沓。」

「第 4 镜她的反应太平了，其他镜头别动。」

「这条成片第 3 秒他飞出画框了，帮我看看是哪句没写对。」
```

---

## 两个入口

| 入口 | 管什么 |
|---|---|
| [aigc-video](aigc-video/SKILL.md) | 写新稿、改稿、分镜、查稿、平台操作命令、查写法、整理经验 |
| [aigc-video-review](aigc-video-review/SKILL.md) | 看成片、比较几版、诊断表演、节奏、对白和动作 |

两个入口共用一套方法和经验，文件夹要放在一起，不能只拿走一个。总导读是[从这里开始](从这里开始.md)。

---

## 八条原理

写新稿和自检前先过一遍。下面是白话版，原文和出处见 [principles.md](aigc-video/references/principles.md)。

| # | 原理 | 举个例子 |
|:--:|:---|:---|
| 01 | **写看得见的、在动的东西，别写判断。** | 写「看向右前方」，成片可能转向左；要写从这个机位能看到哪些部位、画框切在哪 |
| 02 | **写了具体的东西，模型就会把它画出来。** | 写「有房子那么大」，会画出一座房子；写「龙卷风柱」，会画出一根实心柱子 |
| 03 | **参考图和参考视频，比文字说了算。** | 场景图的构图会出现在开场；白模的方块会被画成立方体，写文字也改不了 |
| 04 | **要求「一直不变」会让主体在画框里一动不动，要求「全都装下」会把镜头拉远。** | 写「位置大小不变」，主体在画框里一动不动、只剩背景在动；写「露出全身」，模型会自己拉成远景 |
| 05 | **一条成片不做归因；朝向、形状、构图不对，先看已有的同稿结果。** | 有同稿的其他结果就一起比较；没有就记为单次观察 |
| 06 | **时长多长，就写多少内容；塞满了就会丢。** | 1 秒里塞两个以上不相连的动作，就容易漏拍或糊成一团 |
| 07 | **白模只用来定怎么动、什么时候动；长相看角色图，环境看场景图和文字。** | 白模的方块和颜色会被原样画出来，所以只拿它定机位、路线和节奏 |
| 08 | **特效有参考视频，比用文字描述准。** | 文字写的特效形状会乱跳；只能用文字写闪电时，写清数量、粗细、分叉 |

这些多数来自即梦 Seedance 的成片，换别的模型时先当参考，不当定律。

---

## 安装

各个助手共用一份文件：

```bash
git clone https://github.com/Wanrd0Geri/aigc-video ~/Documents/Codex/aigc-video
bash ~/Documents/Codex/aigc-video/install.sh
```

`install.sh` 把两个入口用软链挂到 Claude Code（`~/.claude/skills`）和 Codex（`~/.codex/skills`）；Gemini 的 `~/.gemini/config/skills` 已经存在时也一起挂。原来占着位置的链接或文件夹会先搬到 `~/Documents/Codex/skill-backups/`，不删除。装完重开会话。

需要 Python 3.10 以上（只用标准库）和 ffmpeg（看成片抽帧用。Mac：`brew install ffmpeg`；Windows：`winget install Gyan.FFmpeg`）。

**检查装好没有**：

```bash
python3 -B -X utf8 ~/Documents/Codex/aigc-video/aigc-video/scripts/care.py check
python3 -B -X utf8 ~/Documents/Codex/aigc-video/aigc-video/scripts/test_common.py
```

第一条打印的 `version` 要和 [版本.json](版本.json) 里的 `id` 一样，第二条要全部通过。

**Windows**（还没有在 Windows 上实测）：命令里的 `python3` 换成 `py -3`，在 PowerShell 里挂目录联接：

```powershell
$repo = "$HOME\Documents\Codex\aigc-video"
foreach ($d in "$HOME\.claude\skills", "$HOME\.codex\skills") {
  New-Item -ItemType Directory -Force $d | Out-Null
  foreach ($n in "aigc-video", "aigc-video-review") {
    if (Test-Path "$d\$n") { Write-Warning "$d\$n 已存在，先核对它指向哪里"; continue }
    New-Item -ItemType Junction -Path "$d\$n" -Target "$repo\$n" | Out-Null
  }
}
```

**更新**：`git pull`。从 v1.5 或更早的版本升上来，多做两步，顺序不能反：

1. 接过收尾挂钩的，**先关掉再 `git pull`**：备份后，从 `~/.claude/settings.json` 删掉含 `stop_gate.py` 的那一条，从 `~/.codex/hooks.json` 删掉含 `codex_stop_adapter.py` 的那一条，别的不动。它指着旧位置的文件，文件挪走后会报错，每次回完话都可能被拦一下。
2. 拉完再跑一次 `install.sh`，因为入口从仓库根目录挪进了子文件夹。Windows 先把旧的目录联接搬走，再照上面那段重挂。

**收尾挂钩默认不接**。交稿时已经核对过，`hooks/` 里的代码只供离线核查。切换和退回的细节见 [setup.md](aigc-video/references/setup.md)。

---

## 仓库里有什么

```
从这里开始.md          总导读
版本.json              这一版每个文件的校验值
aigc-video/            写稿、改稿、分镜、查写法、整理经验
  SKILL.md             入口
  references/          原理、方法、工艺卡、词库、案例、经验库、各平台适用范围
  scripts/             取资料、开稿、交稿核对、换电脑接稿、维护与自检
  CHANGELOG.md         v2.0 起的变更记录
aigc-video-review/     看成片、比较几版、诊断
install.sh             把两个入口挂到各个助手
CHANGELOG-archive.md   v1.5 及更早的记录
```

改这个 skill：在 dev 分支上改，上面两条检查都过了，再合并到 main。做法见 [maintenance.md](aigc-video/references/maintenance.md)。

---

<div align="center">
<sub>版本号是本 skill 自己的，不对应任何视频模型的版本</sub>
</div>
