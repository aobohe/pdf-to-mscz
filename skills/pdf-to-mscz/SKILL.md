---
name: pdf-to-mscz
description: >-
  把 PDF、扫描件或照片乐谱（含合唱、钢琴、独奏及混合编制）转写为经校验的 MusicXML 4.0 和可编辑的 MuseScore 工程（.mscz）。
  适用于新曲录入、旧谱校订、分谱与总谱核对、修复 MuseScore 导入报错及导出预览音频。
  Use when transcribing PDF/scanned/photo sheet music to MusicXML or MuseScore .mscz,
  validating MusicXML rhythms/measures, converting .musicxml to .mscz, exporting preview audio, or fixing MuseScore MusicXML import errors.
  不用于人声合成、音频混音或自动下载音色库（Not for vocal synthesis, audio mixing, or soundfont installation）。
license: MIT
compatibility: >-
  Python 3.9+ (stdlib for MusicXML building and validation). Optional pymupdf, pypdfium2, Pillow or pdftoppm for PDF rendering and system splitting.
  Optional MuseScore Studio 4 CLI (mscore) for .mscz, PNG, and audio export (GUI fallback supported).
metadata:
  author: aobohe
  version: "1.1.0"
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

### 第 2 步　建立全曲骨架（低分辨率速览）

先用低/中分辨率（约 `150 dpi`）渲染全曲整页，快速登记每个谱表系统，避免在建档阶段为整页付高像素开销。

```text
python3 scripts/render_pdf_pages.py <input.pdf> --out-dir <dir> --dpi 150 [--pages 1-14] [--trim-margins]
```

每页按完整谱行登记（一行同时演奏的所有谱表为一个谱表系统）。先对齐各声部小节线，再辨认单音。

| 页与系统 | 印刷小节号与文件顺序 | 编制、谱表与声线 | 谱号、调号、拍号 | 速度与拍单位 | 隐藏谱表、反复与跳转 |
| --- | --- | --- | --- | --- | --- |
| 第几页第几行 | 起止、弱起或尾小节 | 乐器与各声部归属 | 初始值与变更点 | 标记与生效拍位 | 休止长度与返回位置 |

- 依原谱确定编制。钢琴上下谱表属于同一乐器，合唱按实际分声部方式录入。
- 对照前后系统识别暂时隐藏的谱表，记录休止区间和重新进入的拍位。
- 标出平行乐段（如前奏/间奏/尾声、第一与第二段副歌）供后续交叉核对和声。
- 另列演奏顺序，标明反复次数、不同结尾、D.C.、D.S. 和尾声。默认保留反复结构。

### 第 3 步　按系统切图与读谱确认

精读音符阶段，按系统切图并以 `250–300 dpi` 输出（减少白边与整页视觉 token 消耗）：

```text
python3 scripts/render_pdf_pages.py <input.pdf> --out-dir <dir> --dpi 250 [--pages 3-13] --split-systems [--json]
```

- 切图须保留整行所有声部、左端谱号与调号、上下文字及连线端点；若扫描页距极紧未能自动切开，再按页手动裁切。
- 仅提取到文字时明确说明，改看渲染图或请用户提供清晰整行图。禁止根据歌词猜谱。
- 按曲目规模选择确认方式：
  - **短谱（≤ 12 小节或单声部）**：逐拍列出音高与八度、时值、休止、歌词及疑点，**先让用户确认读谱结果，再写乐谱文件**。
  - **长谱或多声部总谱（> 12 小节）**：无需在对话中展开上千行逐拍纯文本表。先核对第 2 步骨架与疑点（或先试跑 4–8 小节样段），随后按完整谱表系统分段写入紧凑结构化数据，并依靠第 6 步「MuseScore 渲染图 vs 原谱系统图」做逐小节视觉审计。

例如《晨光》第 2 小节可这样核对。

| 拍位 | 音高或休止 | 时值 | 歌词 |
| --- | --- | --- | --- |
| 1 | A4、G4 | 各八分音符 | 小、山 |
| 2 | E4 | 四分音符 | 坡 |
| 3 | 休止 | 四分休止符 | — |
| 4 | G4 | 四分音符 | 照 |

### 第 4 步　生成 MusicXML 4.0（推荐紧凑 JSON 编译）

写入前复查底稿是否变化。若有新编辑，先重读并保留改动，核对受影响的小节。

- **多声部或长谱优先使用紧凑 JSON 编译器**（比手写裸 XML 省 4–5 倍输出 token，且自动处理调号临时记号、`divisions`、`<chord/>`、`<backup>`、`tie`/`tied` 配对与每小节总时值检查）：

```text
python3 scripts/build_musicxml.py <score-spec.json> <曲目目录>/<曲名>.musicxml [--json]
```

