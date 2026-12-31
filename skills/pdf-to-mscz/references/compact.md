# 逐行填写 JSON

plan.json 的 score 只写全曲属性和 parts。标题、作曲、作词、编曲分别用 title、composer、lyricist、arranger，原谱没有就省略。key 为调号升记号数，降记号取负。time 为拍号数组。谱号可用 G2、G2-8、F4、C3、C4。钢琴示例为 `{"id":"P2","name":"钢琴","staves":2,"clefs":["G2","F4"]}`。普通声部每个用独立 id，同一谱表分声线用 v1、v2。

每个分段文件只写小节数组。例为人声与钢琴的一个 4/4 小节。

```json
[{"num":1,"parts":{
  "P1":[{"p":"E4","d":"h","lyric":"啊","extend":"start"},{"p":"F4","d":"q","extend":"stop"},"r:q"],
  "P2":{"rh":["C4+E4+G4:h","F4+A4:h"],"lh":["C3:w"]}
}}]
```

- 音高如 C4、F#4、Bb4。调内升降也要写。明确还原写 Fn4 这类音名，勿增加 accidental 字段。男高音 G2-8 记谱第三间 C 写 C4。移调乐器需另处理书写音高和 transpose。和弦简写 `"C4+E4+G4:h"`，字典事件可用 `"p":"C4+E4+G4"` 或 `"p":["C4","E4","G4"]`；和弦全音延音须逐音写 `~`（如 `"Eb2~+Eb3~:w."` 接 `"~Eb2+~Eb3:h."`）或在字典加 `"tie":"start"/"stop"/"both"`。
- 时值 `w.`（附点全音符，6 拍）、`w`、`h.`、`h`、`q.`、`q`、`8.`、`8`、`16.`、`16`、`32.`、`32`。三连音如 `8t`，首尾事件加 `"tuplet":"start"/"stop"`。默认每四分 24 ticks，含附点三十二分用 divisions 48。
- 整小节休止写 `["wr"]`；需挂表情文字或力度时写 `{"p":"wr","words":"Andante"}`。四分休止写 `"r:q"`，隐藏占位用 `"fwd:h"`。弱起或不完整小节加 `"partial":true`，所有声线写实际长度。跨小节延音如 `"G4~:q"` 接 `"~G4:q"`。同音延续且后一音无新歌词时先检查延音，不可直接当圆滑线。圆滑线用 `"slur":"start"/"stop"/"both"`。
- 单谱表两条声线写 `{"v1":["C5:w"],"v2":["G4:h","r:h"]}`，可带 `"clef":"F4"`。钢琴双手均须填写，第二声线用 `rh2`/`lh2`，行首换谱号用 `rh_clef`/`lh_clef`，小节内换谱号直接在对应事件写 `"clef":"F4"`。不要把独立声线当作和弦。
- 每个音写一段 lyric，多段歌词用数组；英文分音节直接写 `"Christ-"` 接 `"mas"`（或 `"-mas"`），自动生成 `begin`/`middle`/`end` 音节。事件支持 `dyn`、`dyn_placement`、`words`、`placement`、`clef`、`wedge`/`post_wedge`（`cresc`/`dim`/`stop`）、`octave_shift`/`post_octave_shift`（`8va`/`8vb`/`stop`）、`arpeggiate`、`stem`（`up`/`down`）、`staccato`/`accent`/`tenuto`/`fermata`/`breath`/`caesura`/`grace`。
- 小节可写 `key`、`time`、`tempo`、`rehearsal`、`repeat_left`（`forward`）、`repeat_right`（`backward`）。终止线用 `"barline_right":"light-heavy"`。附点四分每分钟 60 写 `"tempo":{"unit":"quarter","dot":true,"bpm":60}`；只有文字无 BPM 时用事件 `words`（勿编造数字）。
- 按照文件顺序接续前一行最后有效的拍号、调号、谱号、延音、圆滑线和歌词。切图和骨架都须回看整页，程序无法发现骨架本身漏记的谱行。
- [完整四小节示例](../assets/score-spec-example.json)用于独立编译。使用 workflow 时只将 measures 内对应的小节数组写进分段文件。若音符含当前语法不能表达的记谱，转用[分步操作](manual.md)。
