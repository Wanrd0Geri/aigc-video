# 完整提示词的质量放行

本文件是**全套路径**的放行流程；触发条件与轻量路径见 SKILL.md「流程分级」。

用于全套路径的新稿、完整操作命令和修订。走全套时每次成稿都执行适用检查；“自检”只改变报告展示，不决定是否做必要检查。概念草案按用户所要的阶段交付，不冒充已验收成稿。

## 九步执行顺序

本节只在全套路径触发后必读。轻量路径按 SKILL.md「流程分级」执行，不读取或建立这里的记录。

1. **保存真实来源**：保存原始请求、有效补充、真实父稿和当前素材，不从候选稿反推需求。素材是否存在、上传顺序、身份、来源与能否读取是事实；不可读或未知就记录缺项，不猜。修订沿用已有工作目录与 `asks.txt`，先更新全部有效历史要求和用户认可的成功项，再改稿。
2. **建立需求与锁定**：建立 requirements.json；逐字锁来自本次请求或实际父稿，语义要求逐条列出。只有本次对话、有效补充或真实父稿能作 source；记忆与无关旧文件的设定未经本次确认不升级为锁。缺少必要事实或锁定冲突时集中问一次，能独立完成的工作继续做。
3. **读取适配依据**：按入口 grep 经验分类；my-cases 只取最接近的 1 条，official-cases 取 1–2 条，按各自文件头控制展开范围。读取导演提案与全部适用工艺卡，逐项判断适用性；不为证明读过而强行采用。
4. **完成内部设计**：明确目标观感、每镜 1–2 个关键事件（观众必须看清的那一下）、每镜可见清单、起终状态、空间锚点、摄影路径，以及适用的表演、受力、特效、声音和材料响应。按动作依赖与观看目的分镜，先把可并行事件叠在主动作上，关键事件那一瞬也照常叠，只避开 writing-rules 成文主规则第 2 条列的几样；确需独立读点才占时间；不以复杂度或动作词数量自动删拍。L1–L3 只决定字段深度，不决定是否全套。摄影逐镜填写下文 camera；实际同音替换填写 pronunciation。用户要先看分镜、先定结构时，多镜新稿先以镜头表（镜号、时长、景别、关键事件、运镜及其作用）交用户确认，确认后进第 5 步；其余情况不停，直接进第 5 步（展示格式见 seedance-format 第 8 节）。
5. **按归属成文**：用 `seedance-format.md` 的外壳与 `writing-rules.md` 的信息取舍，把用户要求和采用设计落成可见句；生成类新稿按结构式写：总时长、镜数和故事走向写【剧情概述】，素材职责写【参考图】，共享媒介、材质性格（不带动作词）、光影原则、稳定表面与光源写【摄影与连续性】；操作命令用四段时，共享媒介、材质性格与光影原则放风格段，稳定表面与光源放主体/场景段，主体段只写是谁、长什么样、有几个；装饰层（材质响应、天气、衣物、背景路径）按 writing-rules「成文主规则」第 3 条不逐拍写，关键事件需要的局部材质与受光、本镜里光的变化放所属镜头，其余允许进镜内的叠加项（每拍最多一处衣物结果、背景角色首次出现）见成文主规则第 1、3 条；每拍按成文主规则第 1 条三样打底、叠加项按清单，不用总括保证句代替镜内描述（writing-rules 成文主规则第 7 条）。修订按 `revise-rules.md` 保留父稿与成功项，默认交付整份重编版、未改镜头逐字同父稿，不以全套审查为由扩大改动。
6. **作者专业审查与修复**：核对来源→需求→设计→正文，以及六域（意图与素材、构图与运镜、动作与表演、节奏与连续性、材质光影与特效、声音与交付）的关系；检查用户锁、asks、成功项、重要效果、适用性、落点、矛盾、容量、重复、否定和无必要微观安排。适用域引用本版正文并解释关系；不适用须有原请求或父稿依据。动作容量按 writing-rules 决策 D17（一条连续动作每拍 0.5 秒可行，不是通过保证）；对白按真实说话时间算。先对**实际交付正文**运行 `check_prompt.py --report ~/.aigc-video-gate/<时间戳>.json`（多轮任务带 `--asks asks.txt`），处理全部错误与警告，再把本版 coverage、checks、camera 等写进 review.json。自己造成的问题先修复重查，不增加用户确认轮次。
7. **一次独立复核**：在作者之外的**新上下文**复核；只给原始要求、素材职责、父稿、最终稿和 qa-checklist.md（按它的脚本、AI、人核三层核对，结论按下文 independent.json 记录），不给作者审查结论、理由或“已通过”口径。完整复核只做一次。

   **修复后的复核（必须走，否则第 8 步的哈希核对必然失败）**：一次完整独立复核之后，作者按复核意见修复；修完**不是**自己写一份新记录，而是把改动点（diff，或改动涉及的整镜）交回**同一个复核者**，请它只核验修复点及其关联影响（相邻镜头、被改动牵连的依赖），不重做全量审查；复核者据此出具**绑定最终正文哈希**的新 independent.json（prompt_sha256 = 最终交付那一版的 checked_sha256，context 与第一次相同，saw_author_review 仍为 false）。Claude Code 用 `SendMessage` 续用同一个子代理（同一 Agent，上下文保留），Codex 在同一会话里继续。**作者不得自己改写复核记录的哈希或结论**——手改 independent.json 的 prompt_sha256 让它对上正文，等同伪造独立复核。若修复后复核者不可达，说明情况并按无法补齐的必要缺项处理，不放行成"已验收成稿"。

   **核验修复时的报告范围（收紧）**：只有两类问题写进 `unresolved`——**① 修复点没修好；② 修复引入了新的矛盾**。复核者这一轮新看到的其它意见（第一次复核没提、与本次修复无关的改进点）写进 `suggestions` 数组，每条 `{"point": "在哪一镜哪一句", "suggestion": "建议怎么改", "reason": "为什么"}`；`suggestions` **不进 unresolved、不阻断放行**，verify_delivery 不读它，作者按需采纳或说明不改。不要用"顺手又发现几条"把放行拖成第二次全量复核。
