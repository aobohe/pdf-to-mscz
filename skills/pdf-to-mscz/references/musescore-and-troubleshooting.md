# MuseScore Studio 4 转换与排错

## 选择转换方式

先保留底稿和报错原文。以下命令从技能目录运行，把示例中的 `曲目目录` 和 `曲名` 替换为实际路径和名称。
先用 Python 3.9 或更高版本校验磁盘上的 UTF-8 MusicXML。Windows 也可用 `py -3` 调用相应解释器。

```sh
python3 scripts/validate_musicxml.py "曲目目录/曲名.musicxml" --json
```

确认进程成功、`ok` 为真且 `summary.errors` 为 0，再转换。逐项查看 `warnings`。
记录错误中的 `part`、`measure`、`voice` 和 `code`，用印刷小节号和文件顺序交叉定位。
校验器读取 `score-partwise` 文本。压缩的 MXL 或 MSCZ 需先从副本取得未压缩的 MusicXML。
脚本只查部分结构和音乐事件。需要完整格式校验时另用对应版本的本地 XSD。

## 找到本机 CLI

| 平台 | 常见位置或可执行文件名 | 定位方法 |
| --- | --- | --- |
| macOS | `/Applications/MuseScore 4.app/Contents/MacOS/mscore` | 查看应用包内的可执行文件，路径含空格时加引号 |
| Linux | `mscore`、`mscore4`、`mscore4portable` | 用 `command -v` 逐个检查，确认实际指向 Studio 4 |
| Windows | `C:\Program Files\MuseScore 4\bin\MuseScore4.exe` | 在安装目录的 `bin` 下核对，也可在 PowerShell 用 `Get-Command MuseScore4.exe` 查找 |

脚本可自动查找。安装在其他位置或有多个版本时，用 `--mscore "实际可执行文件路径"` 指定，或为当前进程设置 `MSCORE_BIN`。
Linux 无显示器时可在本次命令前加 `QT_QPA_PLATFORM=offscreen`。若缺少相应 Qt 平台插件，改在可用的桌面环境操作。

### 命令行转换

选择尚不存在的工程名和新的图片目录。只需工程时省略 `--export-png` 和 `--export-audio`。

```sh
python3 scripts/to_mscz.py "曲目目录/曲名.musicxml" "曲目目录/曲名.mscz" \
  --export-png "曲目目录/核对图" --png-dpi 200 \
  --export-audio "曲目目录/曲名.mp3" --json
```

- `--png-dpi` 默认 `200`（传给 `mscore -r`），有 Pillow 时自动铺白底，避免 MuseScore 4 默认 1200 DPI 透明 PNG 体积过大或超出视觉模型像素上限。需要透明背景时加 `--transparent-png`。
- `--export-audio` 支持 `.mp3`、`.wav`、`.ogg`、`.flac`，使用本机 MuseScore 当前默认音色导出预览回放，并在本机有 `ffmpeg` 或 `afinfo` 时回读时长与电平。
- 记录命令结果。检查生成的 MSCZ 非空、压缩包可读且包含主谱，再将导出页图与原谱逐系统核对。
- 比较原谱与导出图的首尾、换行、休止、密集段、中文歌词和符号遮挡。允许重新分页，用小节定位。
- 如果提示目标已存在，给工程和核对图目录另取新名。不要强制替换用户文件。
- 转换失败时保留错误文本。先区分路径、权限、Qt 环境和谱面错误，再决定是否修谱。
- 在受限沙箱（如 macOS Seatbelt / Codex `workspace-write`）中，MuseScore 4 CLI 启动时可能因系统剪贴板服务受阻报 `PasteBoard [-4960]` / `exit -6`。此时结构校验已通过的 `.musicxml` 仍可用：对 `workflow.py` 追加 `--xml-only` 完成校验与交付，再在桌面 MuseScore Studio 中按下方「手动打开和另存」生成 `.mscz`（或在非受限环境重跑）。

### 手动打开和另存

无 CLI 或需要手动复核时，在装有 MuseScore Studio 4 的电脑上操作。

1. 选「文件 → 打开」，选择已校验的 `.musicxml`。Windows 可按 `Ctrl+O`，macOS 可按 `⌘O`。
2. 若有导入错误，复制完整信息，记录行列号、小节和声部。回到源稿副本排查，避免保存缺失内容的工程。
3. 对照原谱看首尾，选第一个音符播放。重点听休止、弱起、跨小节延音、反复返回点和各声部重新进入处。
4. 选「文件 → 另存为」。若询问位置，选「保存到电脑」，格式选「MuseScore 压缩乐谱（*.mscz）」。
5. 保存到曲目目录，检查扩展名。重名时改用新文件名。直接改扩展名不能转换格式。

### 复核两种方式生成的工程

关闭已保存的乐谱，从磁盘重新打开刚生成的 `.mscz`。确认可点选单个音符，歌词与起音对齐，播放时停顿和反复正确。
核对总谱与分谱的起止及长休止。无法操作窗口或用户取消时，仅报告实际完成的后台检查，把尚未试听的位置列入交付说明。

