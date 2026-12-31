# 用 AI 把 PDF 乐谱转成可编辑的 MSCZ

用《晨光》的四小节练习一次完整的转谱。你会让 AI 从 PDF 读出音符、休止和歌词，写成 MusicXML，再用 MuseScore Studio 校对，保存为能继续修改和播放的 `晨光.mscz`。

**[下载练习包 lesson.zip](https://github.com/aobohe/pdf-to-mscz/raw/refs/heads/main/downloads/lesson.zip)**　·　[下载 4K 教程视频（3 分 43 秒）](https://github.com/aobohe/pdf-to-mscz/raw/refs/heads/main/downloads/tutorial-4k.mp4)　·　[下载中文字幕 SRT](https://github.com/aobohe/pdf-to-mscz/raw/refs/heads/main/downloads/tutorial.srt)

## 作为 AI Agent Skill 安装与使用

```bash
npx skills add aobohe/pdf-to-mscz
```

支持 Claude Code、OpenAI Codex、Antigravity / Gemini CLI、Cursor 和 Orca。安装范围仅包含轻量的 [`skills/pdf-to-mscz/`](skills/pdf-to-mscz/SKILL.md) 技能目录，排除 `downloads/` 和 `images/`。

- `SKILL.md` 提供面向中低推理强度模型精简后的主流程入口（`plan → transcribe → fix → review → ready`）。
- `scripts/workflow.py` 统一状态机入口，负责断点续跑、跨页调拍号/谱号/延音交接、宽行左右半幅放大图（`zoom_crops`）与 `review` 逐行上下拼接对照图（`compare_strips`）。
- `scripts/build_musicxml.py` 将紧凑 JSON 编译为 MusicXML 4.0（支持附点全音符 `w.`、字典和弦、全休止挂文字、英文连字符自动分音节，拒绝缺声部/拼错字段）。
- `scripts/render_pdf_pages.py` 将 PDF 谱页渲染为图片，并基于五线谱与左侧连线聚类自动分系统切图（兼容扫描背透噪点与隐藏空谱表）。
- `scripts/staff_hints.py` 可选本地符头提示与调号预填（需 Pillow 与 NumPy），辅助定位音高与复核差异。
- `scripts/validate_musicxml.py` 校验 MusicXML 结构、小节时值、声部一致性与同音连续圆滑线预警（`same_pitch_slur`）。
- `scripts/to_mscz.py` 通过 MuseScore Studio 4 CLI 转换为 `.mscz` 并校验包体、谱表与小节数，支持 PNG 与预览音频导出。
- `references/` 收录紧凑格式说明（`compact.md`）、符头核对说明（`heads.md`）、分步入口（`manual.md`）、转谱规则、MuseScore 排错说明和提示词。
- `assets/` 提供 MusicXML 4.0 起稿模板与紧凑 JSON 四小节示例。

手动安装时，克隆仓库或从 [GitHub Releases](https://github.com/aobohe/pdf-to-mscz/releases) 下载对应版本的 `pdf-to-mscz-v*.zip`，将 `pdf-to-mscz` 放入 `~/.agents/skills/pdf-to-mscz` 或所用 Agent 的技能目录中。

安装后，在 Agent 对话中指定原谱，例如「读取 `pdf-to-mscz/SKILL.md`，按 `workflow.py` 流程把 `晨光.pdf` 完整转为可编辑的 `.mscz`，逐页对图核对并列出校验结果与疑点」。

Skill 与脚本采用 MIT 协议，教程图文、练习包与视频采用 CC-BY-4.0 协议。详见 [LICENSE](LICENSE)。

### 版本更新记录

#### [v1.2.0](https://github.com/aobohe/pdf-to-mscz/releases/tag/v1.2.0) — 面向中低强度模型的全流程状态机与真实谱面加固

- **统一状态机与精简入口**：新增 `scripts/workflow.py`，将流程调度、断点续跑、跨页状态交接（调号、拍号、谱号、未闭合延音/连线）和逐页审核令牌收口到脚本；`SKILL.md` 由约 10.7 KB 精简至 4.5 KB，短谱默认连续执行至完成。
- **堵住静默丢音漏洞**：`build_musicxml.py` 严格拒绝漏声部、拼错声部 ID、缺谱表、未知字段与重复 JSON 键；导出 `.mscz` 后回读 `.mscx` 核对实际谱表数与每表小节数；`validate_musicxml.py` 新增同音连续圆滑线预警（`same_pitch_slur`），拦截将跨小节延音误录为圆滑线的问题。
- **真实扫描件切图与多粒度视觉辅助**：`render_pdf_pages.py` 改用五线谱与左侧连线聚类分行，解决扫描背透噪点误合并谱行问题，并兼容隐藏空谱表；宽谱行自动生成带 8% 重叠的左右半幅放大图（`zoom_crops`）；`review` 阶段自动生成「原谱在上、导图在下」的逐行上下拼接对照图（`compare_strips`）。
- **可选本地符头与调号提示**：新增 `scripts/staff_hints.py`，在存在 Pillow 与 NumPy 时自动按当前调号预填调内升降，过滤 `/8` 复合拍号数字圆环误报，跳过全休止小节误报，并在无提示行给出显式精核警示。
- **真实乐谱紧凑语法补齐**：新增附点全音符 `w.`（12/8 拍标配）、字典和弦字符串 `"p": "D5+D6"`、全休止挂文字 `{"p":"wr","words":"Andante"}`、英文连字符自动分音节（`begin`/`middle`/`end`），并补全 `references/compact.md` 已支持记谱字段。
- **跨模型与沙箱兼容**：优化 `transcribe` 指引避免保守模型（如 GPT-6 Luna 中高档）在复杂谱面空骨架早退；识别受限沙箱下 macOS MuseScore CLI `PasteBoard exit -6` 错误并自动指引改用 `--xml-only` 交付经校验的 MusicXML。
- **自动化测试扩展**：单元测试由 8 项扩展至 **41 项**（`python3 -m unittest discover -s tests -v`）。

#### [v1.0.1](https://github.com/aobohe/pdf-to-mscz/releases/tag/v1.0.1) — 紧凑 JSON 编译器、分系统切图与导出增强

- 新增 `scripts/build_musicxml.py` 紧凑 JSON 编译器与 `assets/score-spec-example.json` 示例，降低模型直接手写冗长 MusicXML 的出错率。
- `scripts/render_pdf_pages.py` 新增分系统切图支持；`scripts/to_mscz.py` 新增自定义 PNG DPI 导出与预览音频导出。
- 扩展 `scripts/validate_musicxml.py` 跨声部、音域及未闭合记号检查，并新增首批 8 项单元测试。

#### [v1.0.0](https://github.com/aobohe/pdf-to-mscz/releases/tag/v1.0.0) — Agent Skill 初版

- 首次将 PDF 转 MSCZ 指南打包为可复用 Agent Skill（`skills/pdf-to-mscz/`）。
- 提供 `SKILL.md`、PDF 渲染脚本、MusicXML 4.0 校验脚本、MuseScore CLI 转换脚本、起稿模板、转谱规则、排错表与提示词模板。

### v1.2.0 测试结果

测试环境：macOS、Python 3.10、MuseScore Studio 4.7.8 CLI。全部盲测均在隔离目录从零执行，完成后与独立参考工程自动逐事件比对，并解包 `.mscz` 独立回读 MIDI 音高（未做 GUI 点选或人工试听）。

- **单元测试**：`python3 -m unittest discover -s tests -v` **41 项全部通过**（0 跳过）。

#### 1. 规则与合成练习谱盲测（含扫描版与 6/8 复合拍号）

| 测试样例 | 谱面特征 | 测试模型 | 流程阶段 | 事件匹配 | 歌词 / 延音 / 速度 |
| --- | --- | --- | --- | --- | --- |
| 《晨光》练习谱 | 1 页 4 小节单声部 | 基线模型 | `ready` | 13/13 (100%) | 全部一致 |
| 两页合唱加钢琴 | 2 页 24 小节，SATB + 钢琴，跨页延音 | Gemini Helium (Low) / GPT-6 Luna (Low) | `ready` | **216/216 (100%)** | 跨页延音 2/2 一致 |
| 扫描灰度练习谱 | 1 页 8 小节无文字层，G 大调 4/4→3/4，♩=84 | Gemini Helium (Low) | `ready` | **94/94 (100%)** | 23/23 · 2/2 · 准确 |
| 同上 | 同上 | GPT-6 Luna (Low) | `ready` | **93/94 (98.9%)** | 22/23 · 0/2（v1.2.0 已新增同音圆滑线预警） |
| 6/8 拍保留样例 | 1 页 8 小节，F 大调 1 降，♩.=60，跨行延音 | Gemini Helium (Low) | `ready` | **81/81 (100%)** | 23/23 · 2/2 · 准确 |
| 全新未见 6/8 扫描谱 | 1 页 8 小节无文字层，降 E 大调 3 降 + 临时还原，♩.=66 | Gemini Helium (Low) | `ready` | **80/80 (100%)** | 23/23 · 2/2 · 准确 |

#### 2. 真实复杂乐谱单页盲测（非 MuseScore 排版与真实背透扫描件）

| 真实谱面（单页节选） | 模型与推理档位 | 最终阶段 | 编译报错 | 命中率（vs 已核对工程） | 说明 |
| --- | --- | --- | --- | --- | --- |
| 中文混声四部加钢琴出版谱<br>（12/8 拍三降，6 谱表，6 小节） | Gemini Helium (Medium) | `ready` | **0 次** | **167/172 (97.1%) 精确命中** | S/T/钢琴右手 72 音/左手附点全音符 `w.` 12 音全 100% |
| 同上 | Gemini Helium (High) | `ready` | **0 次** | 162/172 (94.2%) 音高命中 | 钢琴右手 72/72 全对 |
| 同上 | GPT-6 Luna (Low / Medium / High) | `review` 草稿 | 0–3 次 | 64.5% / 46.5% / 54.1% | 沙箱内自动切 `--xml-only` 过校验（0 错 0 警），诚实保留待核草稿 |
| 英文合唱加钢琴背透影印扫描件<br>（4/4 拍，隐藏空谱表，双声线，频繁换谱号，14 小节） | Gemini Helium (Low) | `ready` | **0 次** | **87/142 (61.3%)** | 较无切图/无对照图版本（43.0%）提升 +18.3%，人声 30%→85% |
| 同上 | Gemini Helium (Medium) | `ready` | **0 次** | **110/142 (77.5%)** | 较无半幅放大图（45.8%）提升 +31.7%，英文连字符规范分音节 |
| 同上 | Gemini Helium (High) | `ready` | 1 次 | **130/142 (91.5%)** | 钢琴左手 46/49，含琶音、渐强弱与圆滑线 |
| 同上 | GPT-6 Luna (Medium) | `review` 草稿 | 1 次 | 24/142 (16.9%) | 自动切 `--xml-only` 过校验，因模糊扫描把握不足诚实停在草稿 |

> **选型建议与边界**：`v1.2.0` 的流程与校验已同时兼容 Gemini Helium 与 GPT-6 Luna；规则短谱两者均可稳定跑通，面对多谱表真实出版谱或模糊背透扫描件时，推荐优先使用 **Gemini Helium（Medium / High）** 或更强视觉模型，并在生成 `.mscz` 后配合 MuseScore 人工听审复核。

## 开始前要准备什么？　00:00

| 准备项 | 怎么做 |
| --- | --- |
| 练习文件 | **从这个仓库只需下载 `lesson.zip`**。原谱、指南、提示词和参考答案都在里面，无需下载整个仓库。 |
| MuseScore Studio | 从 [MuseScore 官网](https://musescore.org/zh-hans) 安装电脑桌面版。已安装即可跳过。 |
| AI 应用 | 选择能看懂谱图、能打开电脑文件夹并写入文件的桌面应用。只有附件功能时，见下方的网页版说明。 |
| 可选视频 | 可直接跟着本页图文做。视频有中文旁白和画面字幕，只有需要单独的字幕文件时才下载 SRT。 |

下图是模拟界面，按钮名称可能随应用而异。各节标题旁的时间对应视频进度，点图可放大。

<details>
<summary>我只有网页版 AI，怎么跟做？</summary>

解压练习包后，跳过第 2 步。在支持看图的对话里附上 `晨光.pdf` 和 `通用转谱.md`。如果不能附加 Markdown 文件，就打开指南，复制正文到对话中。

按照第 3 步先读谱，再要求 AI 提供可下载的 `晨光.musicxml`。下载后放入 `合唱乐谱/晨光`。如果只收到代码，请复制完整的 MusicXML，从 XML 声明或 `<score-partwise` 开始，直到 `</score-partwise>` 结束，不要复制解释或代码框标记。粘贴到纯文本编辑器，选择 UTF-8 编码，保存为 `晨光.musicxml`。确认文件末尾没有多出的 `.txt`。然后接着做第 4 步。

</details>

> 只用有权交给相应服务处理的乐谱。即使应用直接读写本地文件，也可能把内容交给云端模型处理。练习时只开放下面的「合唱乐谱」文件夹。

## 1　解压，找到原谱　00:23

在下载目录找到 `lesson.zip`。Windows 上右键选择「全部提取」，Mac 上双击解压。打开解压后的文件夹，找到下面两个并排的目录。

```text
合唱乐谱/
├── 通用转谱.md
├── 跟做提示词.txt
└── 晨光/
    └── 晨光.pdf

参考答案/
├── 晨光.musicxml
└── 晨光.mscz
```

练习包已建好视频中的目录。打开 `晨光.pdf`，放大到能分清音符和休止符。把 `跟做提示词.txt` 打开放在旁边，里面有六条可复制的指令。`通用转谱.md` 留给 AI 读取，**参考答案最后再打开**。

[<img src="images/01-folder.png" width="600" alt="进入合唱乐谱的晨光子文件夹，确认里面有晨光.pdf">](images/01-folder.png)

## 2　把总文件夹设为项目　00:55

1. 启动桌面 AI 应用，在侧栏找到「项目 / Project」，点旁边的 **＋**，选择「打开文件夹」。有些应用把这个入口叫「添加项目」。
2. 选中 **合唱乐谱**，点「打开」。选这一层，AI 才能同时找到指南和各首歌的子文件夹。
3. 在侧栏的「合唱乐谱」项目下新建对话。

[<img src="images/02-project.png" width="600" alt="点击项目旁的加号，在添加项目菜单中选择打开文件夹">](images/02-project.png)

发送第 1 条提示词，先确认 AI 找对了位置。

```text
请列出「晨光」文件夹里的文件名，先不要修改任何文件。
```

第一次练习应该只看到 `晨光.pdf`。若找不到，检查项目名、文件夹层级和应用的读取权限。

[<img src="images/03-check.png" width="600" alt="对话回复找到一份文件，路径为晨光/晨光.pdf">](images/03-check.png)

## 3　先核对读谱结果，再生成文件　01:19

**先读谱。** 在同一对话里发送第 2 条提示词。下面的简版也可以直接复制。

```text
请按「通用转谱.md」读取「晨光/晨光.pdf」。
逐拍列出前四小节的音高、时值、休止和歌词。
标出看不清的地方，先不要写文件。
```

[<img src="images/04-read.png" width="600" alt="提示词写明指南、原谱路径和需要逐拍核对的内容">](images/04-read.png)

**对照原谱。** 这首练习是高音谱号、4/4 拍、单声部，共四小节。第一小节的「晨、光、越、过」依次唱 C4、D4、E4、G4，每个字一拍。请继续检查其余三小节，读错的地方先在对话里纠正。

[<img src="images/05-result.png" width="600" alt="第一小节示例回复，按拍列出音高、时值和歌词">](images/05-result.png)

若 AI 只读出了歌词，把完整的一行五线谱截成清晰的图片，保留谱号、拍号和歌词。将图片存入同一曲目文件夹，告诉 AI 图片路径，再请它读一次。合唱谱要把同一行的所有声部一起截进去。

**再写入文件。** 核对后发送第 3 条提示词。

```text
请把核对后的四小节写成完整的 MusicXML，保留音符、休止和歌词。
保存到「晨光/晨光.musicxml」，不要覆盖已有文件。
检查各小节时值，告诉我实际保存路径。
```

[<img src="images/06-write.png" width="600" alt="要求生成 MusicXML，保存到晨光子文件夹并保留原稿">](images/06-write.png)

回到电脑上的 `合唱乐谱/晨光`，确认 `晨光.musicxml` 出现在 PDF 旁边，大小不为零。若只收到代码，先检查应用能否在这个目录新建文件。直接把 PDF 的后缀改成 `.musicxml` 无法转谱。

## 4　在 MuseScore Studio 打开乐谱　01:55

启动 MuseScore Studio，点 **文件 → 打开**。Windows 可按 `Ctrl + O`，Mac 可按 `⌘ + O`。进入 `合唱乐谱/晨光`，选中刚生成的 **晨光.musicxml**，点「打开」。

[<img src="images/07-open.png" width="600" alt="在打开窗口中选中晨光.musicxml，保留同目录的原始 PDF">](images/07-open.png)

导入报错时，复制完整的错误信息，回到项目对话，把它贴到第 6 条提示词末尾。请 AI 另存一份修正版，再打开新文件检查。

## 5　逐拍校对，听第二小节的停顿　02:09

先看首尾。开头有四个四分音符，最后一个字「窝」唱满四拍。选中第一个音符，点播放，重点听「坡」和「照」之间有没有空出一拍。

| 第 1 拍 | 第 2 拍 | 第 3 拍 | 第 4 拍 |
| --- | --- | --- | --- |
| 小、山 | 坡 | **休止** | 照 |
| A4、G4，各半拍 | E4，一拍 | 空一拍 | G4，一拍 |

视频 **02:17–02:36** 有两段钢琴示范。先听完整旋律，再听第二小节的两种弹法。第一遍故意把「坡」弹长一拍，第二遍才和原谱一致。

[<img src="images/08-rest.png" width="600" alt="第二小节的正确节奏，第 3 拍是四分休止符">](images/08-rest.png)

如果你的谱子也漏了休止符，发送第 4 条提示词。

```text
请对照「晨光/晨光.pdf」第 2 小节。
第 1 拍是“小、山”两个八分音符，第 2 拍唱“坡”，第 3 拍休止，第 4 拍唱“照”。
保留其余内容，另存为「晨光/晨光-修正.musicxml」。请勿覆盖原文件。
```

用 MuseScore 打开修正版，把第 1 至 3 小节连起来听。确认改对后，保留这个窗口继续保存。

## 6　另存为 MSCZ，再打开一次　02:45

1. 在校对好的乐谱窗口中，点 **文件 → 另存为**。如果软件询问保存位置，选择「保存到电脑」。
2. 位置选 `合唱乐谱/晨光`，文件名填「晨光」，格式选 **MuseScore 压缩乐谱（*.mscz）**。确认文件名为 `晨光.mscz` 后点「保存」。若已有同名工程，另取新名保留旧版。
3. 关闭乐谱，回到文件夹，双击刚保存的 `晨光.mscz`。试着点选一个音符，检查歌词，从头播放一遍。

[<img src="images/09-save.png" width="600" alt="另存为窗口，名称为晨光.mscz，位置是合唱乐谱下的晨光，格式为压缩乐谱">](images/09-save.png)

**完成检查**　能重新打开、选中音符、听到正确的休止，就可以打开 `参考答案/晨光.mscz` 对照。重点看音高、节奏和歌词落点，页面排版可以不同。

## 下一首歌怎么做？　03:26

在「合唱乐谱」下给新曲目建一个子文件夹。例如把 `晚风.pdf` 放进 `晚风` 文件夹，然后在原项目下新建对话。沿用同一份指南，把输入和输出路径分别换成 `晚风/晚风.pdf` 和 `晚风/晚风.musicxml`。用这种方式，AI 可以直接在相应目录读写，不用每次手动上传和下载。

[<img src="images/10-next.png" width="600" alt="在原项目中另开对话，沿用通用转谱指南，改读晚风文件夹中的新谱">](images/10-next.png)

遇到长谱时，用第 5 条提示词先列出每页、每行的小节范围。每次核对一整行，所有声部一起对齐。合并后再检查弱起、跨页延音、歌词和反复记号。