- 写法示例见 [紧凑 JSON 示例](./assets/score-spec-example.json)。所有音高一律写**实际发音音高**（如两降号调里的降 B 写 `Bb4`，男高音 `G2-8` 记谱第三间 C 写 `C4`）。
- 仅单声部短谱或手工微调现有 XML 时，也可基于 [MusicXML 4.0 模板](./assets/musicxml-template.musicxml) 直接编辑 UTF-8 `<score-partwise version="4.0">`。
- **长谱分段并行策略**：按完整系统边界切分（如每段 15–25 小节），显式交接跨段状态（调号、拍号、钢琴谱号、跨小节延音/连线），合谱后检查交界小节并交叉比对平行乐段和声。
- 首页标题优先写 `<work><work-title>` 与 `<identification><creator>`，避免无坐标 `<credit>` 或混用 `<movement-title>` 导致 MuseScore 4 标题错位或溢出尾页。

新谱保存到 `<曲目目录>/<曲名>.musicxml`。修正版用 `<曲名>-fixed.musicxml`。
同名文件已存在时递增后缀，如 `-fixed-2`。中间文件放入临时目录，不修改技能模板。

### 第 5 步　自动化结构、时值与静态校验

每次写入或修订后，从磁盘重读实际保存的文件，必须运行以下命令。

```text
python3 scripts/validate_musicxml.py <score.musicxml> [--json]
```

- 校验器覆盖 XML 安全与结构、`part-list` 对应、`divisions`、每声线小节时值与重叠、`tie`/`tied` 配对，以及未闭合连线（`slur`）、渐强弱（`wedge`）、八度线（`octave-shift`）、歌词延长线（`extend`）、谱号音域异常（`clef_range`）和跨声部小节/拍号/调号对齐。
- 对照原谱检查缺拍或超拍的位置，先排除弱起、非完整尾小节及多声线错位；逐项核查全部警告。
- 有错误时返回第 4 步另存修正版，复查相邻小节与相关声部，再跑全文件校验。
- **校验成功且错误数为 0，才可进入第 6 步。** 脚本未运行或异常退出时如实报告。

### 第 6 步　转换、视觉审计与可选音频导出

需要可编辑工程时，选择尚不存在的输出路径。

**命令行转换**　已安装 MuseScore Studio 4 CLI 时运行以下命令：

```text
python3 scripts/to_mscz.py <input.musicxml> <output.mscz> [--export-png <dir> --png-dpi 200] [--export-audio <out.mp3>] [--json]
```

- `--export-png` 默认以 `200 dpi` 并自动铺白底导出（避免 MuseScore 默认 1200 DPI 透明巨图超出视觉模型像素上限）。
- 需要试听预览时可附带 `--export-audio <曲目目录>/<曲名>.mp3`（支持 `.mp3`/`.wav`/`.ogg`/`.flac`），脚本在本地校验非空并尽可能回读时长与电平，不改变 MuseScore 音频设置。

**独立视觉审计（长谱必备）**　将导出的渲染 PNG 与原谱系统切图逐小节对照，重点查稠密和弦、加线音、临时记号、钢琴左手谱号切换、`8va`、倚音、中文歌词及平行乐段一致性。检出差异后回到第 4 步修正、重跑第 5、6 步并复看对应页面。

**手动转换**　缺少 CLI 或用户偏好手动复核时，在 MuseScore Studio 选「文件 → 打开」导入已校验的 MusicXML，试听后用「文件 → 另存为」保存为 `.mscz`。

未安装 MuseScore 时先交付已验证的 MusicXML 和手动转换步骤，说明工程尚未生成。没有实际人工试听时列出待听小节。

## 按需加载参考资料

| 当前需要 | 打开 |
| --- | --- |
| 来源选择、记谱、多声线、异拍号与验收 | [转谱规则](./references/transcription-rules.md) |
| 查找 CLI、MuseScore 4 常见导入坑与排错 | [MuseScore 与排错](./references/musescore-and-troubleshooting.md) |
| 逐步指导用户核对或描述修正 | [六条提示词](./references/prompt-templates.md) |
| 紧凑 JSON 乐谱写法示例 | [紧凑 JSON 示例](./assets/score-spec-example.json) |
| 从单声部一小节手写 XML 起稿 | [MusicXML 4.0 模板](./assets/musicxml-template.musicxml) |
| PDF 渲染与按系统切图 | [render_pdf_pages.py](./scripts/render_pdf_pages.py) |
| 紧凑 JSON 编译为 MusicXML 4.0 | [build_musicxml.py](./scripts/build_musicxml.py) |
| 结构、时值与静态异常校验 | [validate_musicxml.py](./scripts/validate_musicxml.py) |
| 转换 MSCZ、白底导图与音频导出 | [to_mscz.py](./scripts/to_mscz.py) |

## 交付清单

- [ ] 列出采用的底稿、实际完成的范围、另存版本和改动位置。
- [ ] 提供已保存文件的可打开链接与实际路径（及所在文件夹链接），区分 MusicXML、MSCZ、分谱与可选音频。
- [ ] 说明结构和静态校验结果、对图审计范围与修复项，以及是否完成工程重开或人工试听。
- [ ] 列出仍待人工核对或听审的页码、小节、声部、拍位和原因。没有疑点时说明已查范围。
