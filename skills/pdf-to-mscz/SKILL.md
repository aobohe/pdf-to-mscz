---
name: pdf-to-mscz
description: >-
  把 PDF、扫描件或照片乐谱（含合唱、钢琴、独奏及混合编制）转写为经校验的 MusicXML 4.0 和可编辑的 MuseScore 工程（.mscz）。
  适用于新曲录入、旧谱校订、分谱与总谱核对及修复 MuseScore 导入报错。
  Use when transcribing PDF/scanned/photo sheet music to MusicXML or MuseScore .mscz,
  validating MusicXML rhythms/measures, converting .musicxml to .mscz, or fixing MuseScore MusicXML import errors.
  不用于人声合成、音频混音或自动下载音色库（Not for vocal synthesis, audio mixing, or soundfont installation）。
license: MIT
compatibility: >-
  Python 3.9+ (stdlib for MusicXML validation). Optional pymupdf, pypdfium2 or pdftoppm for PDF rendering.
  Optional MuseScore Studio 4 CLI (mscore) for .mscz conversion (GUI fallback supported).
metadata:
  author: aobohe
  version: "1.0.0"
  repository: "https://github.com/aobohe/pdf-to-mscz"
  media-license: "CC-BY-4.0 (repo tutorial media only)"
---

# 从谱面到可编辑的 MuseScore 乐谱

## 适用边界与安全原则

- 只处理用户指定的曲目和范围。原件、手改工程及每一版交付物都保留，绝不覆盖。
- 优先在本地处理。先确认工具的数据去向，未经授权不得把谱面、录音或工程上传到第三方。
- 默认不下载或导入音色库，不改动 MuseScore 音频设置。照录歌词无需合成歌声。
- 只要求读谱时在对话里核对。只要求 MusicXML 时在后台完成第 5 步后交付。
- 已有正确的 MusicXML 且只需转换时，确认来源后直接做第 5、6 步。
- 修复导入错误时先保留报错原文，定位到小节和声线，只修有依据的差异。

## 标准执行流程（6 步）

以下命令从本技能目录执行。先把曲目路径解析为实际路径，避免切换目录后写错位置。
`<…>` 代表要替换的参数，方括号内为可选项。执行时去掉这些符号，含空格的路径加引号。

### 第 1 步　盘点底稿与确认版本

1. 只读列出曲目目录的 PDF、扫描图、照片、MusicXML、MXL 和 MSCZ。
2. 对照标题、编曲、编制、开头几小节、页数与修改时间。优先采用用户指定的版本。
3. 忠实转写以原谱为据。增补或修订从用户最后保存的工程副本开始，保留其余手改。
4. 记录输入版本、页码或小节范围、目标格式、交付目录及验收方式。

多份底稿有冲突时，列出差异和对应位置。仅在影响结果且无法判定时请用户选择。
用户刚保存过工程时从磁盘重读。不要凭文件名顺序判断新旧。

### 第 2 步　建立全曲骨架

每页按完整谱行登记。一行包括同时演奏的所有谱表，称为一个谱表系统。
先对齐各声部的小节线，再辨认单音。可按下表记录。

| 页与系统 | 印刷小节号与文件顺序 | 编制、谱表与声线 | 谱号、调号、拍号 | 速度与拍单位 | 隐藏谱表、反复与跳转 |
| --- | --- | --- | --- | --- | --- |
| 第几页第几行 | 起止、弱起或尾小节 | 乐器与各声部归属 | 初始值与变更点 | 标记与生效拍位 | 休止长度与返回位置 |

- 依原谱确定编制。钢琴上下谱表属于同一乐器，合唱按实际分声部方式录入。
- 对照前后系统识别暂时隐藏的谱表，记录休止区间和重新进入的拍位。
- 另列演奏顺序，标明反复次数、不同结尾、D.C.、D.S. 和尾声。默认保留反复结构。

### 第 3 步　切图并先读谱后写文件

能直接看清谱面就读原图。PDF 无法直接视觉读取时，用本地渲染器生成临时页图。

```text
python3 scripts/render_pdf_pages.py <input.pdf> --out-dir <dir> [--dpi 250] [--pages 1-4]
```

- 先试一页，检查附点、加线、临时记号与歌词能否分辨。长谱按页选取范围。
- 切图时保留整行所有声部、左端谱号与调号、上下文字及连线端点。
- 仅提取到文字时明确说明，改看渲染图或请用户提供清晰整行图。禁止根据歌词猜谱。
- 用户明确禁止写入任何文件时，仅读取现有可见材料，缺图就说明缺少的页与行。

逐拍列出音高和八度、时值、休止、歌词及疑点。休止单独占位，和弦列全音高。
例如《晨光》第 2 小节可这样核对。

| 拍位 | 音高或休止 | 时值 | 歌词 |
| --- | --- | --- | --- |
| 1 | A4、G4 | 各八分音符 | 小、山 |
| 2 | E4 | 四分音符 | 坡 |
| 3 | 休止 | 四分休止符 | — |
| 4 | G4 | 四分音符 | 照 |

