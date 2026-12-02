# 伶风 Lingfeng

**用耳朵学和声，用简谱写自己的歌。** 伶风是一款面向流行音乐学习与创作的 Windows 轻量音序器。你可以从示例里挑一句，边听边看旋律与和弦是怎么配合的。也可以从自己哼出的几颗音开始，试和弦、配鼓点、填上歌词。在钢琴卷帘里改过的乐句，切到简谱就能照着唱。

**Learn harmony by ear and write your own pop songs.** Lingfeng is a lightweight Windows sequencer that pairs a piano roll with numbered notation (*jianpu*). Explore how a melody fits its chords, or start with a tune of your own. Add a bass line, a drum part and lyrics, then sing from the same notes you just edited.

[**下载伶风 0.72.2 · Windows x64 免安装版 / Download portable ZIP**](https://github.com/li-Ko-Ko/Lingfeng/releases/download/v0.72.2/Lingfeng-0.72.2-Windows-x64.zip) · [SHA-256](https://github.com/li-Ko-Ko/Lingfeng/releases/download/v0.72.2/Lingfeng-0.72.2-Windows-x64.zip.sha256) · [发行说明 / Release notes](https://github.com/li-Ko-Ko/Lingfeng/releases/tag/v0.72.2)

完整解压，双击 `Lingfeng/Lingfeng.exe`。软件自带六组音源，打开就是空白工程。想先听一首歌，可以在「帮助 → 载入演示练习」打开《山色与回声》。

Extract the ZIP and run `Lingfeng/Lingfeng.exe`. Six sound packs are included for offline playback. Start writing in the blank project, or choose **Help → Load demo** to explore the song pictured below.

[跟着示例学 / Learn](#learn) · [写一段自己的歌 / Compose](#compose) · [填词与排练 / Sing](#score) · [分享作品 / Share](#export) · [操作手册 / User guide](docs/HELP.md) · [从源码运行 / Source](#source)

<a id="learn"></a>

## 从两小节听懂旋律与和弦 / Hear how a melody fits its chords

![《山色与回声》的编曲界面，旋律音符和下方的和弦、鼓点按小节对齐 / The demo’s melody, chords and drums aligned by bar](docs/screenshots/arrangement-0.72.2.png)

1. **先听旋律。** 在时间轴下半部的时间尺上点到句首，从这里拖出两小节，再按播放。先静音和弦轨，跟着哼一遍，再打开和弦轨，听同一条旋律加上伴奏的感觉。
2. **找到落点。** 把鼠标移到旋律下方的一个和弦块，卷帘会亮出这段里的和弦音。看看乐句最后一个音落在哪一行，再把它移到邻近的音，听过后按 `Ctrl+Z` 比较原句。
3. **换成简谱唱一次。** 在「制谱」中对照旋律数字、和弦级数与歌词。在「谱面选项」勾选「圈出和弦音」，在谱上找到刚才听过的落点。

Click the lower half of the time ruler at the start of a phrase, then drag out a two-bar loop. Hum the melody with the chord track muted and bring the harmony back. Hover over a chord to highlight its tones in the roll. Move the last melody note, listen, and undo to compare. In **Score → Score options**, select **Circle chord tones** to find the same notes in jianpu. [循环选区 / Loop a phrase](docs/HELP.md#topic-2-4) · [圈出和弦音 / Circle chord tones](docs/HELP.md#topic-5-2)

![《山色与回声》的立体简谱，旋律数字、和弦标记和歌词可对照阅读 / The demo in numbered notation with chord symbols and lyrics](docs/screenshots/score-0.72.2.png)

**伶风作为音序器的特色**在于可以从三个角度读同一句音乐。和弦级数告诉你它在调里的位置，卷帘显示低音和上方声部究竟怎么弹，简谱让你对着歌词唱出来。比如看到 Dm/F，可以打开和弦卷帘找到低音 F，右键「试听和弦」听它在这段里实际怎么弹，再回到旋律听两者怎样衔接。

A distinctive part of Lingfeng is how you can read the same phrase as harmony, performance and song. The Roman numeral tells you where the chord sits in the key. The roll shows how it is voiced and timed. For Dm/F, find the F in the bass, use the chord’s context menu to hear the played notes, then sing the melody over it from the score. [低音与转位 / Bass and inversion](docs/HELP.md#topic-4-5)

<a id="compose"></a>

## 从一句旋律写出一段歌 / Build a song from one phrase

**先记下你哼的那句。** 用鼠标在卷帘上画音符，或用 MIDI 键盘逐步录入、实时弹奏。已经弹好的 MIDI 可以直接拖入，选好轨道和插入小节，保留原来的时点或吸附到网格。人声和乐器各有一条旋律，可以边听主唱，边为句尾写一句乐器回应。

Enter a tune with the mouse, step through it on a MIDI keyboard, or record your playing live. You can also drop in a MIDI file, choose its tracks and insertion bar, and keep or quantize the timing. The separate vocal and instrumental rolls let you write a response to the singer’s last line. [音符录入示例 / Note-entry project](examples/lingfeng-input.lfs) · [MIDI 键盘 / MIDI keyboard](docs/HELP.md#topic-3-7) · [导入 MIDI / Import MIDI](docs/HELP.md#topic-8-1)

### 给同一句试两种伴奏 / Try two backings under one melody

| 为旋律找和声 / Find a progression | 为段落找律动 / Choose a groove |
| --- | --- |
| [![和弦进行库中的 Gentle，级数为 I–IV–I–V / The Gentle progression in the library](docs/screenshots/progressions-0.72.2.png)](docs/screenshots/progressions-0.72.2.png) | [![Disco 鼓型里各鼓件的击打位置与力度 / Hits and velocities in the Disco drum preview](docs/screenshots/drum-patterns-0.72.2.png)](docs/screenshots/drum-patterns-0.72.2.png) |

从进行库挑一个熟悉的走向。左图的 **Gentle** 是 I–IV–I–V，在 C 大调里就是 C–F–C–G。写一小句，让最后一个音停在 G 和弦上，再把末尾的和弦换成 C，听哪一种更像你想要的句尾。右图的 **Disco** 鼓型可以先在库里试听。把它写进节奏块，再到节奏卷帘逐个移动鼓点、改力度，或在副歌前留一拍空白。

Try **Gentle** from the progression library. In C major its I–IV–I–V becomes C–F–C–G. Hold your last melody note over G, then try C in its place and listen to how the phrase ends. Audition **Disco** in the library and apply it to a rhythm block. In the rhythm roll, adjust individual hits and velocities or leave a beat of silence before the chorus. [段落与进行 / Progressions](docs/HELP.md#topic-4-10) · [编辑鼓点 / Edit drum hits](docs/HELP.md#topic-4-8)

![F 大和弦的伴奏设置，低音在强拍，上方和弦在反拍 / Strong-beat bass and offbeat upper voices on an F major chord](docs/screenshots/accompaniment-0.72.2.png)

**同一个和弦也可以弹出不同律动。** 试试图中的 F 大和弦，让低音踩强拍、上方和弦弹反拍。在「编辑和弦」勾选「重新生成和弦」并确认，这两组声部就写成了可逐音编辑的 MIDI。把一个和弦音拖长或把低音提前，就能听到自己写的变化。

Give the bass and upper voices different rhythms on the same F chord. After you confirm **Regenerate chord** in the editor, you can lengthen a chord tone or bring a bass note in early and hear the result. [伴奏节奏 / Accompaniment rhythms](docs/HELP.md#topic-4-3)

<details>
<summary>读懂 Dm/F 和 C/?，判断哪些音可以替换 / What can I change in Dm/F or C/?</summary>

| 卷帘里实际写了什么 / Notes in the roll | 能怎样改 / What you can change |
| --- | --- |
| 低音 F，上方 D–F–A，两个声部都有 F。 / F bass under D–F–A. | 识别为 Dm/F。可以替换根音、性质、低音或转位。 / Change the root, quality, bass or inversion. |
| 上方 C–E–G，低音未知，显示 C/?。或低音 D、上方 F–A，合并才能识别出 Dm，上方没有 D。 / C–E–G with unknown bass, or D bass under F–A with Dm selected from the combined notes. | 局部替换仅开放「性质」。它按识别名称的根音重建标准原位和弦，会替换块内原有的 MIDI 音符。 / Quality replacement rebuilds the region’s MIDI as a standard root-position chord on the selected root. |
| 两个声部合起来仍无法识别和弦。 / The notes yield no chord name. | 四项局部替换均禁用。可以手动改音，或重新生成整块。 / Edit the notes directly or regenerate the whole region. |

![C/? 的快捷编辑框，关闭重新生成后仍可替换和弦性质 / The C/? quick editor allows quality replacement with regeneration unchecked](docs/screenshots/quality-only-0.72.2.png)

[动手试和弦 / Chord-editing project](examples/lingfeng-chord-editing.lfs) · [快捷编辑 / Quick editing](docs/HELP.md#topic-4-2)

</details>

### 数一数乐句里的拍子 / Find the pulse of a phrase

![5/8 小节按 3+2 分组 / A 5/8 bar grouped as 3+2](docs/screenshots/beat-groups-0.72.2.png)

试着把五个八分音符数成「一二三、一二」，再数成「一二、一二三」。在 5/8 小节里把拍组从 3+2 换为 2+3，卷帘和简谱的拍线会随之改变。按新分组试写一遍鼓点，再听乐句重心落在哪。

Count five eighth notes as 3+2 and then as 2+3. Change the grouping in a 5/8 bar to see the guides move in the roll and on the page. Place drum hits at the start of each group and listen to the difference. [拍组设置 / Bar settings](docs/HELP.md#topic-3-2) · [谱面拍线 / Beat guides](docs/HELP.md#topic-6-2)

![一个八分休止的弱起小节，后接第一个完整的 6/8 小节 / A one-eighth-rest pickup followed by the first full 6/8 bar](docs/screenshots/short-bars-0.72.2.png)

遇到弱起，可以只给开头留下乐句需要的时长。图中的第一小节只有一个八分休止，旋律从后面的完整 6/8 小节进入。把它导出为 MIDI，这个入口仍在原来的位置。

For a pickup, give the opening bar just the length it needs. Here an eighth rest precedes the first full bar of 6/8. The melody enters on that downbeat in the exported MIDI as well. [弱起与导出 / Pickups and export](docs/HELP.md#topic-8-4)

<a id="score"></a>

## 填上歌词，唱给别人听 / Fit the words and rehearse

在人声旋律下填一句自己的词，唱一遍，听哪个字需要拖长。一个字唱过几个音时可以写成一字多音，说唱段可以单独标出节奏。乐器旋律也有自己的歌词面板。给主歌和副歌命名，循环练习难唱的一句，再用连音弧、反复记号和每行小节数整理成排练谱。单旋律可以用传统简谱，有叠音时可选立体或紧凑简谱。

Fit a line of lyrics to the vocal melody and sing it back. One syllable can span several notes, and spoken lines can keep their rhythm. The instrumental melody has its own lyrics panel. Name the verse and chorus, loop the difficult phrase, then add slurs and repeats to the rehearsal score. Choose traditional jianpu for single-note lines, or spatial or compact notation for overlapping notes. [填词 / Lyrics](docs/HELP.md#topic-6-7) · [一字多音示例 / Melisma project](examples/lingfeng-melisma.lfs) · [说唱示例 / Rap project](examples/lingfeng-rap.lfs) · [段落示例 / Song sections](examples/lingfeng-sections.lfs)

**还想试什么？ / Keep exploring**

| 想弄清的问题 / Question | 可以试的操作 / Try this |
| --- | --- |
| 同一个音在换调式后是第几级？ / Which degree is this note in a different mode? | 在九种调式中切换，用关系大调或实际主音读音级，再对照音名。 / Compare the relative-major and modal-tonic degree labels against the note names. [调式音级 / Modal degrees](docs/HELP.md#topic-5-4) |
| Gm–C–F 为什么也叫 ii–V–I？ / When is Gm–C–F a ii–V–I? | 在「保存所选和弦」里把参考主音从 C 换成 F，原来的 v–I–IV 就读成 ii–V–I。保存后可以在别的调上试这组进行。 / Change the reference tonic from C to F to see the numerals change, then reuse the saved progression in a new key. [保存进行 / Save a progression](docs/HELP.md#topic-4-10) |
| 为什么同一组音可以有几个和弦名？ / Why can one set of notes have several chord names? | 在和弦性质设置里对照音级公式和别名。内置 87 个公式、146 个名称。在「工具 → 管理和弦」添加的新公式，被作品用到后会随工程保存。 / Compare 87 formulas and 146 names. Add a formula in **Manage chords** and use it in the song to save its definition with the project. [和弦名称与公式 / Chord names and formulas](docs/HELP.md#topic-5-4) |
| 哪个声部盖住了主唱？ / Which part is masking the vocal line? | 在混音器逐轨独奏、静音、调整音量，听清楚后再一起播放。 / Solo, mute and balance individual tracks, then listen to them together. [播放与音源 / Playback and sounds](docs/HELP.md#topic-7-1) |

<a id="export"></a>

## 把写好的歌带到下一次排练 / Share the song and keep writing

| 你想做什么 / What’s next? | 选哪种文件 / What to save |
| --- | --- |
| 留下今天的草稿 / Pick up where you left off | 保存 `.lfs`，下次接着改旋律、歌词、伴奏和排版。也能打开旧版 `.leadsheet` 工程。 / Save the song and page layout together in an editable project. |
| 让朋友跟唱 / Give someone a part to sing | 导出选定谱页的 PDF，配一份用内置音源离线渲染的 MP3，让对方边看边听。 / Send a PDF of the selected pages and an MP3 rendered with the bundled sounds. |
| 交给编曲伙伴 / Continue in a DAW | 导出分轨 MIDI，或用 DAW 迁移包取得共用起点的独立 MIDI 和时间轴说明，保留弱起与开头留白。 / Send multitrack MIDI or a DAW bundle with separate, aligned tracks and a timeline guide. |
| 在其他制谱软件续写 / Edit the notation elsewhere | 导入导出 MusicXML、MXL 或 ABC。完整 ABC 可带两条旋律各自的首段唱词和实际弹奏的和弦音，说唱歌词除外。 / Exchange MusicXML, compressed MXL or ABC. Full ABC can carry the first sung verse of each melody and the performed chord notes. |
| 准备 YuE2 输入 / Prepare input for YuE2 | 用兼容 ABC 导出单声部大调或小调素材。将音符边界与换和弦时点对齐到支持的二进制网格，可在导出前核对和弦替换。 / Use compatible ABC for monophonic major/minor material with grid-aligned notes and changes. Review chord substitutions before export. |

[导出操作 / Export guide](docs/HELP.md#topic-8-3) · [ABC 与 YuE2 / ABC and YuE2](docs/HELP.md#topic-8-2) · [更多示例工程 / More practice projects](examples)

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