## 导入和回放排错表

从第一条错误开始定位。后续的小节越界有时源于更早的单位或声线偏移。
表中代码来自配套校验器，MuseScore 窗口的措辞可能不同。

| 现象或代码 | 如何定位 | 修正后复查 |
| --- | --- | --- |
| XML 声明、编码错误，`invalid_xml`、`encoding` | 检查是否带有 Markdown 围栏、解释文字、多余的 `.txt` 后缀、未转义的 `&` 或残缺标签 | 用 UTF-8 纯文本保存，若写 XML 声明则放在开头，字符编码与声明一致。检查唯一根元素与结束标签 |
| 声部缺失或多出，`missing_part`、`extra_part` | 比对 `part-list/score-part` 和实际 `part` 的 `id` | 一一对应，检查是否误把钢琴下谱表拆成另一件乐器 |
| 缺失 `divisions`，`missing_divisions` | 查本声部第一个计时事件之前的 `attributes`，确认每四分音符的单位数 | 根据分母选可精确表示的正整数，同步检查所有 `duration`、回退和前移 |
| 小节缺拍或超拍，`underfilled`、`overfilled` | 逐声线换算 `duration / divisions`，核对当时拍号、漏休止、附点和连音组 | 先核实弱起、尾小节与异拍号。补回原谱遗漏的事件，消除重复缩放，不能凭空凑拍 |
| 多声线错位，`negative_cursor`、`overlap` | 逐个事件记下当前位置。查看 `backup` 是否多退，`forward` 是否漏写，独立声线是否误用同一编号 | 从当前位置退回目标起点，用正数位移，复查 `voice`、`staff` 及下一小节首拍 |
| 和弦被拆开或旋律挤在同一拍，`orphan_chord` | 查看 `<chord/>` 前是否有同声线的基准音。核对原谱是和弦还是先后发音 | 首音正常推进，附加音才写 `<chord/>`。独立节奏另分声线，重新计算结束位置 |
| 中文歌词出现方块、乱码或挤压 | 先看源文件 `lyric/text` 是否正确。原文正确时检查歌词样式的字体覆盖范围 | 在工程副本中选本机已有的中文字体，如苹方、微软雅黑或 Noto Sans CJK SC。重开并看导出图，保留原文字形 |
| 跨小节延音未闭合或重复起音，`unclosed_tie`、`unmatched_tie`、`tie_notation` | 逐音核对起止处的音名、八度、变音、声线和谱表，特别检查跨页、跨谱表和不同结尾 | 同音延续配齐 `tie` 与 `notations/tied` 的起止。中间音先停再接，乐句连线用 `slur`。连听前后小节 |
| 尾页多出重叠标题文字，或副标题盖住了主标题 | 检查是否写了无坐标的 `<credit>`，或同时写了 `<work-title>` 与 `<movement-title>` | 删除无 `default-x`/`default-y` 的 `<credit>`；只保留 `<work><work-title>` 与 `<identification><creator>`，MuseScore 4 会自动在首页居中排版标题与词曲署名 |
| 歌词延长线一直拖到后面小节，`unclosed_lyric_extend` | 检查 `<lyric>` 中 `<extend type="start"/>` 是否缺少对应的 `<extend type="stop"/>`，或多行歌词（中文+拼音）只关闭了第 1 行 | 逐行配齐 `extend` 起止；单音短延音可直接省略 `extend="start"` |
| 男高音或低音声部整体高/低八度，`clef_range` | 检查 `G2-8`（男高音低八度高音谱号）是否误按高音谱号记谱音高录入 | MusicXML 的 `<pitch>` 一律存**实际发音音高**：`G2-8` 记谱第三间 C 写 `C4`，下加一线写 `C3` |
| 连线、渐强弱或八度线未闭合，`unclosed_slur`、`unclosed_wedge`、`unclosed_octave_shift` | 按校验器给出的 `part`、`measure`、`staff` 检查起止配对与编号 | 补齐对应 `stop` 标记，重跑 `validate_musicxml.py` 并复查渲染图 |
| 各声部小节数或拍号不一致，`measure_count_mismatch`、`meter_mismatch` | 对照全曲骨架检查是否漏小节、多写小节或遗漏换拍 | 同步各声部小节数；合法的局部同时异拍号（如 4/4 配 12/8）核实共同落点后记录说明 |

## 修正循环

1. 把改动限在有证据的事件。另存 `曲名-fixed.musicxml`，如已存在就用 `曲名-fixed-2.musicxml`。
2. 复查受影响声部与相邻小节，重新校验完整文件。若复杂记谱超出校验器能力，记录位置和原因，保留准确源稿。
3. 错误清零后再生成同版本的新工程，重新打开并核对。分别报告源稿验证、工程转换、版面和实际试听结果。
