# 伶风 Lingfeng

伶风是一款 Windows 流行音乐创作与简谱排版工具。用人声、乐器、和弦和鼓组轨写歌，添加歌词并导出简谱，或将分轨送到 DAW 继续制作。

Lingfeng is a Windows app for pop songwriting and numbered notation (jianpu). Write vocal and instrumental melodies, arrange chords and drums, add lyrics, and export a score or tracks for further production in a DAW.

**当前源码 / Current source · 0.72.1**　[从源码运行 / Run from source](#从源码运行--run-from-source)

## Windows 免安装版 / Windows portable · 0.68.1

[**下载伶风 0.68.1 · Windows x64 ZIP / Download portable ZIP**](https://github.com/li-Ko-Ko/Lingfeng/releases/download/v0.68.1/Lingfeng-0.68.1-Windows-x64.zip) · [SHA-256](https://github.com/li-Ko-Ko/Lingfeng/releases/download/v0.68.1/Lingfeng-0.68.1-Windows-x64.zip.sha256) · [发行说明 / Release notes](https://github.com/li-Ko-Ko/Lingfeng/releases/tag/v0.68.1)

将 ZIP 完整解压，打开 `Lingfeng` 文件夹，双击 `Lingfeng.exe` 即可开始创作。程序自带六组音源，无需安装 Python。移动程序时请移动整个文件夹。

Extract the entire ZIP, open the `Lingfeng` folder and run `Lingfeng.exe`. The app includes six sound packs and runs without a Python installation. To move it, copy the whole folder.

## 0.72.1 使用截图 / Screenshots

**编曲 / Arrangement** — 在钢琴卷帘编辑旋律，对照下方的和弦与节奏。Edit the melody in the piano roll with the chords and rhythm in view.

![伶风 0.72.1 编曲工作区 / Lingfeng arrangement workspace](docs/screenshots/arrangement-0.72.1.png)

**和弦快捷编辑 / Chord editing** — 右键和弦块，选择「编辑和弦」。图中的 F 大三和弦让低音落在强拍，上方和弦落在反拍。Right-click a chord block and choose **Edit chord**. Here the bass plays on strong beats and the F major chord answers on the offbeats.

![伶风 0.72.1 和弦快捷编辑中的低音与和弦设置 / Bass and chord settings in the chord editor](docs/screenshots/accompaniment-0.72.1.png)

**简谱 / Numbered notation** — 同一首内置演示《山色与回声》的立体简谱，显示音级、和弦与歌词。The same built-in demo in spatial jianpu, with scale degrees, chords and lyrics.

![伶风 0.72.1 简谱工作区 / Lingfeng numbered notation workspace](docs/screenshots/score-0.72.1.png)

## 开始创作 / Getting started

从 0.68.1 起，直接启动伶风会打开一个空白工程。要继续编辑已有作品，可在启动时指定工程文件，或在程序中打开。要跟随示例练习，选择「帮助 → 载入演示练习」。

Starting with 0.68.1, launching Lingfeng opens a blank project. To resume a saved project, pass its path at startup or open it in the app. To explore the demo, choose **Help → Load demo**.

[操作帮助 / User guide](docs/HELP.md) · [问题反馈 / Report an issue](https://github.com/li-Ko-Ko/Lingfeng/issues)

### 文件拖放 / Drag and drop (0.68.0+)

从文件资源管理器拖一个文件到主窗口或浮动编辑窗口。`.lfs` 和 `.leadsheet` 会打开工程。拖入 ABC、MIDI 或 MusicXML 会打开导入设置，可选择音轨和插入小节。拖入本地音源 ZIP 包，确认后即可添加音源。

Drag one file from File Explorer onto the main window or a floating editor. A `.lfs` or `.leadsheet` file opens the project. Drop an ABC, MIDI or MusicXML file to choose the tracks and the bar where you want to insert them. Drop a local sound pack ZIP and confirm to install it.

## 从 0.68.1 到 0.72.1 / Since 0.68.1

- **短小节与 MIDI / Short bars and MIDI** — 在时间轴上悬停可查看短小节的实际时长。将含弱起或中途短小节的工程导出到 DAW 时，后续小节仍从原来的位置开始。 / Hover over a short bar to see its duration. MIDI export preserves the start of the following bar, including after a pickup or a shortened bar mid-song.
- **和弦伴奏 / Chord accompaniment** — 在快捷编辑中分别设置低音和和弦的节奏与起始音，再到卷帘微调生成的音符。和弦库收录 87 个音级公式和 146 个名称。 / Set the rhythm and starting pitch for the bass and chord parts independently, then edit the generated notes in the piano roll. The chord library includes 87 formulas and 146 names.
- **拍组与预设 / Beat groups and presets** — 可将 5/8 小节分为 2+3 或 3+2，并在卷帘和简谱中对照拍线。选和弦进行或鼓型时，可按拍号与来源筛选。 / Group a 5/8 bar as 2+3 or 3+2 and see the beat divisions in the piano roll and score. Filter chord progressions and drum patterns by meter and source.

## 创作与制谱 / Songwriting and engraving

- **旋律、和弦和鼓组 / Melodies, chords and drums** — 用停靠或悬浮卷帘编辑音符，从和弦、和弦进行与鼓型库编排伴奏，调整鼓型循环和块尾加花。混音器支持分轨音量、独奏与静音。 / Edit notes in docked or floating rolls, arrange with chord, progression and drum libraries, and edit drum loops and fills. The mixer provides per-track volume, solo and mute.
- **简谱与歌词 / Jianpu and lyrics** — 提供立体、紧凑与传统简谱，支持双轨歌词、说唱、连音弧及 PDF 导出。立体与紧凑谱式可排多声部旋律。 / Engrave spatial, compact or traditional jianpu with lyrics on both melody tracks, rap, slurs and PDF export. Spatial and compact styles support polyphonic melodies.
- **导入与导出 / Import and export** — 导入 MIDI、ABC 和 MusicXML，MIDI 可保留原始时间或量化至普通及三连音格点。导出 MIDI、MusicXML/MXL、完整 ABC、YuE2 兼容 ABC、MP3 或 DAW 分轨迁移包。 / Import MIDI, ABC and MusicXML. Preserve original MIDI timing or quantize to straight and triplet grids. Export MIDI, MusicXML/MXL, full ABC, YuE2-compatible ABC, MP3 or a track bundle for your DAW.
- **本地工程 / Local projects** — 用 `.lfs` 保存创作、编排和排版，界面可切换中英文与浅深主题。 / Save songwriting, arrangement and layout in `.lfs` projects, with a Chinese or English interface and light or dark themes.

[示例工程 / Example projects](examples) · [ABC 与 YuE2 / ABC and YuE2](docs/HELP.md#topic-8-2) · [工程格式 / Project format](docs/FORMAT.md)

## 从源码运行 / Run from source

在 Windows x64 上安装 Python 3.13，在仓库根目录打开 PowerShell。 / Install Python 3.13 on Windows x64 and open PowerShell at the repository root.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe main.py
```

若要重建带音源的独立版，先下载并准备 Greg Sullivan 电钢琴，再执行构建。程序位于 `dist/0.72.1/Lingfeng/`。 / To rebuild the standalone app with its bundled sounds, prepare the Greg Sullivan electric pianos first, then run the build. The output is `dist/0.72.1/Lingfeng/`.

```powershell
.\.venv\Scripts\python.exe scripts/build_piano_packs.py --pack electric --download
.\build.ps1 -Python '.\.venv\Scripts\python.exe'
```

[构建与验证 / Build and validation](CONTRIBUTING.md) · [音源 / Soundbanks](docs/SOUNDBANKS.md) · [发行日志 / Release history](CHANGELOG.md)

原创代码采用 MIT，依赖与音源保留各自许可。 / Original code is MIT-licensed. Dependencies and sound packs retain their own licenses. [MIT](LICENSE) · [第三方许可 / Third-party licenses](docs/THIRD_PARTY.md)
