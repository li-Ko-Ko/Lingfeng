# 伶风 Lingfeng

**把写歌的 MIDI 工程变成可以排练的简谱。** 在 Windows 上写人声与乐器旋律，为每段和声配低音、和弦和鼓，再给两条旋律分别填词。用同一份工程导出简谱 PDF 给演唱者，把分轨 MIDI 交给编曲者继续制作。

**Turn a MIDI song into a numbered score for rehearsal.** Write a vocal line and an instrumental part, arrange bass, chords and drums, and fit lyrics to either melody. From the same Windows project, give the singer a jianpu PDF and the producer a set of MIDI tracks.

[**下载伶风 0.72.2 · Windows x64 ZIP / Download portable ZIP**](https://github.com/li-Ko-Ko/Lingfeng/releases/download/v0.72.2/Lingfeng-0.72.2-Windows-x64.zip) · [SHA-256](https://github.com/li-Ko-Ko/Lingfeng/releases/download/v0.72.2/Lingfeng-0.72.2-Windows-x64.zip.sha256) · [发行说明 / Release notes](https://github.com/li-Ko-Ko/Lingfeng/releases/tag/v0.72.2)

完整解压 ZIP，打开 `Lingfeng` 文件夹并双击 `Lingfeng.exe`。免安装版自带六组音源，可直接打开空白工程。「帮助 → 载入演示练习」会打开《山色与回声》。

Extract the whole ZIP, open the `Lingfeng` folder and run `Lingfeng.exe`. The portable app includes six sound packs and opens a blank song. Choose **Help → Load demo** to explore the built-in arrangement shown below.

[创作 / Compose](#compose) · [制谱 / Score](#score) · [导出 / Export](#export) · [源码 / Source](#source) · [操作手册 / User guide](docs/HELP.md)

<a id="compose"></a>

## 从旋律写到伴奏 / From melody to arrangement

![0.72.2 编曲界面，旋律卷帘与下方和弦、节奏轨 / Melody roll with chord and rhythm lanes in Lingfeng 0.72.2](docs/screenshots/arrangement-0.72.2.png)

**从 MIDI 开始。** 将一个 MIDI 文件拖到窗口，把所需轨道映射到人声、乐器与和弦，选择插入小节，并决定保留原始时点还是量化到普通或三连音网格。也可以用鼠标或 MIDI 键盘直接写音符。上图的旋律、和弦与鼓点共用一条小节时间轴，两个旋律卷帘可以并排或悬浮编辑。

**Start with MIDI.** Drop a MIDI file onto the window, map its parts to the vocal, instrumental and chord rolls, and choose the insertion bar. Keep the original timing or quantize to a straight or triplet grid. You can also enter notes with the mouse or a MIDI keyboard. The melody, chord changes and drum hits share bar positions, and each melody roll can open in its own window. [MIDI 导入 / Import MIDI](docs/HELP.md#topic-8-1) · [输入示例 / Note-entry project](examples/lingfeng-input.lfs)

**熟悉其他音序器？** Ableton Live 以 clip 组织素材，可在 Session 中触发组合，再在 Arrangement 时间轴编排。Cubase 可用 Chord Pads 尝试和声、用 Chord Track 安排进行，并在 Score Editor 中制谱。伶风从一首歌的小节、调性和两条旋律出发。每个和弦区间既能在谱上写成级数与名称，又能在卷帘中展开成可逐音编辑的伴奏。对需要同时准备排练谱和制作素材的作者，这样可以在同一处核对唱词、和声变化与实际发音。

**Coming from another sequencer?** In Ableton Live you can launch clips in Session and lay them out on the Arrangement timeline. Cubase offers Chord Pads for trying harmonies, a Chord Track for progressions and a Score Editor for notation. Lingfeng starts from a song’s bars, key and two melody parts. A chord region can carry a Roman numeral and a chord symbol on the page as well as editable accompaniment notes in the roll. You can check where a lyric lands, where the harmony changes and what the accompanist actually plays in one project. [Ableton Live Concepts](https://www.ableton.com/en/manual/live-concepts/#arrangement-and-session) · [Cubase 功能对照 / Cubase feature comparison](https://www.steinberg.net/cubase/compare-editions/) · [伶风的和弦区间 / Lingfeng chord regions](docs/HELP.md#topic-4-1)

### 低音与和弦分开写 / Give the bass and chords different rhythms

![编辑 F 大和弦，强拍低音与反拍和弦 / Editing F major with strong-beat bass and offbeat chords](docs/screenshots/accompaniment-0.72.2.png)

在这个 F 大和弦上，低音落在强拍，上方和弦在反拍应答。在「编辑和弦」中分别选择两组声部的节奏与起始音，生成后即可在卷帘中逐音修改。每个预设写入实际 MIDI。随后移动、裁剪或移调和弦块时，程序保留这些演奏细节，不再追踪节奏型。

Here the bass plays on the strong beats and the F major chord answers on the offbeats. Choose a rhythm and starting register for each part in **Edit chord**, then edit individual MIDI notes. After applying a preset, moving a region moves its notes and trimming it crops them to the new boundary.

**哪些和弦可以局部替换？ / Which chord edits are available?**

| 实际演奏 / Played notes | 可以怎样改 / Available edits |
| --- | --- |
| 低音 F，上方 D–F–A。两个声部都出现了 F，识别为 Dm/F。 / F bass with D–F–A above. The bass pitch class also occurs in the upper voices. | 可改根音、性质、低音或转位。 / Change the root, quality, bass or inversion. |
| 只有上方 C–E–G，显示 C/?。或低音 D、上方 F–A，两区合并可得到 Dm 候选，但上方没有 D。 / C–E–G without a bass gives C/?. A D bass under F–A can yield a Dm candidate from the combined notes. | 仅可替换性质。按当前识别名称的根音重建完整原位和弦，替换块内 MIDI。例如选定 Dm 候选再改为属七，生成带 D 低音的 D7。 / Change the quality to replace the region’s MIDI with a standard root-position chord. With Dm selected, choosing a dominant seventh generates D7 with a D bass. |
| 没有可识别的和弦名。 / No chord name can be recognized. | 可手动编辑 MIDI 或重新生成整块。四项局部替换均禁用。 / Edit individual notes or regenerate the whole region. All four local replacements are disabled. |

![C/? 的快捷编辑，只有和弦性质可作局部替换 / Only the quality can be replaced locally on C/?](docs/screenshots/quality-only-0.72.2.png)

[快捷编辑 / Quick editing](docs/HELP.md#topic-4-2) · [和弦示例 / Chord-editing project](examples/lingfeng-chord-editing.lfs)

### 为段落选择和声与鼓型 / Choose a progression and a groove

| 和弦进行 / Chord progressions | 鼓型预览 / Drum patterns |
| --- | --- |
| [![按 Super Simple Chords 来源筛选和弦进行 / Filtering the progression library by Super Simple Chords](docs/screenshots/progressions-0.72.2.png)](docs/screenshots/progressions-0.72.2.png) | [![Disco 鼓型网格预览 / Disco drum pattern in the preview grid](docs/screenshots/drum-patterns-0.72.2.png)](docs/screenshots/drum-patterns-0.72.2.png) |

在进行库按来源与拍号筛选。左图选择了 Super Simple Chords，首条 Gentle 以 I–IV–I–V 展开。可按所选主音查看和弦名，再将进行应用到目标区间。鼓型预览显示实际起音的位置与力度，可以先听一个循环，再编写块尾加花。在混音器中单听鼓或低音所在的和弦轨，可检查两者怎样配合。

Filter progressions by source or meter. The Super Simple Chords selection on the left starts with Gentle, a I–IV–I–V progression. Read its chord names in the selected key, then apply it across the target regions. The drum preview shows the timing and dynamics of the groove. Listen to a cycle, edit its hits or add an ending fill. Solo the drums or the chord track that carries the bass to hear how they fit. [段落与进行 / Sections and progressions](docs/HELP.md#topic-4-10) · [节奏卷帘 / Rhythm roll](docs/HELP.md#topic-4-8)

### 让拍线跟随乐句 / Group beats to match the phrase

![5/8 小节的 3+2 拍组设置 / Editing a 5/8 bar grouped as 3+2](docs/screenshots/beat-groups-0.72.2.png)

同样是五个八分音符，3+2 与 2+3 的重心不同。在拍号编辑框中写下分组，卷帘与简谱会显示对应的拍线。弱起或中途缩短的小节也能保留实际时长。例如 6/8 乐句前只有一个八分音符的弱起，导出的 MIDI 可先写 1/8，再在第一个完整小节恢复 6/8。

Five eighth notes can lean into either 3+2 or 2+3. Enter the grouping in the meter editor to see those divisions in both roll and score. Pickups and shortened bars retain their actual length. For example, a one-eighth-note pickup into 6/8 can be written into MIDI as a 1/8 bar followed by 6/8 on the first full downbeat. [小节设置 / Bar settings](docs/HELP.md#topic-3-2) · [谱面拍线 / Score beat groups](docs/HELP.md#topic-6-2)

![弱起与第一完整小节在同一时间尺上对齐 / A one-eighth-note pickup before the first full 6/8 bar](docs/screenshots/short-bars-0.72.2.png)

上图以八分休止开始。旋律在第二小节进入，这个落点也会写进 DAW 迁移包的 MIDI 和时间轴。

This example opens with an eighth rest. The melody enters in bar two, and that downbeat is recorded in both the MIDI and the timeline that accompany the DAW handoff.

<a id="score"></a>

## 把同一首歌排成简谱 / Prepare the rehearsal score

![《山色与回声》的深色立体简谱，包含和弦、旋律和歌词 / The demo in dark spatial jianpu with chord symbols, melody and lyrics](docs/screenshots/score-0.72.2.png)

切换到「制谱」，选人声、乐器或两条旋律。在各自的歌词面板逐音对应唱词，用一字多音写拖腔，用说唱标记保留节奏。立体与紧凑简谱可排列多声部，传统简谱适合单声部。调整每行小节、反复与连音弧后导出白底 PDF。

Switch to **Score** and choose the vocal part, instrumental part or both. Fit lyrics to each melody, carry one syllable across multiple notes, or mark spoken passages to show their rhythm. Spatial and compact jianpu support polyphony. Traditional jianpu requires monophonic selected melodies. Set the bars per line, repeats and slurs, then export a white-background PDF. [歌词帮助 / Lyrics guide](docs/HELP.md#topic-6-7) · [拖腔示例 / Melisma project](examples/lingfeng-melisma.lfs) · [说唱示例 / Rap project](examples/lingfeng-rap.lfs)

### 常用功能索引 / Feature guide

| 要做什么 / Task | 工具与示例 / Tools and examples |
| --- | --- |
| 用键盘录入 / Play the parts | 暂停时按键逐步录入，松开所有琴键与延音踏板后前进。播放时实时记录击键力度，可吸附三连音。 / Enter notes step by step while paused. Release all keys and the sustain pedal to advance. During playback, record live with keyboard velocity and triplet snapping. [MIDI 键盘 / MIDI keyboard](docs/HELP.md#topic-3-7) |
| 分析与选和弦 / Find a harmony | 内置 87 个音级公式、146 个和弦名称，支持别名与自定义公式。九种调式支持按关系大调或实际主音显示音级。进行库可用等音根音搜索，例如 ♯VI 与 ♭VII 指向相同音高。 / The catalog covers 87 formulas and 146 names, with editable aliases and custom formulas. Across nine modes, display degrees against the relative major or modal tonic. Search progressions by enharmonic roots such as ♯VI and ♭VII. [调式音级 / Modal degrees](docs/HELP.md#topic-5-4) · [进行检索 / Progression search](docs/HELP.md#topic-4-10) |
| 排练段落 / Rehearse sections | 用主歌、副歌等段落名定位与循环，在谱面压缩重复段，标出多音连音弧与跨小节延音。 / Navigate and loop named sections such as verse or chorus. On the score, compress repeats, add phrase slurs and tie sustained notes across bars. [段落示例 / Section project](examples/lingfeng-sections.lfs) · [反复 / Repeats](docs/HELP.md#topic-6-8) · [连音弧 / Phrase slurs](docs/HELP.md#topic-6-10) |
| 试听编配 / Hear the arrangement | 分轨调节音量、独奏或静音。六组随附音源为三组 STK 音色、Greg Sullivan 电钢琴、GeneralUser GS 与 PFSynth 钢琴。 / Set each track’s level, solo or mute. The six bundled sound packs include three STK collections, Greg Sullivan electric pianos, GeneralUser GS and PFSynth piano. [播放 / Playback](docs/HELP.md#topic-7-1) · [音源 / Sound packs](docs/SOUNDBANKS.md) |

<a id="export"></a>

## 保存、交换与移交 / Save, exchange and hand off

| 用途 / Purpose | 文件与可保留的内容 / Formats and contents |
| --- | --- |
| 继续编辑 / Resume editing | `.lfs` 保存轨道、歌词、和弦、鼓点与谱面排版。打开旧工程也支持 `.leadsheet`。 / Save tracks, lyrics, harmony, drums and page layout in `.lfs`. Older `.leadsheet` projects can also be opened. |
| 在 DAW 继续制作 / Produce in a DAW | 导出含所选声部的分轨 MIDI、各自独立的 MIDI 及时间轴说明。分轨共用零点，保留开头的留白。向已有 DAW 工程导入时，核对速度、拍号和弱起后的第一拍。 / The DAW bundle includes a multitrack MIDI file, separate MIDI files and a timeline guide. All tracks share the same origin and retain leading rests. Check the tempo, meter and first downbeat when importing into an existing DAW session. |
| 和其他制谱工具交换 / Exchange notation | 支持导入导出 MusicXML、压缩 MXL 和 ABC。完整 ABC 可写两条旋律的首段唱词及和弦演奏音符，说唱歌词会省略。 / Import and export MusicXML, compressed MXL or ABC. Full ABC can include the first sung verse of each melody and the performed chord notes. It omits rap lyrics. |
| 生成 YuE2 输入 / Prepare YuE2 input | 使用兼容 ABC，要求单声部、大调或小调，并将音符边界和换和弦时点对齐到支持的二进制网格。导出前可确认和弦替换。 / YuE2-compatible ABC requires monophonic parts, major or minor keys and binary-grid timing for notes and chord changes. Review proposed chord substitutions before exporting. |
| 分享试听与排练 / Share audio and parts | MP3 可用随附音源离线渲染，也可通过 Windows MIDI 实时录制。PDF 输出当前谱面的所选页。 / Render an MP3 offline with the bundled sounds or record Windows MIDI output in real time. Export selected pages of the current score to PDF. |

[按格式导出 / Export by format](docs/HELP.md#topic-8-3) · [ABC 与 YuE2 / ABC and YuE2](docs/HELP.md#topic-8-2) · [工程格式 / File format](docs/FORMAT.md) · [示例工程 / Example projects](examples)

<a id="source"></a>

## 从源码运行与构建 / Run and build from source

在 Windows x64 上安装 Python 3.13，然后在仓库根目录的 PowerShell 中运行。应用支持中英文界面、深浅主题与本地工程文件。

Install Python 3.13 on Windows x64 and run these commands in PowerShell from the repository root. The app supports Chinese and English, light and dark themes, and local project files.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe main.py
```

重建包含六组音源的独立版时，先准备 Greg Sullivan 电钢琴音源，再执行构建。输出目录为 `dist/0.72.2/Lingfeng/`。

To rebuild the standalone app with its six sound packs, prepare the Greg Sullivan electric pianos and then run the build. The output is `dist/0.72.2/Lingfeng/`.

```powershell
.\.venv\Scripts\python.exe scripts/build_piano_packs.py --pack electric --download
.\build.ps1 -Python '.\.venv\Scripts\python.exe'
```

[构建与验证 / Build and validation](CONTRIBUTING.md) · [音源 / Sound packs](docs/SOUNDBANKS.md) · [发行日志 / Release history](CHANGELOG.md) · [问题反馈 / Report an issue](https://github.com/li-Ko-Ko/Lingfeng/issues)

原创代码采用 MIT 许可。依赖与音源保留各自许可。 / Original code is MIT-licensed. Dependencies and sound packs retain their own licenses. [MIT](LICENSE) · [第三方许可 / Third-party licenses](docs/THIRD_PARTY.md)