8. **最终检查与导出**：运行 verify_delivery.py，带 `--output`、`--report`（写到 `~/.aigc-video-gate/`，文件名每次运行新取，照抄固定名会覆盖上一份报告，写法见本页「工作文件和接口」一节的命令示例）和 `--response`。requirements 中的 `complex=true` 表示本次由“严格审/约定的技术验收”触发全套路径，不表示视觉复杂；保持这项映射，供脚本要求独立复核。检查对象必须是实际要交付的那一版；正文、需求、采用设计或父稿改过就重跑，本轮用户消息之前生成的报告不算本轮验收。
9. **交付导出的正文**：ready=true 后交付 `--response` 生成的成品。提示词正文与检查行原样取自 response 文件；表头、素材用途（多镜新稿和收到新参考的单镜新稿）、多镜新稿的建议时长（见 seedance-format 第 8 节）、问题、例外和变更摘要留在代码块外。用户只要提示词时加 `--response-mode prompt-only`，内部检查不变。

**交付约定**：成品一律用 ` ```text ` 代码块；引用旧稿用 ` ```quote `，概念草案用 ` ```draft `，工具输出用 ` ```json ` / ` ```bash ` / ` ```diff `。代码块**内**只放成品正文，逐字来自 response 文件；表头（锁定 / 待你定 / 升级 / 翻译）、例外说明、变更摘要、"待你定：第 3 镜要不要换成揭开门口的横移"这类问题写在代码块**外**，不受"原样粘贴"限制。裸文本贴出来的完整稿（三个以上段落标题）一样按提示词核对；局部镜头、操作命令交付时放 ` ```text ` 代码块，钩子只在代码块里识别它们。

**放行条件（全套路径）**：检查器未执行、执行失败、版本不符、专业问题未解决、那一次必要独立复核未完成时，不能标成已验收成稿。轻量路径的放行条件见 SKILL.md「流程分级」。自己造成的问题先内部修复，复查受影响依赖后重新放行，不把每个修复都交给用户批准。无法补齐的必要缺项明确说明；用户仍要拿到草稿时标为待验证候选，不用"草案"标签偷偷降级用户要求的完整成稿。

可选宿主钩子另见 `../../hooks/README.md`；本体流程与验收不依赖钩子。

内部记录不进入视频提示词。用户只要提示词时可省略展示回执，必要检查仍完成。长度以能追查判断为准；禁止用“已检查”“合理”代替具体依据。

## 工作文件和接口

每个候选版本使用独立工作目录：原始请求/需求、正文、审查记录、原始运行结果。父稿单独保留。不要把已有交付路径用作临时文件。

requirements.json 在写稿前建立，字段如下（JSON 是内部数据）：

```json
{
  "request": "原始用户请求与有效补充原文",
  "task": "生成",
  "format": "结构式",
  "labels": [],
  "assets": [],
  "total": 8,
  "untimed": false,
  "shot_seconds": null,
  "asks": null,
  "mode": "默认",
  "rewrite_authorized": false,
  "adjudicated": null,
  "exact_locks": ["原请求或父稿里的逐字文字"],
  "requirements": [
    {"id": "R1", "source": "本次原请求或父稿的准确引文", "text": "这条要求的具体含义"}
  ],
  "complex": true,
  "complexity_reason": "全套路径恒为 true（由严格审/约定的技术验收触发）；false 时 verify_delivery 不放行。这里写明本次是用户要求严格审，还是事先约定的技术验收"
}
```

- 生成类新稿的 `format` 写 `结构式`，操作命令写 `四段`。修订沿用父稿时写 `继承`，并提供 `--baseline`。用户授权迁移时按目标任务填写，生成类写 `结构式`，操作命令写 `四段`。省略 `format` 时，有父稿按 `继承`，无父稿由检查器按正文标题识别。
- JSON 里不能写注释。complex 全套路径恒为 true（由严格审/约定的技术验收触发，不表示稿子复杂或是第一版）；false 时 verify_delivery 不放行。asks 多轮任务写 asks.txt 的路径，verify_delivery 会转发给 check_prompt；单轮任务写 null。mode、rewrite_authorized、adjudicated 是 check_prompt 的三个降噪开关（仅全量白模驱动写 "白模"，纯运镜参考写 "默认"；用户授权整镜重写父稿写 true；项目里有 adjudicated.txt 就写它的路径），自检用了什么，这里就写什么，门禁复查才和自检同一口径（v39）。 shot_seconds：无时码稿（含白模与衔接）写每镜秒数列表（有限正数，按镜号顺序，从交接卡抄），verify_delivery 转给 check_prompt --shot-seconds，和自检用同一组秒数；任何任务只要 untimed=true 就必填；衔接自动按无时码处理，untimed 省略或 false 也必填；其余有时码且未启用 untimed 的稿写 null。
- labels 按真实上传顺序，无素材明确写 []；写 `图1` 或旧写法 `图片1` 都行，脚本会归一成 `图N / 视频N / 音频N` 再与正文核对。assets 每份一条 `{ "label": "图1", "status": "read", "role": "只负责衣服", "evidence": "实际读取记录与相关可见事实" }`；读不到标 missing，不能放行。
- 精确文字用 exact_locks，新稿无需伪造父稿。语义要求须进入 requirements，不能把故事、动作、结果只留在原始请求里不核对。锁定列表由原请求建立，不从成稿倒推。**source 只能引本次对话的原请求、有效补充或真实父稿**：持久记忆、旧项目文件、以前会话里的设定不能当 requirement 的 source，除非用户在本次对话里确认过（那就引用用户本次确认的那句话）；没确认的设定留在表头"待你定"行，不进 requirements、不进 exact_locks。
- 修订时提供真实 --baseline；可用 unchanged 数组，如 `[1,3]`。局部段用 --partial，review 的 quote 与哈希对应放回父稿后的完整稿。
- 用户明确无时码或 UI 控时长时 untimed=true，仍由专业审查判断动作/对白容量；未写时码不自动意味着偷省检查。
- 自写否定默认 0 条预算（固定句不计）；其他旧外壳的修订预算见[revise-rules.md 第 13 节](revise-rules.md#13-父稿格式的继承与迁移)；逐字用户锁保留且不占预算。每条自写否定都是一条待裁定提醒，确认必要的写进 requirements 的 negative_exception 数组：

```json
"negative_exception": [
  {"sentence": "不出现现代物品。", "reason": "古装外景里群演常带手表和塑料瓶，正向写服装道具管不到画面边缘，没有等价正向写法"}
]
```

结构式的必要否定句写在【严禁】段，在 `negative_exception` 逐句点名。

每条的 sentence 必须与稿里那句**否定句整句一致**（位置按 writing-rules 附录第 62 条）；同一句重复声明、只截一个片段都不计数——四段稿点名了却在稿里找不到会直接报错，旧壳稿须点名超出[revise-rules.md 第 13 节](revise-rules.md#13-父稿格式的继承与迁移)预算的句子。verify_delivery 会先查重（重复句子直接报错），再把去重后的句子用 `--negative-exception` 传给 check_prompt 逐句核对。reason 写防什么、为什么没有等价正向写法；“质量需要”“需要”“必要”这类空话和过短的理由脚本会直接拦下——但脚本只能查长度与空话，必要性仍由专业审查判断。审查记录仍须裁定相应提醒；无据的禁止项不放行。

review.json 由真实检查产生：

```json
{
  "prompt_sha256": "check_prompt 输出的 checked_sha256",
  "requirements_sha256": "requirements.json 文件原文的 SHA-256",
  "baseline_sha256": null,
  "author": "实际作者标识",
  "reviewer": "实际审查者标识；普通自审可与作者相同",
  "coverage": [
    {"id": "R1", "status": "pass", "quote": "最终完整正文中准确存在的一段", "reason": "这段怎样兑现原要求"}
  ],
  "checks": [
    {"id": "intent_assets", "status": "pass", "quote": "最终正文原句", "reason": "意图和素材职责是否成立"},
    {"id": "composition_camera", "status": "pass", "quote": "最终正文原句", "reason": "需要看到的事如何被镜头拍到"},
    {"id": "action_performance", "status": "pass", "quote": "最终正文原句", "reason": "动作因果与表演是否成立"},
    {"id": "timing_continuity", "status": "pass", "quote": "最终正文原句", "reason": "容量与起终状态是否成立"},
    {"id": "materials_light_vfx", "status": "pass", "quote": "最终正文原句", "reason": "材料、光和特效关系是否成立"},
    {"id": "sound_delivery", "status": "pass", "quote": "最终正文原句", "reason": "声音、逐字台词、最终交付约束是否成立"}
  ],
  "camera": [
    {"id": 1, "mode": "moving", "quote": "本镜实际运镜原句", "effect_quote": "本镜可见幅度或画面变化原句", "reason": "实际路径、幅度与可读性判断；其余镜头各增一行"}
  ],
  "warnings": [],
  "unresolved": []
}
```

- 六域不得漏项，不适用使用 `{ "id": "...", "status": "na", "source": "原请求/父稿准确引文", "reason": "为什么不适用" }`。有问题记 fail/unknown，不能删掉该域让校验通过。
- coverage 必须覆盖每条需求 id；每个通过项要有正文原句和实际理由。复杂镜头组在 reason 中明确镜号、作用关系和相邻依赖，不能只引用一条结尾句代表全片已审。
- warnings 必须逐字对应本次 checker.warnings。每条使用 `{ "message": "警告原文", "decision": "false_positive 或 accepted_constraint", "quote": "正文/请求依据", "reason": "为什么它不构成未解决问题" }`。真问题先修复重跑；不能用“已修复”消掉仍存在的警告。没有素材时，对未提供 --labels 的提醒可据原请求与实际无素材集合裁定。
- camera 的 mode 只能是 moving / fixed / preserved，各自必填字段见下文「摄影」小节；作者按观看理由固定的也记 fixed，source 写「作者」。
- baseline_sha256 在有父稿时填父稿文件原文 SHA-256，无父稿为 null。需求哈希必须取文件真实文本，不能对重新序列化后的对象取哈希。

全套路径的 independent.json 最少包含：prompt_sha256、requirements_sha256、reviewer（实际独立审查者且不同于 author）、status（pass/fail/unknown）、quote（本版正文引文）、reason（具体审查发现与结论）、unresolved（问题数组），以及 context——记清楚这次复核是在哪个新上下文做的。可选 `suggestions`（核验修复那一轮的新发现，见第 7 步）：verify_delivery 只读上面这些必填字段，多出来的 suggestions 不影响放行。

```json
"context": {"kind": "subagent", "id": "Agent 子代理 independent-review-2026-09-20T21:05", "saw_author_review": false}
```

kind 只能是 subagent（Claude Code 的 Agent 子代理）、new_session（Codex 新会话或独立子任务）或 other_person（另一个真人）；id 要能事后定位到那个代理或会话；saw_author_review 必须是 false，即复核者没读过作者的审查结论。
同一上下文里换个名字不算独立；主审读完作者的全部过程和结论、再另存一份“独立结论”也不算。身份声明不是身份证明，应保留对应工具/上下文记录；作者不能自己换名补一个假独立结果。

```sh
python3 -X utf8 $HOME/Documents/Codex/aigc-video/scripts/verify_delivery.py --prompt prompt.txt --requirements requirements.json --review review.json --independent-review independent.json --report "$HOME/.aigc-video-gate/$(python3 -c 'import uuid;print(uuid.uuid4().hex)').json" --output delivered.txt --response response.md
```

修订增加 `--baseline parent.txt`，局部镜头增加 `--partial`；全套路径增加 `--independent-review independent.json`。用户只要受影响镜头时再加 `--output-scope affected`：仍审查合成完整稿，只导出本次受影响的完整镜头；其 delivered_sha256 与完整 checked_sha256 分别保存。`--response` 只在 ready=true 且写出了 `--output` 时生成，内容是拼好的成品：一个 text 代码块装着正文，下面一行“交付校验通过（正文 xx｜需求 xx）”。提示词正文及生成回执原样取自 response 文件。允许在代码块外写必要表头、问题、例外和变更摘要；这些说明不得混入可复制提示词。用户只要提示词时省略外部说明，内部检查不变。
`--report` 写到 `~/.aigc-video-gate/`（可用 `AIGC_GATE_DIR` 改）；报告里记 `created_at`，设了 `AIGC_SESSION_ID` 时还记会话标识，用来判断这份报告是不是本轮跑的。显示出来的交付行必须与本次放行报告成对一致（正文短哈希与需求短哈希同属一份报告），不手写。可选宿主钩子另见 `../../hooks/README.md`；本体流程与验收不依赖钩子。

## 证据边界

verify_delivery 会真实调用机械检查，并核对需求、正文、父稿、覆盖项、六域、素材读取声明、警告及独立复核是否匹配。它能拦截漏项、旧版本回执和未解决状态，不能证明填入的语义判断正确或读取声明真实。检查者必须实际看素材、判断镜头，行为测试必须检查真实产物和工具记录。

哈希只绑定版本，不是运行签名。Skill 文本本身不能禁止模型绕开工具；本工具只约束经其导出的已验收产物，不能声称宿主所有手工输出都已被拦截。每次付费生成仍受当次用户授权约束；文本验证不冒充成片成功。

## 本用户偏好的逐项执行记录

### 摄影（全套路径每次完整成稿必填）

review.json 增加 camera 数组，每个完整稿镜头一行，id 使用完整稿出现顺序，从1开始。即便只交付局部镜头，也核对合成完整稿各镜；无镜头标题的编辑命令使用 id=1。

```json
"camera": [
  {"id": 1, "mode": "moving", "quote": "摄影机缓慢向右横移", "effect_quote": "近处门框向左滑出，露出人物身后的窗沿", "reason": "说明本镜路线、实际幅度、时间与可读性相容"}
]
```

quote、effect_quote 必须准确存在于该镜正文，不能引用别镜来替代。缓推、横移等要有实际可见的尺度、位置、视差或显露关系变化；写了“运动”关键词或晃动衣服不代表摄影完成。关键事件与停稳按 writing-rules 决策 D05；整镜固定写清是用户要的还是作者按观看理由定的。

固定与保留的记法：

- **mode=fixed —— 本镜固定机位**：quote 引用本镜固定摄影的正文原句（首句的「固定机位」）。用户点名固定的，source 引用用户原话；作者按观看理由固定的，source 写「作者」，reason 写这镜为什么不动（说不出 6.5 节哪种作用）。
- **mode=preserved —— 保留父稿或源视频的受保护摄影**：必须提供真实父稿（--baseline）或是编辑任务，同时引用 source 和正文。原素材明确规定摄影时也须说明用户将该维度锁定的依据，不能凭读到参考图就认定固定。

旧的 fixed_by_design 名字不再用：作者按观看理由固定不需要用户确认，记 mode=fixed、source 写「作者」。写了运镜就按 moving 记可见幅度；有理由要动却写不出路线，是设计没做完，先补设计。

脚本拦截缺镜、缺本镜证据和无来源例外；真实幅度、来源是否构成明确摄影锁，仍由专业审查判断。不存在只凭字段填齐就证明运镜设计成立的保证。

### 多音字同音替换（实际替换时才填）

requirements.json 的 exact_locks 将完整原台词作为独立锁保留；包含台词的较大语段按本次授权分开记录非发音部分，不扩大替换。其他字段即使含相同字词也保持原锁。在 pronunciation 中记录完整原台词、实际发音台词、逐字改动。索引按原台词的 Unicode 字符从0开始；读音使用带声调数字的拼音（轻声5、ü写v）。这里只允许多音字在当前语境下同音同调的必要替换；没有替换可不填。

```json
"pronunciation_policy": "homophone_allowed",
"pronunciation": [
  {"original": "银行开门了。", "spoken": "银杭开门了。", "reason": "银行的行读hang2；杭同读hang2，只为确定发音",
   "replacements": [{"index": 1, "from": "行", "to": "杭", "source_pinyin": "hang2", "target_pinyin": "hang2"}]}
]
```

本用户已有一般授权，默认 homophone_allowed。当前明确字形不准替换时使用 exact_only 并保持原文；不能用一般偏好绕开当次明确要求。只替换实际发音文本，不替换屏幕文字、其他叙述、角色标识或素材名。没有发音歧义或读音不确定时不为“更稳”凑替换。

自审补充 `pronunciation_review: {"status":"pass", "entries_checked":1, "reason":"逐项说明语境读音、替换字读音同音同调，原意与说话人保持，其他字词标点和非发音字段不变", "unresolved":[]}`。机器核对位置、汉字、读音声明一致、改动穷尽和输出原句；不能认证填写的拼音正确，专业审查必须实际判断，不能编造读音通过。

先跑 check_prompt 时，将发音字段中实际采用的完整台词传给 --lock；原文与映射保存在 requirements 中，非发音锁照常原样传入。verify_delivery 会自行检查映射并从原锁计算实际发音锁，重新执行机械检查；无需伪造父稿或删除原始要求。任何发音映射变化都会改变需求哈希，必须重审。