长谱每次核对一个完整系统，保留上行末尾的延音、歌词和变更记号供下一行衔接。
看不清的地方写明页、系统、小节、声部、拍位及候选读法。

**先让用户确认读谱结果，再写乐谱文件。** 只写已确认的范围，按用户的纠正更新记录。
用户已经确认过的内容直接沿用。仅校验或转换已有文件无需重新读图。

### 第 4 步　生成 MusicXML 4.0

写入前复查底稿是否变化。若有新编辑，先重读并保留改动，核对受影响的小节。
使用 UTF-8 纯文本和 `<score-partwise version="4.0">`，检查 `part-list` 与各 `part` 的编号对应。

1. 先试写含典型节奏与歌词的片段，按第 5 步验证，再写其余已确认的谱行。
2. 用分数算出实际时值，按分母选 `<divisions>`。已有 `duration` 时避免重复换算。
3. 同时起音的和弦只有首音推进时间，其余音加 `<chord/>`。
4. 分清 `voice` 与 `staff`。用 `<backup>` 回到另一声线的起点，用 `<forward>` 前移。
5. 同音延音同时写播放用 `tie` 和谱面用 `tied`，乐句连线用 `slur`。
6. 保留歌词字形、段号、标点、延长关系与起音对位。照录速度单位、反复和跳转。
7. 合并各段后检查交界处的谱号、拍号、跨行连线、歌词和小节顺序。

新谱保存到 `<曲目目录>/<曲名>.musicxml`。修正版用 `<曲名>-fixed.musicxml`。
同名文件已存在时递增后缀，如 `-fixed-2`。中间文件单独存放，不修改技能模板。

### 第 5 步　自动化结构与时值校验

每次写入或修订后，从磁盘重读实际保存的文件，必须运行以下命令。

```text
python3 scripts/validate_musicxml.py <score.musicxml> [--json]
```

- 需要程序读取结果时加 `--json`。记录检查对象、错误数与警告，逐项解释未解决的警告。
- 对照原谱检查缺拍或超拍的位置，先排除弱起、非完整尾小节及多声线错位。
- 有错误时返回第 4 步另存修正版，复查相邻小节与相关声部，再跑全文件校验。
- **校验成功且错误数为 0，才可进入第 6 步。** 脚本未运行或异常退出时如实报告。
- 有对应版本的本地 XSD 时补做模式校验。分别记录脚本、模式、对图和试听结果。

逐小节核对音高、休止位置和歌词。把上一拍唱长也能凑满整小节，时值总和无法排除这类错误。

### 第 6 步　转换与复核 .mscz

需要可编辑工程时，选择尚不存在的输出路径。按可用工具与用户偏好选择一种转换方式。

**命令行转换**　已安装 MuseScore Studio 4 CLI 时运行以下命令。

```text
python3 scripts/to_mscz.py <input.musicxml> <output.mscz> [--export-png <dir>]
```

需要对照版面时加 `--export-png` 并指定新的图片目录。检查输出非空并核对页数。

**手动转换**　缺少 CLI 或用户偏好手动复核时，在 MuseScore Studio 选「文件 → 打开」导入已校验的 MusicXML。
对照原谱试听后用「文件 → 另存为」保存到本机，格式选 MuseScore 压缩乐谱（`.mscz`）。

**复核**　两种方式都要复查保存的工程。获准操作界面时关闭并重开，点选音符，检查歌词和回放。
若有差异，定位到原谱，另存 `-fixed` 新版并重复第 5、6 步，保留前稿。

未安装 MuseScore 时先交付已验证的 MusicXML 和手动转换步骤，说明工程尚未生成。
用户取消窗口操作时停止桌面操作，继续可做的后台检查。没有实际试听时列出待听小节。

## 按需加载参考资料

| 当前需要 | 打开 |
| --- | --- |
| 来源选择、记谱、多声线、异拍号与验收 | [转谱规则](./references/transcription-rules.md) |
| 查找 CLI、手动另存、处理导入错误 | [MuseScore 与排错](./references/musescore-and-troubleshooting.md) |
| 逐步指导用户核对或描述修正 | [六条提示词](./references/prompt-templates.md) |
| 从单声部一小节起稿 | [MusicXML 4.0 模板](./assets/musicxml-template.musicxml) |
| PDF 转页图 | [render_pdf_pages.py](./scripts/render_pdf_pages.py) |
| 结构与时值校验 | [validate_musicxml.py](./scripts/validate_musicxml.py) |
| 转换工程及可选导图 | [to_mscz.py](./scripts/to_mscz.py) |

## 交付清单

- [ ] 列出采用的底稿、实际完成的范围、另存版本和改动位置。
- [ ] 提供已保存文件的可打开链接与实际路径，区分 MusicXML、MSCZ 及分谱。
- [ ] 说明结构和时值校验结果、对图范围及是否完成工程重开、点选和试听。
- [ ] 列出仍待人工核对或听审的页码、小节、声部、拍位和原因。没有疑点时说明已查范围。
