---
name: pdf-to-mscz
description: >-
  将 PDF、扫描件或照片乐谱转成 MusicXML 4.0 或可编辑的 MuseScore 工程（.mscz），校对总谱和分谱，排查导入错误，按需导出预览。
  Use for local PDF or sheet music transcription, MusicXML validation and MuseScore conversion.
  不用于歌声合成、混音或安装音色。
license: MIT
metadata:
  author: aobohe
  version: "1.2.0"
  repository: "https://github.com/aobohe/pdf-to-mscz"
---

# PDF 转 MSCZ

先核实用户指定的底稿、页码、编制、目标格式与目录。保留原件、手改工程和历次交付。仅在本地处理，不上传，不改音频设置。若只要求读谱、先确认或只检查文件，按该范围停止。用户要求成品时默认连续执行，短谱也一样。

## 整份 PDF 转谱

需要能看图、运行命令和编辑本地文件。Python 3.9+，PDF 渲染需 PyMuPDF、pypdfium2 配 Pillow 或 Poppler。另有 Pillow 和 NumPy 时自动给出符头提示。生成工程需要 MuseScore Studio 4 CLI。用绝对路径替换示例，从技能目录执行。首次选一个新的工作目录。只需 MusicXML 时每次都加 `--xml-only`。

```sh
python3 scripts/workflow.py "/曲目/原谱.pdf" "/曲目/转谱工作"
```

**每次只做返回的 stage，再运行同一条命令，直到 ready。** 中断后沿用原路径和输出模式。按需读[紧凑格式](references/compact.md)。

1. **plan** 逐页看 images 目录里的整页图。在 file 指向的 plan.json 登记编制和每行的全部小节号。下例是一页两行，共四小节。每页一个数组，每行一个数组。无谱页用 `[]`。保留印刷重号、弱起与反复，勿按演奏顺序展开。
   ```json
   {"score":{"title":"曲名","key":0,"time":[4,4],"parts":[{"id":"P1","name":"人声","clef":"G2"}]},"pages":[[[1,2],[3,4]]]}
   ```
2. **transcribe** 打开 full_page，核对第 system 行，优先用 zoom_crops（左右半幅放大）与 crop 逐音核对线间。填完 file 中列好的小节和所有声部。查看 incoming 的有效调拍号、谱号与待续记号，按需读 previous，确认跨行连线和歌词。先读[符头提示](references/heads.md)。**只要谱面整体可读，必须按最佳视觉判断完成本行录入并推进到导出核对，切勿因局部个别音位拿不准而留空骨架提前停止**（局部疑点先按最可能读法录入并记下位置，待 review 借导图复核修正；仅整页严重糊损不可读时才停步）。每行填完立即重跑。不要照抄示例的音符、署名或速度。
3. **fix** 读 error，改对应分段或骨架。不要用休止填补有音符的小节。重复失败先回看原页与[排错说明](references/musescore-and-troubleshooting.md)；若在受限沙箱中因系统服务受阻导致 MuseScore CLI 退出（如 macOS `PasteBoard` / `exit -6`），改追加 `--xml-only` 完成校验与交付，由用户在桌面 MuseScore 打开 `.musicxml` 另存为 `.mscz`。
4. **review** 打开 report 逐条查警告。优先逐张查看 compare_strips（上=原谱，下=成品）并对照 source 与 compare，按小节核对音高、节奏、休止、变音、连线、歌词和反复。仅 XML 时对照文件内容。逐项核实 check_by_eye 提示，检查速度标记和同音延音。发现差异修改分段并重跑。若多轮核对后仍有少量局部音位无法完全确认，保留已生成的草稿工程，逐条列出页、小节、声部与拍位疑点，勿标 ready。**实际看完本页且无未决差异后**，按 next 给原命令追加本页的 `--reviewed` 参数一次。不要批量确认。
5. **ready** 交付 outputs 中用户要求的文件与文件夹链接。用户指定位置时另存到该处，重名递增。列出输入版本、范围、校验结果、对图范围、疑点与未做的试听。CLI 能重新导图不代表已做 GUI 点选或听审。

## 其他入口

- 只转已有 MusicXML 或修复导入报错，先按[排错说明](references/musescore-and-troubleshooting.md)运行 validate_musicxml.py，零错误且逐项核查警告后才运行 to_mscz.py。需要音频时再加导出选项。
- 照片、指定部分页、已有手改工程或紧凑格式表达不了的记谱，按[分步操作](references/manual.md)和[转谱规则](references/transcription-rules.md)处理。勿省略符号来通过编译。
- 只有用户要求教学或逐步确认时，使用[分步提示词](references/prompt-templates.md)。
