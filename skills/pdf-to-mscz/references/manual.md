# 分步处理

从技能目录运行。替换实际路径，每次导出选择新文件和新目录。用户手改过的工程以最后保存的副本为底稿，保留手改、版式和分谱，不要从 PDF 整体重建。只要求读谱时不写谱。

1. 照片或扫描图直接看整页并按需放大。仅选 PDF 的部分页时，两次使用相同页码范围，整页与精读分目录。没有 Pillow 时去掉最后一条的 --split-systems。
   ```sh
   python3 scripts/render_pdf_pages.py "原谱.pdf" --out-dir "overview" --pages 2-3 --dpi 150 --json
   python3 scripts/render_pdf_pages.py "原谱.pdf" --out-dir "detail" --pages 2-3 --dpi 250 --split-systems --json
   ```
2. 按[转谱规则](transcription-rules.md)逐行登记范围、谱表和变化。回看整页，核实首尾、隐藏声部及跨段连线。不能只按文字猜谱。
3. 使用[完整示例](../assets/score-spec-example.json)的结构另建 score.json。用下列命令编译。需要移调、独立拍号、复杂跳转、踏板等未支持的记谱时，使用[XML 模板](../assets/musicxml-template.musicxml)或在编译稿副本补写标准 MusicXML。不可为过校验丢掉原谱内容。
   ```sh
   python3 scripts/build_musicxml.py "score.json" "曲名.musicxml" --json
   ```
4. 对照原谱核实小节覆盖，按[校验、导出与排错](musescore-and-troubleshooting.md)重读实际文件。只要 MusicXML 时在校验和对谱后交付。需要工程时另存 MSCZ 并导出 PNG，逐小节核对。修正后重跑校验和导出，报告实际结果。
