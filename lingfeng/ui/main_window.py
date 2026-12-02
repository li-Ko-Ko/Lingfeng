from __future__ import annotations
import copy
import sys

from pathlib import Path
from PySide6.QtCore import Qt,QTimer,QSignalBlocker,Signal
from PySide6.QtGui import QFont,QAction,QKeySequence,QShortcut,QIcon,QActionGroup
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QFrame, QLabel, QPushButton, QToolButton, QComboBox, QCheckBox, QStackedWidget, QSplitter, QFileDialog, QMessageBox, QInputDialog, QDialog, QDialogButtonBox, QMenu, QMenuBar, QSizePolicy, QSlider, QWidgetAction, QFormLayout
from lingfeng.music.model import Project, PPQ, FONT_SIZE_MAX, pitch_name, uid, demo_project
from lingfeng.engraving.compatibility import melody_overlap, traditional_conflicts
from lingfeng.ui.piano_roll import (
    CHORD_LANE_DEFAULT_HEIGHT, CHORD_LANE_MAX_HEIGHT, PianoRoll, minimum_chord_lane_height, navigator_colors,
    NAVIGATOR_MIN_HEIGHT, NAVIGATOR_MAX_HEIGHT, WHEEL_SCROLL_DEFAULT, WHEEL_SCROLL_MIN, WHEEL_SCROLL_MAX,
)
from lingfeng.ui.score_view import ScoreView
from lingfeng.ui.dialogs import NoteDialog, ChordDialog, MarkerDialog, SoundSettingsDialog
from lingfeng.ui.controls import DurationSelector, GridSelector, RollViewControls, IconButton, SizeControl, FontSizeControl, TempoControl
from lingfeng.ui.theme import stylesheet, apply_theme, is_dark
from lingfeng.audio.transport import Transport
from lingfeng.engraving.notation import ScoreLayout
from lingfeng.audio.midi import export_daw_bundle
from lingfeng.ui.fonts import ensure_fonts
from lingfeng.ui.file_drop import FILE_TYPES, FileDropFilter

from lingfeng.music.note_operations import NoteClipboard, shift_in_scale, join_notes, split_notes
from lingfeng.ui.flow_layout import FlowLayout
from lingfeng.platform.i18n import tr, set_language
from lingfeng.ui.language_filter import DialogLanguageFilter
from lingfeng.platform.help_content import BRAND
from lingfeng.ui.help_dialog import HelpDialog, ColorSettingsDialog
from lingfeng.ui.theme import set_roll_palettes, set_roll_coloring, set_note_degrees
from lingfeng.ui.rhythm_guides import GUIDE_PIECES, guide_preferences
from lingfeng.engraving.presentation import apply_forced_row, add_compression, add_annotation, forced_row_allowed

from lingfeng.platform.paths import resource_root, user_data_dir, documents_dir, safe_name

STYLE=stylesheet(False)


def button(text,slot=None,checkable=False):
    b=QPushButton(text);b.setCheckable(checkable)
    if slot:b.clicked.connect(slot)
    return b


def row(parent=None):
    layout=FlowLayout(parent);layout.setContentsMargins(12,7,12,7);layout.setSpacing(8);return layout


from lingfeng.ui.workspace import WorkspaceMixin
from lingfeng.ui.panes import MixerToggle, TitleBar
from lingfeng.ui.history import HistoryMixin, HistoryState

class MainWindow(HistoryMixin,WorkspaceMixin,QMainWindow):
    thumbnailPiecesChanged=Signal()
    def __init__(self,project=None):
        from lingfeng.platform.preferences import load_preferences
        from lingfeng.ui.windowing import set_app_identity
        set_app_identity()
        super().__init__()
        ensure_fonts()
        preferences = load_preferences(user_data_dir())
        self._preferences = preferences
        self.language = preferences.get('language', 'zh')
        set_language(self.language)
        self.project = project if project is not None else self.blank_project()
        self.path = None
        self.setAcceptDrops(True)
        self.file_drop_filter = FileDropFilter(self)
        QApplication.instance().installEventFilter(self.file_drop_filter)
        if not self.project.chords:self.project.fill_chord_gaps()
        self.dirty=False;self.undo_history=[];self.redo_history=[];self.clipboard=None;self.note_clipboard=None;self.chord_clipboard=None;self.clipboard_kind=None
        self.playhead=0;self.play_anchor=0;self.transport_active=False;self.workspace='compose';self.loading=False;self.loop_range=None
        self.harmony_window=None;self.syncing_views=False;self.volume_before=None;self.dragging_volume=False
        self.settings_dialog=None
        self.volume_timer=QTimer(self);self.volume_timer.setSingleShot(True);self.volume_timer.setInterval(350);self.volume_timer.timeout.connect(self.commit_volume)
        self.transport=Transport(self);self.transport.error.connect(self.status_message)
        self.transport.router_opener=self.load_audio_router
        self.setWindowFlags(Qt.WindowType.Window|Qt.WindowType.FramelessWindowHint|Qt.WindowType.WindowMinMaxButtonsHint);self.setWindowTitle(BRAND);self.resize(1420,900);self.setMinimumSize(620,560)
        self.setWindowIcon(QIcon(str(resource_root()/'assets'/'lingfeng.ico')))
        stored_lanes=preferences.get('roll_lane_visibility',{})
        self.roll_lane_visibility={}
        for surface in ('melody','harmony','melody_0','melody_1'):
            settings=stored_lanes.get(surface,{}) if isinstance(stored_lanes,dict) else {}
            if not isinstance(settings,dict):settings={}
            self.roll_lane_visibility[surface]=dict(chords=settings.get('chords') is not False,drums=settings.get('drums') is True)
        from lingfeng.audio.velocity import set_options
        set_options(preferences.get('chord_velocity_options'))
        from lingfeng.platform.chord_preferences import load_preferences as load_chord_preferences
        load_chord_preferences(preferences)
        from lingfeng.platform.rhythm_preferences import load_preferences as load_rhythm_preferences
        load_rhythm_preferences(preferences)
        self.project.rescan_harmony()
        from lingfeng.platform.context_menu_preferences import load_preferences as load_context_menu_preferences
        load_context_menu_preferences(preferences)
        from lingfeng.music.chord_operations import set_quality_order
        from lingfeng.ui.keybindings import load_bindings, EditorKeys
        self.keybindings=load_bindings(preferences.get('keybindings',{}));self.editor_keys=EditorKeys(self);QApplication.instance().installEventFilter(self.editor_keys)
        set_quality_order(preferences.get('chord_order',[]))
        from lingfeng.ui.dialogs import chord_edit_defaults
        self.chord_edit_options=chord_edit_defaults(preferences.get('chord_edit_options',{}),legacy='quick_chord_qualities' not in preferences)
        self.last_project_dir=preferences.get('last_project_dir',str(documents_dir()))
        from lingfeng.music.progressions import load_library
        self.progression_presets=load_library(preferences.get('progression_presets',[]),preferences.get('progression_catalog_version',0))
        from lingfeng.ui.theme import set_accidental_preference
        set_accidental_preference(preferences.get('accidental_preference','sharp'))
        set_roll_palettes(preferences.get('colors',{}))
        set_roll_coloring(preferences.get('roll_coloring',{}))
        set_note_degrees(preferences.get('show_note_degrees',True))
        self.rhythm_guides=guide_preferences(preferences.get('rhythm_guides'))
        from lingfeng.music.quantization import normalize_triplet_denominators
        self.midi_import_triplets=normalize_triplet_denominators(preferences.get('midi_import_triplets'))
        self.chord_highlight_enabled=preferences.get('chord_highlight_enabled',True) is not False
        self.highlight_policy='follow' if preferences.get('highlight_policy')=='follow' else 'always'
        from lingfeng.ui.drum_thumbnail import hidden_thumbnail_pitches
        self.thumbnail_hidden_pitches=hidden_thumbnail_pitches(preferences)
        self.follow_drum_thumbnail=preferences.get('follow_drum_thumbnail') is not False
        label=preferences.get('drum_note_label')
        self.drum_note_label=label if label in ('name','velocity') else 'off'
        self.drum_velocity_visible=preferences.get('drum_velocity_visible',True) is not False
        saved_lanes=preferences.get('arrangement_visibility',{})
        if not isinstance(saved_lanes,dict):saved_lanes={}
        self.arrangement_visibility={'chords':saved_lanes.get('chords',True) is not False,'drums':saved_lanes.get('drums') is True}
        self.drum_roll_lane_visible=preferences.get('drum_roll_lane_visible',True) is not False
        self.drum_show_pitch=preferences.get('drum_show_pitch',False) is True
        self.repeat_project=preferences.get('repeat_project',True) is not False
        self._rhythm_guide_cache=None
        self.show_information=preferences.get('show_information',True)
        ruler=preferences.get('chord_ruler_scale',1);self.chord_ruler_scale=ruler if ruler in (0,.25,.5,1,2,'bar') else 1
        height=preferences.get('chord_lane_height',CHORD_LANE_DEFAULT_HEIGHT)
        self.chord_lane_height=max(minimum_chord_lane_height(),min(CHORD_LANE_MAX_HEIGHT,height)) if type(height) is int else CHORD_LANE_DEFAULT_HEIGHT
        tracks=preferences.get('navigator_tracks',['vocal','instrument'])
        if not isinstance(tracks,list):tracks=['vocal','instrument']
        self.navigator_tracks=[key for key in ('vocal','instrument','chords') if key in tracks]
        self.navigator_layout='stacked' if preferences.get('navigator_layout')=='stacked' else 'pitch'
        self.navigator_colors=navigator_colors(preferences.get('navigator_colors'))
        height=preferences.get('navigator_height')
        self.navigator_height=max(NAVIGATOR_MIN_HEIGHT,min(NAVIGATOR_MAX_HEIGHT,height)) if type(height) is int else None
        speed=preferences.get('roll_wheel_speed')
        self.roll_wheel_speed=max(WHEEL_SCROLL_MIN,min(WHEEL_SCROLL_MAX,speed)) if type(speed) in (float,int) else WHEEL_SCROLL_DEFAULT
        self.language_filter=DialogLanguageFilter(self);QApplication.instance().installEventFilter(self.language_filter)
        self.build_ui();self.build_menu();self.refresh();self.set_theme(preferences.get('theme','light'));self.enable_native_frame()
        self.sync_thumbnail_playback()
        from lingfeng.audio.midi_input import MidiInputController
        self.midi_input=MidiInputController(self)
        self.timer=QTimer(self);self.timer.setTimerType(Qt.TimerType.PreciseTimer);self.timer.setInterval(8);self.timer.timeout.connect(self.playback_tick);self.timer.start()
        self.autosave=QTimer(self);self.autosave.setInterval(30000);self.autosave.timeout.connect(self.recover_save);self.autosave.start()
        QTimer.singleShot(0,self,lambda:self.roll.center_pitch(60))
        self.status_message(tr('Smart：空白拖动框选 · Draw：单击写入或删除，拖动编辑 · 右键复制变换'))
        from lingfeng import __version__
        if preferences.get('app_version')!=__version__:self.save_preferences()

    def build_ui(self):
        self._chord_height_lanes=[]
        self._navigators=[]
        shell=QWidget();shell.setObjectName('shell');main=QVBoxLayout(shell);main.setContentsMargins(0,0,0,0);main.setSpacing(0);self.setCentralWidget(shell)
        header=QFrame();header.setObjectName('header');h=row(header);self.header_layout=h;h.setContentsMargins(8,4,8,4)
        brand=QVBoxLayout();brand.setSpacing(1);brand.setContentsMargins(0,0,0,0);name=QLabel(BRAND);name.setObjectName('brand');name.hide()
        self.subtitle=QLabel();self.subtitle.setObjectName('subtitle');self.subtitle.setMaximumWidth(240);self.subtitle.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);brand.addWidget(self.subtitle);h.addLayout(brand);h.addSpacing(12)
        self.compose_button=button(tr('创作'),lambda:self.switch_workspace('compose'),True);self.score_button=button(tr('制谱'),lambda:self.switch_workspace('score'),True)
        self.score_button.setToolTip(tr('切入制谱时同步音乐；卷帘编辑期间保留当前谱面。'))
        self.score_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        h.addWidget(self.compose_button);h.addWidget(self.score_button);h.addStretch()
        self.play_button=IconButton('play');self.play_button.activated.connect(self.toggle_play);self.play_button.setObjectName('play');h.addWidget(self.play_button)
        self.replay_button=IconButton('replay');self.replay_button.activated.connect(self.replay);self.replay_button.doubleActivated.connect(self.return_to_start);h.addWidget(self.replay_button)
        self.loop=QCheckBox(tr('循环选区'));self.loop.toggled.connect(self.change_loop);h.addWidget(self.loop)
        self.follow_playhead=QCheckBox(tr('跟随播放游标'));self.follow_playhead.setChecked(True);self.follow_playhead.setToolTip(tr('勾选时定位到当前游标，播放时继续跟随。已同步的窗口共用跟随设置。'));h.addWidget(self.follow_playhead)
        self.tempo_control = TempoControl(self)
        self.bpm = self.tempo_control.rate
        h.addWidget(self.tempo_control)
        main.addWidget(header)
        self.stack=QStackedWidget();main.addWidget(self.stack,1)
        self.compose=QWidget();self.compose_layout=QVBoxLayout(self.compose);self.compose_layout.setContentsMargins(16,14,16,12);self.stack.addWidget(self.compose)
        self.score_page=QWidget();self.score_layout=QVBoxLayout(self.score_page);self.score_layout.setContentsMargins(14,10,14,10);self.score_layout.setSpacing(8);self.stack.addWidget(self.score_page)
        st=row();st.setContentsMargins(2,0,2,0)
        self.score_style=QComboBox()
        for text,value in [(tr('立体简谱'),'spatial'),(tr('立体简谱 · 紧凑'),'compact'),(tr('传统简谱'),'traditional')]:self.score_style.addItem(text,value)
        self.score_style.currentIndexChanged.connect(lambda:self.set_notation('style',self.score_style.currentData()));st.addWidget(self.score_style)
        self.score_selection=QComboBox();self.score_selection.addItem(tr('小节选择'),'measure');self.score_selection.addItem(tr('拍选择'),'beat');self.score_selection.addItem(tr('音符选择'),'note');self.score_selection.currentIndexChanged.connect(lambda:self.score_view.canvas.set_selection_unit(self.score_selection.currentData()));st.addWidget(self.score_selection)
        def score_field(label,field,extra=None):
            group=QWidget();line=QHBoxLayout(group);line.setContentsMargins(0,0,0,0);line.setSpacing(6)
            text=QLabel(tr(label));text.setBuddy(field);line.addWidget(text);line.addWidget(field)
            if extra is not None:line.addWidget(extra)
            st.addWidget(group)
        self.perline=SizeControl(4,1,16);self.perline.setSuffix('')
        self.perline.currentIndexChanged.connect(lambda:self.set_notation('per_line',self.perline.currentData()));score_field('每行小节',self.perline)
        self.note_font=FontSizeControl();self.note_font.setMaximum(FONT_SIZE_MAX);self.font_limit_label=QLabel(tr('建议上限 {0}',FONT_SIZE_MAX))
        self.note_font.currentIndexChanged.connect(lambda:self.set_notation('font_size',self.note_font.currentData()));score_field('音符字号',self.note_font,self.font_limit_label)
        st.addWidget(button(tr('推荐字号'),self.recommend_score_font))
        self.rowgap=SizeControl(15,4,32);self.rowgap.setSuffix('');self.rowgap.valueChanged.connect(lambda n:self.set_notation('row_gap',n));score_field('音高间距',self.rowgap)
        self.system_gap=SizeControl(12,0,80);self.system_gap.setSuffix('');self.system_gap.valueChanged.connect(lambda n:self.set_notation('system_gap',n));score_field('谱行间距',self.system_gap)
        self.score_zoom=QComboBox()
        self.score_zoom.addItem(tr('填满屏幕'),'width');self.score_zoom.addItem(tr('整页显示'),'page')
        for percent in (25,50,75,100,125,150,200,300,400):self.score_zoom.addItem(f'{percent}%',percent/100)
        self.score_zoom.setToolTip(tr('填满屏幕按可视宽度缩放；Ctrl+鼠标滚轮缩放，按住鼠标中键拖动页面。'))
        self.score_zoom.currentIndexChanged.connect(self.change_score_zoom);st.addWidget(self.score_zoom)
        st.addStretch()
        self.edit_toggle=button(tr('展开编辑器'),self.toggle_editor,True);self.edit_toggle.setChecked(True);self.edit_toggle.hide()
        self.score_options=IconButton('options');self.score_options.setToolTip(tr('谱面选项'));self.score_options.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu=QMenu(self.score_options);panel=QWidget();form=QFormLayout(panel);form.setSpacing(12)
        self.circle=QCheckBox(tr('圈出和弦音'));self.circle.toggled.connect(lambda v:self.set_notation('circles',v));form.addRow(self.circle)
        self.chromatic=QCheckBox(tr('调外音着色'));self.chromatic.toggled.connect(lambda v:self.set_notation('color',v));form.addRow(self.chromatic)
        self.scale_lines=QCheckBox(tr('显示其它音阶谱线'));self.scale_lines.toggled.connect(lambda v:self.set_notation('show_scale_lines',v));form.addRow(self.scale_lines)
        self.showlyrics=QCheckBox(tr('显示歌词'));self.showlyrics.toggled.connect(lambda v:self.set_notation('lyrics',v));form.addRow(self.showlyrics)
        self.score_tracks={}
        for key,label in (('show_melody','人声旋律'),('show_instrument','乐器旋律'),('show_chords','和弦'),
                          ('show_melody_lyrics','人声歌词'),('show_instrument_lyrics','乐器歌词')):
            check=QCheckBox(tr(label))
            check.toggled.connect(lambda value,field=key:self.set_notation(field,value))
            self.score_tracks[key]=check
            form.addRow(check)
        self.dock_height=SizeControl(360,160,1000);self.dock_height.setSingleStep(20);self.dock_height.currentIndexChanged.connect(self.resize_dock);form.addRow(tr('编辑器高度'),self.dock_height)
        widget_action=QWidgetAction(menu);widget_action.setDefaultWidget(panel);menu.addAction(widget_action);self.score_options.setMenu(menu);st.addWidget(self.score_options)
        self.score_layout.addLayout(st)
        self.score_splitter=QSplitter(Qt.Orientation.Vertical);self.score_view=ScoreView(self.project,deferred=True);self.score_view.zoomChanged.connect(self.sync_score_zoom);self.score_splitter.addWidget(self.score_view);self.score_layout.addWidget(self.score_splitter,1)
        self.score_view.canvas.layoutChanged.connect(self.sync_score_font)
        self.score_view.canvas.noteSpelling.connect(self.set_spelling);self.score_view.canvas.lineBreak.connect(self.toggle_linebreak);self.score_view.canvas.measureClicked.connect(self.score_bar_clicked)
        self.score_view.canvas.chordSpelling.connect(self.set_chord_spelling)
        self.score_view.canvas.playheadChanged.connect(lambda tick:self.seek(self.roll.snap_time(tick)))
        self.score_view.canvas.pasteRequested.connect(lambda tick:self.note_command(self.roll,'paste',tick))
        self.score_view.canvas.commandRequested.connect(self.score_command)
        self.editor=QFrame();self.editor.setObjectName('melodyDock');ed=QVBoxLayout(self.editor);ed.setContentsMargins(0,0,0,0);ed.setSpacing(0)
        tools=row();self.tool=QComboBox()
        for text,value in [(tr('智能工具'),'smart'),(tr('绘制工具'),'draw')]:self.tool.addItem(text,value)
        self.tool.currentIndexChanged.connect(lambda:setattr(self.roll,'tool',self.tool.currentData()));tools.addWidget(self.tool)
        tools.addWidget(QLabel(tr('时值')));self.length=DurationSelector();self.length.currentIndexChanged.connect(self.change_duration);tools.addWidget(self.length)
        self.dotted=self.length.dotted_action
        self.grid=GridSelector();self.grid.currentIndexChanged.connect(self.change_grid)
        self.harmony_button=button(tr('和弦钢琴卷帘'),lambda:self.open_harmony());tools.addWidget(self.harmony_button)
        tools.addStretch();ed.addLayout(tools)
        self.roll=PianoRoll(self.project);ed.addWidget(self.roll,1)
        bottom=row();self.view_controls=RollViewControls(self.roll);tools.addWidget(self.view_controls.options);bottom.addWidget(self.view_controls);bottom.addStretch()
        self.volume_sliders={};self.volume_labels={};self.mute_buttons={};self.solo_buttons={}
        for key in ('melody','instrument','chords','drums'):
            name=self.track_name(key)
            audio_group=QWidget();audio_row=QHBoxLayout(audio_group);audio_row.setContentsMargins(0,0,0,0);audio_row.setSpacing(6)
            label=QLabel(name);audio_row.addWidget(label)
            for letter,buttons in (('S',self.solo_buttons),('M',self.mute_buttons)):
                toggle=MixerToggle(letter);toggle.describe(name);buttons[key]=toggle
                toggle.toggled.connect(self.update_audio);audio_row.addWidget(toggle)
            slider=QSlider(Qt.Orientation.Horizontal);slider.setRange(0,127);slider.setFixedWidth(85)
            slider.setTracking(True)
            slider.sliderPressed.connect(self.begin_volume_drag)
            slider.sliderReleased.connect(self.end_volume_drag)
            value=QLabel();value.setFixedWidth(27);slider.setToolTip(tr('轨道音量 CC7，独立于音符力度'))
            slider.valueChanged.connect(lambda volume,k=key:self.change_volume(k,volume));audio_row.addWidget(slider);audio_row.addWidget(value);bottom.addWidget(audio_group)
            self.volume_sliders[key]=slider;self.volume_labels[key]=value
        ed.addLayout(bottom)
        self.compose_layout.addWidget(self.editor)
        self.bind_melody_roll(self.roll)
        self.roll.viewChanged.connect(lambda:self.sync_views(self.roll))
        self.organize_workspace()
        self.chord_lane_height=max(self.chord_lane_height,self.chord_lane.minimum_tab_height())
        for lane in (self.chord_lane,self.roll.lane,self.harmony_window.roll.lane):
            self.register_chord_lane(lane)
        for navigator in (self.navigator,self.main_roll.navigator,self.harmony_window.roll.navigator):
            self.register_navigator(navigator)

    def bind_melody_roll(self,roll):
        self.register_navigator(roll.navigator)
        def audition_role():return 'instrument' if roll.melody_track else 'melody'
        roll.noteAdded.connect(lambda note:self.edit_notes(roll,[note],[]))
        roll.noteMoved.connect(lambda note:self.edit_notes(roll,[note],[]))
        roll.noteProperties.connect(lambda nid:self.edit_note(nid,roll))
        roll.noteDeleted.connect(lambda nid:self.edit_notes(roll,[],[nid]))
        roll.noteSelected.connect(lambda nid:self.note_selected(nid,roll))
        roll.notesBatch.connect(lambda added,deleted:self.edit_notes(roll,added,deleted))
        roll.notesResized.connect(lambda notes:self.edit_notes(roll,notes,[]))
        roll.commandRequested.connect(lambda command,tick:self.note_command(roll,command,tick))
        roll.chordRequested.connect(self.edit_chord);roll.deleteChord.connect(self.delete_chord)
        roll.harmonyRequested.connect(self.open_harmony);roll.chordMoved.connect(self.move_chord)
        roll.chordSelected.connect(self.select_chord)
        roll.selectionChanged.connect(self.selection_changed);roll.playheadChanged.connect(self.seek)
        roll.audition.connect(lambda pitches:self.transport.begin_audition(pitches,role=audition_role()))
        roll.auditionReleased.connect(lambda:self.transport.end_audition(role=audition_role()))
        roll.markerRequested.connect(self.edit_marker);roll.insertMeasureRequested.connect(self.insert_measure)
        roll.playRequested.connect(self.play_from);roll.contextRequested.connect(self.edit_context)
        roll.markerEditRequested.connect(self.edit_context)

    def build_menu(self):
        file=self.menuBar().addMenu(tr('文件'));edit=self.menuBar().addMenu(tr('编辑'))
        self.view_menu=self.visibility_button.menu();self.view_menu.setTitle(tr('视图'));self.menuBar().addMenu(self.view_menu);self.visibility_button.hide()
        def action(menu,text,slot,key=None):
            a=QAction(text,self);a.triggered.connect(slot)
            if key:
                from lingfeng.ui.keybindings import menu_shortcut
                menu_shortcut(a,self,key,popup=False)
            menu.addAction(a);return a
        action(file,tr('新建'),self.new,'new')
        action(file,tr('打开项目…'),self.open,'open')
        action(file,tr('恢复上次自动保存'),self.restore_recovery)
        file.addSeparator()
        action(file,tr('保存'),self.save,'save')
        action(file,tr('另存为…'),lambda:self.save(True),'save_as')
        file.addSeparator()
        import_menu=file.addMenu(tr('导入'))
        action(import_menu,tr('MIDI…'),self.import_midi)
        action(import_menu,tr('MusicXML…'),self.import_musicxml)
        action(import_menu,tr('ABC…'),self.import_abc)
        self.populate_export_menu(file.addMenu(tr('导出')))
        action(edit,tr('撤销'),self.undo,'undo');action(edit,tr('重做'),self.redo,'redo');edit.addSeparator();action(edit,tr('剪切选区'),self.cut_selection,'cut_selection');action(edit,tr('复制选区'),self.copy_selection,'copy_selection');action(edit,tr('粘贴到选区起点'),self.paste_selection,'paste_selection')
        edit.addSeparator()
        action(edit,tr('作品信息…'),self.project_info)
        self.lyrics_action=action(edit,tr('歌词编辑器…'),self.batch_lyrics);self.lyrics_action.setVisible(self.workspace=='score')
        edit.addSeparator()
        self.settings_action=action(edit,tr('设置…'),lambda:self.open_settings())
        tools=self.menuBar().addMenu(tr('工具'))
        action(tools,tr('和弦进行预览…'),self.preview_progressions)
        progressions_action=action(tools,tr('管理和弦进行…'),lambda:self.progression_settings())
        tools.addSeparator()
        action(tools,tr('管理和弦…'),lambda:self.chord_library('chords'))
        action(tools,tr('管理和弦节奏型…'),lambda:self.chord_library('rhythms'))
        action(tools,tr('管理鼓型…'),self.drum_pattern_library)
        settings=self.settings_menu=QMenu(tr('设置'),edit)
        audio=settings.addMenu(tr('音源与输入'))
        action(audio,tr('音源与音色…'),self.sound_settings)
        action(audio,tr('MIDI 键盘输入…'),self.midi_input_settings)
        from lingfeng.music.quantization import GRID_DENOMINATORS
        triplets=audio.addMenu(tr('MIDI 导入时识别的三连音'))
        for denominator in GRID_DENOMINATORS:
            item=triplets.addAction(f'1/{denominator}')
            item.setCheckable(True)
            item.setChecked(denominator in self.midi_import_triplets)
            item.toggled.connect(lambda enabled,d=denominator:self.set_import_triplet(d,enabled))
        playback=settings.addMenu(tr('播放与音符'))
        action(playback,tr('音符与力度…'),self.velocity_preferences)
        self.repeat_project_action=playback.addAction(tr('播放到曲末后从第一小节继续'))
        self.repeat_project_action.setCheckable(True)
        self.repeat_project_action.setChecked(self.repeat_project)
        self.repeat_project_action.toggled.connect(self.change_repeat_project)
        chords=settings.addMenu(tr('和弦'))
        action(chords,tr('和弦性质…'),self.chord_preferences)
        action(chords,tr('和弦识别音域…'),self.chord_scan_preferences)
        action(chords,tr('和弦音级快捷键…'),self.chord_degree_shortcuts)
        chords.addAction(progressions_action)
        from lingfeng.platform.chord_preferences import include_instrument_in_recognition
        self.instrument_recognition_action=chords.addAction(tr('和弦识别包含旋律 2'))
        self.instrument_recognition_action.setCheckable(True)
        self.instrument_recognition_action.setChecked(include_instrument_in_recognition())
        self.instrument_recognition_action.toggled.connect(self.change_instrument_recognition)
        rhythm=settings.addMenu(tr('节奏'))
        action(rhythm,tr('节奏块缩略图鼓件'),self.edit_thumbnail_pieces)
        self.follow_drum_thumbnail_action=rhythm.addAction(tr('播放跟随节奏块缩略图'))
        self.follow_drum_thumbnail_action.setCheckable(True)
        self.follow_drum_thumbnail_action.setChecked(self.follow_drum_thumbnail)
        self.follow_drum_thumbnail_action.setToolTip(tr('开启时，工程播放和节奏块试听只播放缩略图勾选的鼓件。'))
        self.follow_drum_thumbnail_action.toggled.connect(self.change_thumbnail_follow)
        beat_lines=rhythm.addMenu(tr('拍线绘制'))
        line_group=QActionGroup(beat_lines)
        self.beat_line_actions={}
        for key,label in [('grouped','按节拍分组'),('units','按拍号分母'),('off','隐藏拍线')]:
            item=beat_lines.addAction(tr(label))
            item.setCheckable(True);line_group.addAction(item)
            item.setChecked(self.project.notation.get('beat_lines','grouped')==key)
            item.triggered.connect(lambda checked,k=key:self.set_notation('beat_lines',k))
            self.beat_line_actions[key]=item
        editing=settings.addMenu(tr('编辑与导航'))
        from lingfeng.ui.settings_dialog import wheel_speed_control, navigator_height_control
        wheel_action=action(editing,tr('卷帘滚轮速度…'),self.choose_roll_wheel_speed)
        wheel_action.settings_control_factory=lambda parent:wheel_speed_control(self,parent)
        action(editing,tr('右键菜单…'),self.context_menu_preferences)
        action(editing,tr('快捷键设置…'),self.keybinding_settings)
        languages=settings.addMenu(tr('语言 / Language'));language_group=QActionGroup(languages);language_group.setExclusive(True)
        for label,code in [(tr('简体中文'),'zh'),('English','en')]:
            item=action(languages,label,lambda checked=False,c=code:self.change_language(c));item.setCheckable(True);item.setChecked(code==self.language);language_group.addAction(item)

        view=self.view_menu
        separator=view.addSeparator()
        cycle=action(view,tr('在已打开的卷帘间切换'),lambda:self.cycle_open_roll(self.active_roll()),'cycle_roll')
        display_separator=view.addSeparator()
        arrangement=view.addMenu(tr('轨道与导航'))
        roll_display=view.addMenu(tr('卷帘显示'))
        themes=view.addMenu(tr('外观'))
        self.view_preference_actions=[separator,cycle,display_separator,arrangement.menuAction(),roll_display.menuAction(),themes.menuAction()]
        for key in ('chords','drums'):arrangement.addAction(self.visibility_actions[key])
        arrangement.addSeparator()
        action(arrangement,tr('和弦／节奏轨高度…'),self.choose_chord_lane_height)
        from lingfeng.ui.guide_dialog import ThumbnailPiecesMenu
        self.thumbnail_menu=ThumbnailPiecesMenu(tr('节奏块缩略图鼓件'),arrangement)
        arrangement.addMenu(self.thumbnail_menu)
        self.thumbnail_menu.aboutToShow.connect(self.populate_thumbnail_menu)
        from lingfeng.ui.guide_dialog import RhythmGuideMenu
        guides=roll_display.addMenu(tr('轨道高亮'))
        self.chord_highlight_action=guides.addAction(tr('启用和弦高亮'))
        self.chord_highlight_action.setCheckable(True)
        self.chord_highlight_action.setChecked(self.chord_highlight_enabled)
        self.chord_highlight_action.toggled.connect(self.change_chord_highlight)
        self.rhythm_highlight_action=guides.addAction(tr('启用节奏高亮'))
        self.rhythm_highlight_action.setCheckable(True)
        self.rhythm_highlight_action.setChecked(self.rhythm_guides['enabled'])
        self.rhythm_highlight_action.toggled.connect(lambda checked:self.change_rhythm_guide('enabled',checked))
        group=QActionGroup(guides)
        self.highlight_policy_actions={}
        guides.addSeparator()
        for key,label in [('always','始终显示已启用的高亮'),('follow','高亮跟随当前和弦轨或节奏轨')]:
            item=guides.addAction(tr(label));item.setCheckable(True);group.addAction(item)
            item.setChecked(self.highlight_policy==key)
            item.triggered.connect(lambda checked=False,k=key:self.change_highlight_policy(k))
            self.highlight_policy_actions[key]=item
        self.rhythm_guide_menu=RhythmGuideMenu(tr('节奏组提示'),guides)
        guides.addMenu(self.rhythm_guide_menu)
        self.populate_rhythm_guide_menu()
        drum_display=roll_display.addMenu(tr('节奏卷帘'))
        labels=drum_display.addMenu(tr('鼓点标签'))
        label_group=QActionGroup(labels)
        self.drum_label_actions={}
        for key,title in [('off','隐藏音符注释'),('name','鼓件名称'),('velocity','力度值')]:
            item=labels.addAction(tr(title))
            item.setCheckable(True)
            label_group.addAction(item)
            item.setChecked(self.drum_note_label==key)
            item.triggered.connect(lambda checked=False,k=key:self.change_drum_display(label=k))
            self.drum_label_actions[key]=item
        self.drum_velocity_action=drum_display.addAction(tr('显示力度窗格'))
        self.drum_velocity_action.setCheckable(True)
        self.drum_velocity_action.setChecked(self.drum_velocity_visible)
        self.drum_velocity_action.toggled.connect(lambda visible:self.change_drum_display(velocity=visible))
        self.drum_pitch_action=drum_display.addAction(tr('显示鼓件 MIDI 音高'))
        self.drum_pitch_action.setCheckable(True)
        self.drum_pitch_action.setChecked(self.drum_show_pitch)
        self.drum_pitch_action.toggled.connect(lambda visible:self.change_drum_display(pitch=visible))
        navigator=arrangement.addMenu(tr('导航器'));navigator.setToolTipsVisible(True)
        self.navigator_track_actions={}
        for key,label in [('vocal','人声'),('instrument','乐器'),('chords','和弦')]:
            item=navigator.addAction(tr(label));item.setCheckable(True);item.setChecked(key in self.navigator_tracks)
            item.setToolTip(tr('勾选导航器显示的轨道；空轨自动隐藏。'))
            item.toggled.connect(lambda checked,k=key:self.set_navigator_track(k,checked))
            self.navigator_track_actions[key]=item
        navigator.addSeparator()
        self.navigator_auto_height_action=navigator.addAction(tr('按轨道数量自动调整高度'))
        self.navigator_auto_height_action.setCheckable(True);self.navigator_auto_height_action.setChecked(self.navigator_height is None)
        self.navigator_auto_height_action.toggled.connect(self.change_navigator_auto_height)
        navigator_height_action=action(navigator,tr('导航器高度…'),self.choose_navigator_height)
        navigator_height_action.settings_control_factory=lambda parent:navigator_height_control(self,parent)
        from lingfeng.ui.navigator_settings import add_navigator_settings
        add_navigator_settings(self,settings,navigator,navigator_height_action)
        group=QActionGroup(themes);group.setExclusive(True);self.theme_actions={}
        for label,code in [(tr('浅色'),'light'),(tr('深色'),'dark')]:
            item=action(themes,label,lambda checked=False,c=code:self.set_theme(c,True));item.setCheckable(True);group.addAction(item);self.theme_actions[code]=item
        import lingfeng.ui.theme as theme
        action(themes,tr('自定义色彩方案'),self.color_settings)
        self.note_degrees_action=roll_display.addAction(tr('显示音符音级数字'));self.note_degrees_action.setCheckable(True);self.note_degrees_action.setChecked(theme.SHOW_NOTE_DEGREES)
        self.note_degrees_action.setToolTip(tr('全局显示或隐藏旋律、和弦卷帘音符上的 1–7 及变化音记号；不改变谱面或 MIDI。'))
        self.note_degrees_action.toggled.connect(self.change_note_degrees)
        from lingfeng.platform.chord_preferences import relative_major_enabled
        self.relative_major_action=roll_display.addAction(tr('按关系大调显示音级与和弦'))
        self.relative_major_action.setToolTip(tr('在 A 小调中，A 标为 6，Am 标为 vi。卷帘按小节的实际调式染色，小节栏显示实际主音和调式。'))
        self.relative_major_action.setCheckable(True)
        self.relative_major_action.setChecked(relative_major_enabled())
        self.relative_major_action.toggled.connect(self.change_relative_major)
        editing.addAction(self.relative_major_action)
        themes.addSeparator()
        self.information_action=themes.addAction(tr('显示底部信息提示'));self.information_action.setCheckable(True);self.information_action.setChecked(self.show_information);self.information_action.toggled.connect(self.change_information)
        ruler=arrangement.addMenu(tr('和弦轨辅助时间尺'));group=QActionGroup(self);group.setExclusive(True);self.chord_ruler_actions={}
        for title,value in [('关闭',0),('1/4 拍',.25),('1/2 拍',.5),('1 拍',1),('2 拍',2),('1 小节','bar')]:
            item=ruler.addAction(tr(title));item.setCheckable(True);item.setChecked(value==self.chord_ruler_scale);group.addAction(item);self.chord_ruler_actions[value]=item
            item.triggered.connect(lambda checked=False,v=value:self.change_chord_ruler(v))
        ruler.setToolTipsVisible(True)
        for item in ruler.actions():item.setToolTip(tr('仅显示上下对称刻度；吸附仍使用当前窗口的主时间轴格点。'))
        coloring=roll_display.addMenu(tr('卷帘染色'));self.coloring_actions={}
        for role,title,match in [('melody','旋律卷帘','按和弦音染色'),('harmony','和弦卷帘','按旋律音染色')]:
            sub=coloring.addMenu(tr(title))
            for key,label in [('match',match),('scale','按调内音染色')]:
                item=sub.addAction(tr(label));item.setCheckable(True);item.setChecked(theme.ROLL_COLORING[role][key]);self.coloring_actions[role,key]=item
                item.toggled.connect(lambda value,r=role,k=key:self.change_coloring(r,k,value))
            if role=='harmony':
                sources=sub.addMenu(tr('背景颜色提示'))
                source_group=QActionGroup(sources);source_group.setExclusive(True)
                for label,source in [('仅人声旋律','vocal'),('仅乐器旋律','instrument'),('人声与乐器旋律','both')]:
                    item=sources.addAction(tr(label));item.setCheckable(True);source_group.addAction(item)
                    item.setChecked(theme.ROLL_COLORING[role]['background_source']==source)
                    self.coloring_actions[role,source]=item
                    item.triggered.connect(lambda checked,s=source:self.change_coloring('harmony','background_source',s))
        accidentals=roll_display.addMenu(tr('卷帘升降号偏好'));accidental_group=QActionGroup(self);accidental_group.setExclusive(True)
        for title,value in [('升号 #','sharp'),('降号 b','flat')]:
            item=accidentals.addAction(tr(title));item.setCheckable(True);item.setChecked(theme.ACCIDENTAL_PREFERENCE==value);accidental_group.addAction(item)
            item.triggered.connect(lambda checked=False,v=value:self.change_accidentals(v))
        help_menu=self.menuBar().addMenu(tr('帮助'));action(help_menu,tr('操作说明'),self.help)
        action(help_menu,tr('节奏轨使用指南'),lambda:HelpDialog(self,topic='节奏块与独立卷帘').exec())
        action(help_menu,tr('载入演示练习'),self.load_demo)
        help_menu.addSeparator()
        action(help_menu,tr('关于伶风'),lambda:HelpDialog(self,about=True).exec())
        bar=self.menuBar();bar.setSizePolicy(QSizePolicy.Policy.Maximum,QSizePolicy.Policy.Preferred);self.title_bar=TitleBar(self,bar);self.setMenuWidget(self.title_bar)

    def load_audio_router(self,settings):
        from lingfeng.ui.audio_loading import AudioLoadingDialog
        return AudioLoadingDialog.open_router(settings,self)

    def status_message(self,text):
        self.statusBar().showMessage(text,18000)

    def shared_footers(self):
        footers=(self.audio_footer,self.melody_volume,self.harmony_window.volume_controls,self.score_footer,
                 *(pane.volume_controls for pane in self.melody_floats.values()))
        return (*footers,self.drum_window.volume_controls) if self.drum_window else footers

    def change_information(self,visible):
        self.show_information=bool(visible)
        for footer in self.shared_footers():footer.set_status(self.statusBar().currentMessage())
        self.save_preferences()

    def populate_rhythm_guide_menu(self):
        menu=self.rhythm_guide_menu
        menu.clear()
        self.rhythm_guide_actions={}
        master=menu.addAction(tr('显示节奏组提示'))
        master.setCheckable(True)
        master.setChecked(self.rhythm_guides['enabled'])
        master.toggled.connect(lambda checked:self.change_rhythm_guide('enabled',checked))
        self.rhythm_guide_actions['enabled']=master
        menu.addAction(tr('设置提示线…'),self.edit_rhythm_guides)
        if self.rhythm_guides['items']:menu.addSeparator()
        for row in self.rhythm_guides['items']:
            key=row['piece']
            item=menu.addAction(tr(GUIDE_PIECES[key]))
            item.setCheckable(True)
            item.setChecked(row['enabled'])
            item.setProperty('guideColor',row['color'])
            item.setEnabled(self.rhythm_guides['enabled'])
            item.toggled.connect(lambda checked,k=key:self.change_rhythm_guide(k,checked))
            self.rhythm_guide_actions[key]=item

    def edit_rhythm_guides(self):
        from lingfeng.ui.guide_dialog import RhythmGuideDialog
        dialog=RhythmGuideDialog(self.rhythm_guides,self)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            self.rhythm_guides=guide_preferences(dialog.value())
            self.populate_rhythm_guide_menu()
            self.refresh_rhythm_guides()

    def change_rhythm_guide(self,key,visible):
        if key=='enabled':
            self.rhythm_guides['enabled']=visible
            for action in (self.rhythm_highlight_action,self.rhythm_guide_actions['enabled']):
                with QSignalBlocker(action):action.setChecked(visible)
            for row in self.rhythm_guides['items']:
                self.rhythm_guide_actions[row['piece']].setEnabled(visible)
        else:
            for row in self.rhythm_guides['items']:
                if row['piece']==key:row['enabled']=visible
        self.refresh_rhythm_guides()

    def refresh_rhythm_guides(self):
        with QSignalBlocker(self.rhythm_highlight_action):
            self.rhythm_highlight_action.setChecked(self.rhythm_guides['enabled'])
        self.refresh_track_highlights()
        for roll in self.editing_rolls():
            roll.paint_revision+=1
            roll.viewport().update()
        self.save_preferences()

    def highlight_track_for_roll(self,roll):
        if roll is not self.main_roll and (self.workspace=='score' or self.roll_pane(roll).isFloating()):
            return getattr(roll,'active_track',None)
        return self.chord_lane.active_track

    def refresh_track_highlights(self):
        if not getattr(self,'workspace_ready',False):return
        for roll in self.editing_rolls():
            active=self.highlight_track_for_roll(roll) if self.highlight_policy=='follow' else None
            always=self.highlight_policy=='always'
            chord=self.chord_highlight_enabled and (always or active=='chords')
            rhythm=self.rhythm_guides['enabled'] and (always or active=='drums')
            if (getattr(roll,'show_chord_highlight',None),getattr(roll,'show_rhythm_highlight',None))!=(chord,rhythm):
                roll.show_chord_highlight=chord;roll.show_rhythm_highlight=rhythm
                roll.paint_revision+=1;roll.viewport().update()

    def change_chord_highlight(self,enabled):
        self.chord_highlight_enabled=enabled
        self.refresh_track_highlights();self.save_preferences()

    def change_highlight_policy(self,policy):
        self.highlight_policy=policy
        self.refresh_track_highlights();self.save_preferences()

    def populate_thumbnail_menu(self):
        from lingfeng.ui.drum_roll import kit_name
        menu=self.thumbnail_menu;menu.clear()
        pitches=self.drum_lane.thumbnails().visible_pitches(set())
        if not pitches:
            menu.addAction(tr('当前工程没有鼓点')).setEnabled(False)
            return
        for pitch in pitches:
            action=menu.addAction(kit_name(pitch))
            action.setData(pitch);action.setCheckable(True)
            action.setChecked(pitch not in self.thumbnail_hidden_pitches)
            action.toggled.connect(lambda shown,p=pitch:self.change_thumbnail_piece(p,shown))

    def change_thumbnail_piece(self,pitch,shown):
        hidden=self.thumbnail_hidden_pitches
        self.set_thumbnail_hidden_pitches(hidden-{pitch} if shown else hidden|{pitch})

    def edit_thumbnail_pieces(self):
        from lingfeng.ui.guide_dialog import ThumbnailPiecesDialog
        dialog=ThumbnailPiecesDialog(self)
        self.edit_setting(dialog,lambda:self.set_thumbnail_hidden_pitches(dialog.hidden_pitches()))

    def set_thumbnail_hidden_pitches(self,hidden):
        self.thumbnail_hidden_pitches=hidden
        self.thumbnailPiecesChanged.emit()
        self.sync_thumbnail_playback()
        self.save_preferences()

    def change_thumbnail_follow(self,enabled):
        self.follow_drum_thumbnail=enabled
        self.sync_thumbnail_playback()
        self.save_preferences()

    def sync_thumbnail_playback(self):
        hidden=frozenset(self.thumbnail_hidden_pitches) if self.follow_drum_thumbnail else frozenset()
        if self.transport.hidden_drum_pitches==hidden:return
        self.transport.hidden_drum_pitches=hidden
        self.transport.revise(self.project)
        if self.drum_window:
            self.drum_window.transport.hidden_drum_pitches=hidden
            if self.drum_window.transport.playing:self.drum_window.sync_cycle_preview()

    def change_chord_ruler(self,value):
        self.chord_ruler_scale=value
        for scale,action in self.chord_ruler_actions.items():action.setChecked(scale==value)
        for lane in self._chord_height_lanes:lane.aux_ruler_scale=value;lane.update()
        self.save_preferences()

    def register_chord_lane(self,lane):
        if lane in self._chord_height_lanes:return
        self._chord_height_lanes.append(lane)
        lane.aux_ruler_scale=self.chord_ruler_scale
        lane.set_chord_height(self.chord_lane_height)
        lane.chordHeightChanged.connect(self.set_chord_lane_height)

    def set_chord_lane_height(self,height):
        self.chord_lane_height=max(self.chord_lane.minimum_tab_height(),minimum_chord_lane_height(),
                                   min(CHORD_LANE_MAX_HEIGHT,height))
        for lane in self._chord_height_lanes:lane.set_chord_height(self.chord_lane_height)
        self.save_preferences()

    def choose_chord_lane_height(self):
        height,accepted=QInputDialog.getInt(
            self,tr('和弦／节奏轨高度'),tr('高度（像素）'),self.chord_lane_height,
            max(self.chord_lane.minimum_tab_height(),minimum_chord_lane_height()),CHORD_LANE_MAX_HEIGHT)
        if accepted:self.set_chord_lane_height(height)

    def register_navigator(self,navigator):
        if navigator in self._navigators:return
        self._navigators.append(navigator)
        navigator.set_visible_tracks(self.navigator_tracks)
        navigator.set_appearance(self.navigator_layout,self.navigator_colors)
        navigator.set_navigator_height(self.navigator_height)
        navigator.navigatorHeightChanged.connect(self.set_navigator_height)

    def set_navigator_appearance(self,layout,colors):
        self.navigator_layout='stacked' if layout=='stacked' else 'pitch'
        self.navigator_colors=navigator_colors(colors)
        for navigator in self._navigators:
            navigator.set_appearance(self.navigator_layout,self.navigator_colors)
        self.save_preferences()

    def set_import_triplet(self,denominator,enabled):
        sizes=set(self.midi_import_triplets)
        if enabled:sizes.add(denominator)
        else:sizes.discard(denominator)
        self.midi_import_triplets=tuple(sorted(sizes))
        self.save_preferences()

    def set_navigator_track(self,key,visible):
        if key not in ('vocal','instrument','chords'):return
        tracks=set(self.navigator_tracks)
        if visible:tracks.add(key)
        else:tracks.discard(key)
        self.navigator_tracks=[track for track in ('vocal','instrument','chords') if track in tracks]
        for navigator in self._navigators:navigator.set_visible_tracks(self.navigator_tracks)
        for track,action in self.navigator_track_actions.items():
            blocked=action.blockSignals(True);action.setChecked(track in tracks);action.blockSignals(blocked)
        self.save_preferences()

    def set_navigator_height(self,height):
        self.navigator_height=None if height is None else max(NAVIGATOR_MIN_HEIGHT,min(NAVIGATOR_MAX_HEIGHT,int(height)))
        for navigator in self._navigators:navigator.set_navigator_height(self.navigator_height)
        if hasattr(self,'navigator_auto_height_action'):
            action=self.navigator_auto_height_action;blocked=action.blockSignals(True)
            action.setChecked(self.navigator_height is None);action.blockSignals(blocked)
        self.save_preferences()

    def change_navigator_auto_height(self,enabled):
        self.set_navigator_height(None if enabled else self.navigator.height())

    def choose_navigator_height(self):
        height,accepted=QInputDialog.getInt(
            self,tr('导航器高度'),tr('导航器高度（像素）'),self.navigator.preferred_height(),
            NAVIGATOR_MIN_HEIGHT,NAVIGATOR_MAX_HEIGHT)
        if accepted:self.set_navigator_height(height)

    def choose_roll_wheel_speed(self):
        speed,accepted=QInputDialog.getDouble(
            self,tr('卷帘滚轮速度'),tr('纵向滚动倍率（默认 2 倍）'),self.roll_wheel_speed,
            WHEEL_SCROLL_MIN,WHEEL_SCROLL_MAX,2,step=0.25,
        )
        if accepted:self.set_roll_wheel_speed(speed)

    def set_roll_wheel_speed(self,speed):
        self.roll_wheel_speed=speed
        for roll in self.editing_rolls():roll.verticalScrollBar().wheel_speed=speed
        if self.drum_window:self.drum_window.grid.verticalScrollBar().wheel_speed=speed
        self.save_preferences()

    def mutate(self,label,operation,keep_playing=True,recording=False,source=None,preserve_chord_move=False,score_spellings=False):
        location=self.history_location(source)
        if score_spellings:location['score_spellings']=True
        self.commit_volume()
        if not keep_playing:self.stop(preserve_auditions=True)
        before=HistoryState(self.project.to_dict(),location,self.undo_history[-1] if self.undo_history else None);trial=Project.from_dict(before)
        try:
            operation(trial);trial.fill_chord_gaps();trial.rescan_changed_harmony(before);trial.validate()
            self.normalize_score_style(trial)
        except (ValueError,TypeError,KeyError) as exc:
            QMessageBox.warning(self,label,tr(str(exc)));return False
        session=getattr(self,'chord_move_session',None)
        if session and not preserve_chord_move:
            selected=lambda p:[c for c in p.chords if c.id in session.ids]
            if trial.measures!=self.project.measures or selected(trial)!=selected(self.project):self.clear_chord_move_session()
        self.undo_history.append(before);self.undo_history=self.undo_history[-100:];self.redo_history.clear()
        playing=self.transport.playing;tick=self.transport.position() if playing else self.playhead
        self.project=trial;self.dirty=True
        if recording:self.transport.refresh_recording(trial)
        elif playing:self.transport.revise(trial)
        self.refresh(score_spellings=score_spellings)
        if playing and not self.transport.playing:self.resume_edited_playback(tick)
        self.status_message(label);return True

    def resume_edited_playback(self,tick):
        tick=max(0,min(int(tick),self.project.end-1))
        self.start_project_playback(tick)
        self.transport_active=True;self.show_cursor(tick);self.update_transport_buttons()

    def refresh(self,score_spellings=False):
        self._rhythm_guide_cache=None
        if self.normalize_score_style():self.dirty=True
        self.loading=True
        self.subtitle.setText(self.project.title+(tr('  ·  未保存') if self.dirty else tr('  ·  本地项目')))
        self.setWindowTitle(f"{self.project.title}{' *' if self.dirty else ''} — {'Lingfeng' if self.language=='en' else '伶风'}")
        self.tempo_control.sync(self.project)
        for key,slider in self.volume_sliders.items():
            volume=self.project.volume_for(key)
            slider.setValue(volume);self.volume_labels[key].setText(str(volume))
        try:self.update_audio()
        except RuntimeError as exc:self.status_message(tr(str(exc)))
        if getattr(self,'workspace_ready',False):self.main_roll.set_project(self.project)
        self.roll.set_project(self.project)
        for pane in self.melody_floats.values():pane.roll.set_project(self.project)
        self.refresh_melody_tabs()
        for footer in self.shared_footers():footer.sync()
        if self.workspace=='score':self.score_view.canvas.sync_presentation(self.project,score_spellings)
        for key,check in self.score_tracks.items():check.setChecked(self.project.notation.get(key,True))
        self.score_style.setCurrentIndex(self.score_style.findData(self.project.notation['style']));self.perline.setCurrentIndex(self.perline.findData(self.project.notation['per_line']))
        self.update_score_style_options()
        self.beat_line_actions[self.project.notation.get('beat_lines','grouped')].setChecked(True)
        self.rowgap.setValue(self.project.notation['row_gap']);self.system_gap.setValue(self.project.notation.get('system_gap',12));self.circle.setChecked(self.project.notation['circles']);self.chromatic.setChecked(self.project.notation['color']);self.showlyrics.setChecked(self.project.notation['lyrics']);self.scale_lines.setChecked(self.project.notation.get('show_scale_lines',False));self.note_font.setValue(self.project.notation.get('font_size',15))
        self.compose_button.setChecked(self.workspace=='compose');self.score_button.setChecked(self.workspace=='score')
        self.rowgap.setEnabled(self.project.notation['style']!='traditional');self.rowgap.setToolTip(tr('控制立体与紧凑简谱的音高行距离；传统简谱不按音高分行。'))
        self.loading=False;self.selection_changed(self.roll.selection)
        if self.harmony_window:
            self.harmony_window.refresh()
            for roll in self.editing_rolls():
                roll.overview_harmony=self.harmony_window.roll.notes
        if self.loop_range and self.loop_range[1]>self.project.end:
            self.loop_range=(self.loop_range[0],self.project.end) if self.loop_range[0]<self.project.end else None
            self.sync_loop_range();self.change_loop(self.loop.isChecked())
        if getattr(self,'workspace_ready',False):
            self.logic_panel.refresh();self.refresh_lyric_titles()
            for panel in self.lyric_panels.values():panel.refresh()
            self.annotation_panel.refresh();self.sync_views(self.roll);self.update_shared_views();self.update_transport_buttons()

    def switch_workspace(self,workspace,refresh_score=True):
        if workspace=='score' and not self.score_entry_allowed():return False
        if workspace==self.workspace:return True
        self.switching_workspace=True
        if workspace=='score':
            if self.project.notation.get('font_layout_version')!=45:self.prepare_score_font()
            self.prepare_recommended_score_font()
            self.compose_float_state=(self.melody_window.isFloating(),self.harmony_window.isFloating())
            self.compose_view_state={key:self.visibility_actions[key].isChecked() for key in ('melody','harmony','chords','drums')}
            self.compose_float_open=(self.melody_window.floating_visible,self.harmony_window.floating_visible)
            self.melody_window.setFloating(False);self.harmony_window.setFloating(False)
        self.workspace=workspace;self.score_view.canvas.suspended=workspace!='score'
        self.stack.setCurrentWidget(self.compose if workspace=='compose' else self.score_page)
        if workspace=='score':
            if refresh_score:self.score_view.canvas.rebuild(self.project)
            else:self.score_view.canvas.sync_presentation(self.project)
        if workspace=='score':self.sync_score_font();self.show_cursor(self.playhead)
        self.lyrics_action.setVisible(workspace=='score')
        self.compose_button.setChecked(workspace=='compose');self.score_button.setChecked(workspace=='score')
        if workspace=='compose':
            self.melody_window.setFloating(self.compose_float_state[0]);self.harmony_window.setFloating(self.compose_float_state[1])
            for pane,visible in zip((self.melody_window,self.harmony_window),getattr(self,'compose_float_open',(True,True))):pane.floating_visible=visible
            for key,value in getattr(self,'compose_view_state',{}).items():
                action=self.visibility_actions[key];blocked=action.blockSignals(True);action.setChecked(value);action.blockSignals(blocked)
        self.switching_workspace=False
        self.mount_panels();self.roll.update_ranges();self.harmony_window.roll.update_ranges()
        if workspace=='score':self.status_message(tr('谱面：拖动框选 · Ctrl 增选 · Shift 连续选择 · 右键打开对应卷帘。'))
        else:self.status_message(tr('Smart：空白拖动框选 · Draw：单击写入或删除，拖动编辑 · 右键复制变换'))
        return True

    def normalize_score_style(self,project=None):
        """Keep polyphonic music usable while retiring an incompatible style."""
        project=self.project if project is None else project
        if project.notation['style']=='traditional' and melody_overlap(project):
            project.notation['style']='spatial'
            return True
        return False

    def update_score_style_options(self):
        traditional=self.score_style.model().item(self.score_style.findData('traditional'))
        traditional.setEnabled(True)
        traditional.setToolTip(tr('选择传统简谱时检查已勾选的旋律轨道；未勾选的轨道不参与检查。'))
        conflicts=traditional_conflicts(self.project,{'show_melody':True,'show_instrument':True}) if self.project.notation['style']=='traditional' else {}
        for track,key in enumerate(('show_melody','show_instrument')):
            check=self.score_tracks[key];check.setEnabled(track not in conflicts)
            check.setToolTip(tr('此轨道含多声部，传统简谱下不能勾选；请先修正音符或切换到立体简谱。') if track in conflicts else '')

    def score_entry_allowed(self,project=None,conflicts=None):
        # Preserve the entry hook; polyphony only restricts traditional notation.
        project=self.project if project is None else project
        if self.normalize_score_style(project) and project is self.project:
            self.dirty=True;self.refresh()
        if project is self.project:self.update_score_style_options()
        return True

    def change_score_zoom(self):
        if not hasattr(self,'score_view'):return
        choice=self.score_zoom.currentData()
        if choice in ('width','page'):self.score_view.fit_zoom(choice)
        elif isinstance(choice,(int,float)):self.score_view.set_zoom(choice)

    def sync_score_font(self):
        canvas=self.score_view.canvas
        if self.workspace!='score' or canvas.layout is None:return
        limit=canvas.layout.font_limit;value=self.project.notation.get('font_size',15)
        blocked=self.note_font.blockSignals(True)
        try:
            self.note_font.setMaximum(FONT_SIZE_MAX);self.note_font.setSingleStep(1 if value>=1 else .01 if value>=.01 else .0001)
            self.note_font.setValue(value)
        finally:self.note_font.blockSignals(blocked)
        self.font_limit_label.setText(tr('建议上限 {0}',f'{limit:g}'))
        tip=tr('当前排版推荐字号为 {0}；可手动修改。传统简谱按非强制行计算推荐字号，强制合行按完整符号预算绑定字号比例。',f'{canvas.layout.recommended_font_size:g}')
        self.note_font.setToolTip(tip);self.font_limit_label.setToolTip(tip)

    def sync_score_zoom(self,scale,mode):
        combo=self.score_zoom;blocked=combo.blockSignals(True)
        try:
            index=combo.findData(mode if mode!='manual' else scale)
            if index<0:
                index=combo.findData('custom')
                if index<0:combo.addItem('', 'custom');index=combo.count()-1
                combo.setItemText(index,f'{scale*100:.0f}%')
            combo.setCurrentIndex(index)
        finally:combo.blockSignals(blocked)

    def locate_score_measure(self,bar,roll):
        if self.workspace!='score' or self.score_panel_state['harmony' if roll is self.harmony_window.roll else 'melody']['floating'] or not roll.isVisible():return
        if not self.score_view.locate_bar(bar):
            self.status_message(tr('该小节尚未生成谱面；重新切入制谱模式后更新。'))

    def score_font_project(self,project):
        if self.workspace!='score' or self.score_view.canvas.layout is None:return project
        if (project.notation['style']=='traditional' and not melody_overlap(project)
                and melody_overlap(self.score_view.canvas.project,project.notation)):
            # Selecting traditional notation replaces this incompatible snapshot;
            # font advice must use the same repaired music as the new layout.
            return project
        snapshot=copy.deepcopy(self.score_view.canvas.project)
        if snapshot.starts==project.starts:
            snapshot.notation=copy.deepcopy(project.notation)
            for before,after in zip(snapshot.measures,project.measures):before.break_after=after.break_after
        else:
            for key in ('style','per_line','font_size','row_gap','circles','color','lyrics',*self.score_tracks):snapshot.notation[key]=project.notation.get(key,True)
        return snapshot

    def apply_recommended_score_font(self,project):
        if project.notation['style']=='traditional':
            project.notation['font_size']=ScoreLayout(self.score_font_project(project)).recommended_font_size
            project.notation['font_layout_version']=45

    def prepare_recommended_score_font(self):
        """Fit new traditional row content, retaining deliberate manual overrides."""
        if self.project.notation['style']!='traditional':return
        current=ScoreLayout(self.project);previous=self.score_view.canvas.layout
        budget=lambda layout:tuple((tuple(row.bars),row.unit_count,row.font_ratio) for row in layout.systems)
        changed=previous is not None and (previous.project.notation['style']!='traditional' or budget(previous)!=budget(current))
        if changed or previous is None and current.font_size>current.recommended_font_size:
            value=current.recommended_font_size
            if self.project.notation['font_size']!=value:
                self.project.notation['font_size']=value;self.dirty=True;self.refresh()

    def begin_volume_drag(self):
        self.commit_volume()
        self.dragging_volume=True

    def end_volume_drag(self):
        self.dragging_volume=False
        self.commit_volume()

    def change_volume(self,key,value):
        if self.loading:return
        # Live CC7: moving a volume control does not stop the transport.
        if self.volume_before is None:self.volume_before=HistoryState(self.project.to_dict(),self.history_location(),self.undo_history[-1] if self.undo_history else None)
        if not self.dragging_volume:self.volume_timer.start()
        if key=='drums':self.project.drum_volume=value
        else:self.project.volumes[key]=value
        self.dirty=True;self.volume_labels[key].setText(str(value))
        self.subtitle.setText(self.project.title+tr('  ·  未保存'))
        try:self.update_audio()
        except RuntimeError as exc:self.status_message(tr(str(exc)))

    def commit_volume(self):
        if self.volume_before is not None:
            self.undo_history.append(self.volume_before);self.undo_history=self.undo_history[-100:];self.redo_history.clear();self.volume_before=None
        self.volume_timer.stop()

    def open_harmony(self,cid='',tick=None):
        chord=next((c for c in self.project.chords if c.id==cid),None)
        locate_requested=chord is not None or tick is not None
        tick=chord.start if chord else self.playhead if tick is None else tick
        if self.workspace=='score':
            self.show_score_panel('harmony')
        else:self.show_roll_in_place(self.harmony_window)
        pane=self.score_floats['harmony'] if self.workspace=='score' else self.harmony_window
        if pane.isFloating():
            if pane.isMinimized():pane.showNormal()
            pane.raise_();pane.activateWindow()
        roll=self.harmony_window.roll
        restoring=getattr(self,'restoring_layout',False)
        if chord:
            if restoring:self.harmony_window.select_chord(chord.id,False,False)
            else:self.chord_selection({chord.id},roll)
        self.sync_views(roll)
        if not locate_requested or restoring:roll.setFocus();return
        def locate():
            if chord and self.harmony_window.current_id!=chord.id:return
            roll.ensure_tick(tick);roll.center_pitch(self.harmony_window.initial_pitch());roll.setFocus();self.cancel_follow(roll)
        locate();QTimer.singleShot(0,self,locate)

    def select_chord(self,cid):
        if self.roll.selected_chord!=cid:
            self.roll.selected_chord=cid;self.roll.lane.update();self.chord_lane.update()
        if self.harmony_window and self.harmony_window.current_id!=cid and not (self.workspace=='compose' and self.harmony_window.isFloating()):
            self.harmony_window.select_chord(cid,False)

    def sync_views(self,source):
        if self.syncing_views or not getattr(self,'workspace_ready',False):return
        linked=self.rolls_linked();self.syncing_views=True
        try:
            target=self.harmony_window.roll if source is self.roll else self.roll
            old_range=(target.compact,target.pitch_range);target_center=target.pitch_at(target.ruler_height+max(1,target.viewport().height()-target.ruler_height)/2)
            tracks=(self.project.notes,self.project.instrument_notes,self.harmony_window.roll.notes)
            pitches={n.pitch for notes in tracks for n in notes} if linked and source.compact else None
            for roll in (self.roll,self.harmony_window.roll):roll.shared_pitches=pitches
            if linked:
                target.compact=source.compact;target.pitch_range=source.pitch_range;target.manual_pitch_range=source.manual_pitch_range
                if target.row_height!=source.row_height:target.set_row_height(source.row_height)
                for controls in (self.view_controls,self.harmony_window.view_controls):
                    controls.sync_range()
                    controls.height.blockSignals(True);controls.height.setValue(source.row_height);controls.height.blockSignals(False)
            source.update_ranges();target.update_ranges()
            if linked and (target.compact,target.pitch_range)!=old_range:
                pitches=sorted({n.pitch for n in target.notes})
                target.center_pitch(sum(target.pitch_range)/2 if target.pitch_range else pitches[len(pitches)//2] if pitches else target_center)
            target.refresh_timeline();source.refresh_timeline()
        finally:self.syncing_views=False
        self.update_shared_views()

    def change_chord_structure(self,chord):
        from lingfeng.music.note_operations import repartition_chord
        self.mutate(tr('已调整和弦结构范围'),lambda p:repartition_chord(p,chord.id,chord.start,chord.end))

    def move_chord(self,chord):
        self.mutate(tr('已移动／调整和弦区间，节奏型已更新'),lambda p:p.put_chord(chord))

    def edit_notes(self,roll,added,deleted,overwrite=True):
        # Every incoming note owns its time on its pitch: create, move, resize and paste.
        selected_ids=set()
        track=roll.melody_track
        def op(p):
            incoming=copy.deepcopy(added)
            if overwrite and roll.role=='melody':
                from lingfeng.engraving.lyrics import detach, edit_lyric_track
                edit_lyric_track(p,track,detach)
                for n in incoming:n.lyric=''
            if roll.role=='harmony':
                from lingfeng.music.note_operations import overwrite_note
                remove=set(deleted)|{n.id for n in incoming}
                notes=[n for n in p.harmony_notes() if n.id not in remove]
                for n in incoming:
                    notes=overwrite_note(n,notes) if overwrite else notes+[n]
                    selected_ids.add(n.id)
                p.set_harmony_notes(notes)
            else:
                ids=set(deleted)|{n.id for n in incoming}
                p.set_melody_notes(track,[n for n in p.melody_notes(track) if n.id not in ids])
                for n in incoming:p.add_note(n,overwrite=overwrite,track=track);selected_ids.add(n.id)
        success=self.mutate(tr('已编辑音符'),op,source=roll)
        if success and added:
            roll.selected_ids=roll.expand_note_selection(selected_ids);roll.selected_note=next(iter(roll.selected_ids),'');roll.refresh_note_selection()
            current=roll.note_index().by_id.get(added[0].id)
            if current:roll.remember_duration(current)
        return success

    def active_roll(self):
        focus=QApplication.focusWidget()
        if self.workspace=='compose':
            for pane in self.melody_floats.values():
                if pane.isFloating() and pane.isVisible() and (pane.isActiveWindow() or focus and pane.isAncestorOf(focus)):
                    return pane.roll
        surface=self.edit_surface(focus)
        if surface=='chords':return self.chord_lane.editor
        if surface=='melody':return self.roll
        if surface=='harmony':return self.harmony_window.roll
        if self.workspace=='score':return self.harmony_window.roll if self.current_score_panel()=='harmony' else self.roll
        if self.harmony_window and ((self.harmony_window.isFloating() and self.harmony_window.isActiveWindow()) or (focus and self.harmony_window.isAncestorOf(focus))):return self.harmony_window.roll
        if getattr(self,'last_main_surface',None)=='harmony' and not self.harmony_window.isFloating() and self.visibility_actions['harmony'].isChecked():return self.harmony_window.roll
        return self.roll

    def keybinding_settings(self):
        from lingfeng.ui.keybindings import KeyBindingsDialog
        dialog=KeyBindingsDialog(self.keybindings,self)
        def apply():
            self.keybindings=dialog.value();self.save_preferences();self.update_shortcuts();self.update_transport_buttons()
        self.edit_setting(dialog,apply)

    def update_shortcuts(self):
        from lingfeng.ui.keybindings import menu_shortcut
        if getattr(self,'drum_window',None):self.drum_window.update_shortcuts()
        for action in self.findChildren(QAction):
            command=action.property('shortcutCommand')
            if command:menu_shortcut(action,self,command,popup=bool(action.property('shortcutPopup')))

    def editor_key_command(self,command):
        roll=self.active_roll();chords=getattr(roll,'edit_target','notes')=='chords'
        if command in ('view_left','view_right'):
            bar=roll.horizontalScrollBar()
            bar.setValue(bar.value()+bar.singleStep()*(1 if command=='view_right' else -1));self.cancel_follow(roll);return
        if command=='grid_triplet':
            controls=self.roll_controls(roll)
            controls.grid.set_triplet(not controls.grid.triplet);return
        if command=='switch_input':self.switch_input_roll(roll);return
        if command=='cycle_roll':self.cycle_open_roll(roll);return
        if command=='toggle_tool':
            current=self.roll_controls(roll).tool
            command='draw' if current.currentData()=='smart' else 'smart'
        if command=='play':self.toggle_play();return
        if command=='replay':self.replay();return
        if command=='edit_chord':
            if chords and len(roll.selected_chords)==1:
                cid=next(iter(roll.selected_chords));self.edit_chord(cid,self.playhead)
            return
        if command=='beginning':self.return_to_start();return
        if command in ('smart','draw'):
            controls=self.roll_controls(roll)
            controls.tool.setCurrentIndex(controls.tool.findData(command));return
        if command in ('left','right'):
            selected=self.chord_selection_extents(roll) if chords else roll.selected_notes()
            if not selected:return
            start=max(0,min(self.project.end-1,min(n.start for n in selected)));a,b=roll.bucket(start)
            delta=((b if command=='right' else a if start>a else roll.bucket(max(0,a-1))[0])-start) if not chords else (b-a)*(1 if command=='right' else -1)
            if chords:self.chord_command('move:'+str(delta),set(roll.selected_chords),roll)
            else:
                notes=copy.deepcopy(selected)
                for n in notes:n.start+=delta
                if self.edit_notes(roll,notes,[]):
                    roll.ensure_selection_visible(dx=delta)
                    if len(notes)==1:roll.audition.emit([notes[0].pitch]);roll.auditionReleased.emit()
            return
        if chords:
            if command in ('up','down') and roll.selected_chords:
                if all(c.recognized and not c.recognition_disabled for c in self.project.chords if c.id in roll.selected_chords):self.chord_command('root_step:'+str(1 if command=='up' else -1),set(roll.selected_chords),roll)
                else:self.status_message(tr('更换根音要求所选和弦属性均可识别。'))
            elif command in ('scale_up','scale_down') and roll.selected_chords:
                from lingfeng.music.chord_operations import can_move_diatonic
                steps=1 if command in ('up','scale_up') else -1
                selected=[c for c in self.project.chords if c.id in roll.selected_chords]
                if can_move_diatonic(self.project,selected,steps):self.chord_command('diatonic:'+str(steps),set(roll.selected_chords),roll)
                else:self.status_message(tr('调内移动要求和弦属性可识别，且全部和弦音都在当前调式内。'))
            elif command in ('split','merge','delete') and roll.selected_chords:self.chord_command(command,set(roll.selected_chords),roll)
        elif command=='delete':
            if roll.selected_ids:self.edit_notes(roll,[],list(roll.selected_ids))
        else:self.note_command(roll,{'merge':'join','up':'chromatic:1','down':'chromatic:-1','scale_up':'up','scale_down':'down','octave_up':'chromatic:12','octave_down':'chromatic:-12'}.get(command,command))

    def switch_input_roll(self,source):
        target=self.roll if source is self.harmony_window.roll else self.harmony_window.roll
        role='melody' if target is self.roll else 'chords'
        if self.workspace=='score':
            self.show_score_panel('melody' if role=='melody' else 'harmony')
        else:
            if role=='melody':
                track=int(self.midi_input.target=='instrument') if self.midi_input.target!='chords' else self.roll.melody_track
                target=self.melody_roll_for(track,reveal=True)
            self.show_roll_in_place(self.roll_pane(target))
        self.focus_input_roll(target)

    def cycle_open_roll(self,source):
        """Cycle the open vocal, instrumental and chord rolls in track order."""
        harmony=self.harmony_window.roll
        targets=[]
        if self.workspace=='score':
            if self.score_panel_state['melody']['visible']:
                targets.extend((self.roll,track) for track in (0,1))
            if self.score_panel_state['harmony']['visible']:
                targets.append((harmony,None))
        else:
            for track,action in self.melody_view_actions.items():
                roll=self.melody_roll_for(track)
                if action.isChecked() and roll.isVisible():targets.append((roll,track))
            if harmony.isVisible():targets.append((harmony,None))
        if not targets:return

        current=(source,None if source is harmony else source.melody_track)
        index=targets.index(current)+1 if source.isVisible() and current in targets else 0
        target,track=targets[index%len(targets)]
        if self.workspace=='score':
            key='harmony' if track is None else 'melody'
            if not self.score_panel_state[key]['floating']:
                self.score_tabs.setCurrentWidget(self.score_pages[key])
        if target is self.roll:self.switch_melody_track(track)
        self.focus_input_roll(target)

    def focus_input_roll(self,target):
        pane=self.roll_pane(target)
        if pane.isMinimized():pane.showNormal()
        window=pane if pane.isFloating() else self
        window.raise_();window.activateWindow();target.edit_target='notes';target.setFocus()
        self.midi_input.reset()
        self.midi_input.target='chords' if target is self.harmony_window.roll else 'instrument' if target.melody_track else 'melody'

    def note_command(self,roll,command,tick=0):
        notes=roll.selected_notes()
        if command=='quantize':self.quantize(roll);return
        if command=='cut' or command.startswith('copy:'):
            if not notes:return
            try:clipboard=NoteClipboard.capture(notes,self.project,'direct' if command=='cut' else command.split(':',1)[1])
            except ValueError as exc:QMessageBox.warning(self,tr('音符操作'),str(exc));return
            if command=='cut':
                if not self.edit_notes(roll,[],[n.id for n in notes]):return
                roll.selected_note=''
            self.note_clipboard=clipboard
            self.clipboard_kind='cut_notes' if command=='cut' else 'notes'
            for editor in self.editing_rolls():editor.has_note_clipboard=self.note_clipboard is not None
            self.score_view.canvas.has_note_clipboard=self.note_clipboard is not None
            self.status_message(tr('已剪切 {0} 个音符。' if command=='cut' else '已复制 {0} 个音符；在目标位置右键粘贴，或定位后按 Ctrl+V。',len(notes)));return
        try:
            if command=='paste':
                if not self.note_clipboard or tick==self.project.end:return
                added=self.note_clipboard.paste(self.project,tick)
                if self.clipboard_kind!='cut_notes':
                    from lingfeng.platform.chord_preferences import default_velocity
                    velocity=default_velocity(roll.velocity_role)
                    for note in added:note.velocity=velocity
                if added and self.edit_notes(roll,added,[],overwrite=True) and roll.edit_target!='notes':
                    self.select_element('notes',roll)
                return
            if not notes:return
            if command.startswith('chromatic:'):
                added=copy.deepcopy(notes)
                for n in added:n.pitch+=int(command.split(':')[1])
                if any(not 21<=n.pitch<=108 for n in added):raise ValueError(tr('变换后的音符超出 88 键范围。'))
            elif command.startswith('velocity:'):
                value=int(command.split(':',1)[1])
                if not 1<=value<=127:raise ValueError(tr('音高或力度无效。'))
                added=copy.deepcopy(notes)
                for n in added:n.velocity=value
            elif command in ('up','down'):added=shift_in_scale(notes,self.project,1 if command=='up' else -1)
            elif command=='join':added=join_notes(notes)
            elif command=='split':added=split_notes(notes,roll.grid)
            else:return
            if self.edit_notes(roll,added,[n.id for n in notes]):
                if command.startswith('chromatic:'):roll.ensure_selection_visible(dy=int(command.split(':')[1]))
                elif command in ('up','down'):roll.ensure_selection_visible(dy=1 if command=='up' else -1)
                if len(added)==1 and (command.startswith('chromatic:') or command in ('up','down')):
                    roll.audition.emit([added[0].pitch]);roll.auditionReleased.emit()
        except ValueError as exc:QMessageBox.warning(self,tr('音符操作'),tr(str(exc)))

    def quantize(self,roll):
        selected=roll.selected_notes()
        if not selected:return
        added=[]
        for original in selected:
            n=copy.deepcopy(original);n.start=max(0,min(self.project.end-n.duration,roll.snap_time(n.start)))
            added.append(n)
        self.edit_notes(roll,added,[])

    def toggle_editor(self):
        # Compatibility for older automation; panels are now controlled by View.
        self.score_view.canvas.editing=True;self.mount_panels();self.resize_score()

    def selection_changed(self,ranges):
        views=self.editing_rolls() if getattr(self,'workspace_ready',False) else (self.roll,)
        for roll in views:
            if roll.selection!=ranges:
                roll.selection=[list(pair) for pair in ranges];roll.refresh_timeline()
        if getattr(self,'workspace_ready',False):self.timeline.update()

    def edit_context(self,ranges,kind=None):
        from lingfeng.music.timing import selected_measures
        parent,origin=self.edit_dialog_origin()
        bars=selected_measures(self.project,ranges)
        if not bars:return
        def select_bars():
            ranges=[self.project.starts[i:i+2] for i in bars]
            for roll in self.editing_rolls():roll.selection=copy.deepcopy(ranges);roll.refresh()
            self.update_shared_views()
        select_bars()
        dialog=MarkerDialog(self.project,bars[0],parent,bars=bars,kind=kind)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            values=dialog.value()
            if 'numerator' in values and not self.confirm_meter_trim(bars,values['numerator'],values['denominator'],parent):
                self.restore_dialog_origin(parent,origin);return
            labels={'key': tr('已将调号应用到所选小节'), 'meter': tr('已将拍号应用到所选小节')}
            if self.mutate(labels.get(kind,tr('已将拍号与调性应用到所选小节')),lambda p:p.set_markers(bars,**values,allow_trim=True),source=origin):
                select_bars()
        self.restore_dialog_origin(parent,origin)

    def confirm_meter_trim(self,bars,numerator,denominator,parent=None):
        from lingfeng.music.meter import losses
        melody,chords,rap,drums=losses(self.project,bars,numerator,denominator,include_drums=True)
        if not any((melody,chords,rap,drums)):return True
        message=tr('缩短小节将删除或截断 {0} 个旋律音符、{1} 个和弦音符及 {2} 个说唱节奏事件，并裁切和弦区间、重新识别节奏型。是否继续？此操作可以撤销。',melody,chords,rap)
        if drums:message=tr('受影响的鼓点数量为 {0}。',drums)+'\n'+message
        return QMessageBox.question(parent or self,tr('确认缩短小节'),message,QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes

    def propagate_marker(self,index,kind):
        parent,origin=self.edit_dialog_origin()
        label=tr('已将本小节调性应用至后续所有小节') if kind=='key' else tr('已将本小节拍号应用至后续所有小节')
        if kind=='meter':
            m=self.project.measures[index]
            if not self.confirm_meter_trim(range(index+1,len(self.project.measures)),m.numerator,m.denominator,parent):
                self.restore_dialog_origin(parent,origin);return
        if self.mutate(label,lambda p:p.propagate_marker(index,kind,allow_trim=True),source=origin):
            self.selection_changed([self.project.starts[index:index+2]]);self.update_shared_views()
        self.restore_dialog_origin(parent,origin)

    def zoom(self,delta):self.roll.zoom_at(1.2**(delta/12));self.roll.navigationRequested.emit()

    def change_grid(self):
        self.roll.grid=self.grid.currentData();self.roll.grid_bars=self.grid.bars;self.score_view.canvas.grid=self.roll.grid;self.score_view.canvas.grid_bars=self.roll.grid_bars
        self.roll.refresh();self.sync_grid_views(self.roll);self.update_shared_views()

    def change_duration(self):
        self.roll.duration=self.length.currentData();self.roll.duration_bars=self.length.bars

    def add_note(self,note):
        self.edit_notes(self.roll,[note],[])

    def move_note(self,note):self.edit_notes(self.roll,[note],[])

    def edit_note(self,nid,roll=None):
        roll=roll or self.roll
        note=next((n for n in roll.notes if n.id==nid),None)
        if not note:return
        dialog=NoteDialog(note,self.project,roll.window())
        if dialog.exec()==QDialog.DialogCode.Accepted:
            changed=dialog.value();changed.lyric=note.lyric;self.edit_notes(roll,[changed],[])

    def delete_note(self,nid):self.edit_notes(self.roll,[],[nid])

    def note_selected(self,nid,roll=None):
        n=next(n for n in (roll or self.roll).notes if n.id==nid);self.status_message(tr('{0} · {1:g} 拍 · 右键编辑属性', pitch_name(n.pitch), n.duration / PPQ))

    def edit_chord(self,cid,tick):
        parent,origin=self.edit_dialog_origin()
        chord=next((c for c in self.project.chords if c.id==cid),None)
        if chord is None:
            self.chord_command('insert',max(0,min(self.project.end-1,self.roll.snap_time(tick))));return
        dialog=ChordDialog(chord,self.project,parent,defaults=self.chord_edit_options)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            new=dialog.value()
            if self.mutate(tr('已更新和弦'),lambda p:p.put_chord(new),source=origin):
                if dialog.regenerate.isChecked():
                    selected=dialog.options()
                    if dialog.creating:self.chord_edit_options=selected
                    else:self.chord_edit_options.update({k:selected[k] for k in ('bass_start','chord_start','bass_rhythm','chord_rhythm','gate')})
                    self.save_preferences()
                self.transport.audition(sorted({n.pitch for n in new.render_notes()}),True)
        self.restore_dialog_origin(parent,origin)

    def delete_chord(self,cid):self.mutate(tr('已删除和弦'),lambda p:setattr(p,'chords',[c for c in p.chords if c.id!=cid]))

    def set_spelling(self,nid,flat):
        if not any(n.id==nid for n in self.project.notes+self.project.instrument_notes):return
        def op(p):next(n for n in p.notes+p.instrument_notes if n.id==nid).flat=flat
        self.mutate(tr('已切换谱面等音写法；创作区仍统一显示升号'),op,score_spellings=True)

    def set_chord_spelling(self,cid,flat):
        if not any(c.id==cid for c in self.project.chords):return
        def op(p):
            chord=next(c for c in p.chords if c.id==cid)
            chord.flat=flat
            chord.root_accidental=None
            if chord.instrument_symbol_preference:
                chord.instrument_symbol_preference=chord.instrument_symbol_preference[:2]
        self.mutate(tr('已切换谱面和弦的等音写法'),op,score_spellings=True)

    def set_notation(self,key,value):
        if not self.loading:
            if key=='style' and value=='traditional' and melody_overlap(self.project):
                self.refresh()
                from lingfeng.ui.score_compatibility_dialog import show_traditional_compatibility
                show_traditional_compatibility(self,self.project)
                return
            if (key in ('show_melody','show_instrument') and value
                    and self.project.notation['style']=='traditional'
                    and melody_overlap(self.project,{**self.project.notation,key:True})):
                self.refresh()
                return
            def op(p):
                p.notation[key]=value
                p.notation['font_layout_version']=45
                if key in ('per_line','style'):self.apply_recommended_score_font(p)
            self.mutate(tr('已更新谱面排版'),op,source='score')

    def prepare_score_font(self):
        # Keep legacy layout metadata current without replacing the user's size.
        # Applying the advisory size is an explicit action on the score toolbar.
        self.project.notation['font_layout_version']=45
        self.dirty=True;self.refresh()

    def recommend_score_font(self):
        if not self.loading:
            def op(p):p.notation.update(font_size=ScoreLayout(self.score_font_project(p)).recommended_font_size,font_layout_version=45)
            self.mutate(tr('已设置推荐字号'),op,source='score')

    def toggle_linebreak(self,bar):
        if not self.score_structure_current():return
        def op(p):
            p.measures[bar].break_after=not p.measures[bar].break_after
            self.apply_recommended_score_font(p)
        self.mutate(tr('已更新换行'),op)

    def score_bar_clicked(self,bar):
        if not 0<=bar<len(self.project.measures):return
        canvas=self.score_view.canvas
        self.roll.selection=[] if canvas.selection_unit=='measure' and not canvas.selected_bars else [self.project.starts[bar:bar+2]]
        self.selection_changed(self.roll.selection);self.roll.ensure_tick(self.project.starts[bar]);self.roll.refresh()

    def batch_lyrics(self,*,key='lyrics'):
        if self.workspace!='score' and not self.switch_workspace('score'):return
        self.show_score_panel(key)

    def append_measure(self):self.insert_measure(len(self.project.measures))

    def set_section(self,bars=None,name=None):
        from lingfeng.music.model import SECTIONS, section_name
        if bars is None:
            from lingfeng.music.timing import selected_measures
            bars=selected_measures(self.project,self.active_roll().selection) or [self.project.measure_at(self.playhead)]
        if name is None:
            choices=[tr('移除段落标识'),*SECTIONS]
            name,ok=QInputDialog.getItem(self,tr('段落标识'),tr('每个所选小节开始一个新段落；同名标识仍分段。'),choices,0,False)
            if not ok:return
            if name==choices[0]:name=''
        name=section_name(name)
        def update(project):
            for index in bars:
                measure=project.measures[index]
                points=dict(measure.section_points()) if name else {}
                if name:points[0]=name
                measure.set_section_points(points.items())
        self.mutate(tr('已设置段落标记'),update)

    def project_info(self):
        title,ok=QInputDialog.getText(self,tr('作品信息'),tr('标题：'),text=self.project.title)
        if ok:self.mutate(tr('已更新标题'),lambda p:setattr(p,'title',title.strip() or tr('未命名作品')))

    def set_bpm(self,value):
        from lingfeng.music.tempo import MIN_QPM, MAX_QPM, quarter_beats
        if self.loading:return
        def change(project):
            project.bpm = max(MIN_QPM, min(MAX_QPM, value * quarter_beats(project.tempo_unit)))
            project.printed_tempo = None
        self.mutate(tr('已更新速度'), change)

    def set_tempo_unit(self, unit):
        if self.loading or self.project.tempo_unit == unit:return
        def change(project):
            project.tempo_unit = unit
            project.printed_tempo = None
        self.mutate(tr('已更新速度'), change)

    def copy_selection(self):
        lane=self.focused_drum_lane()
        if lane:return lane.command('copy_selection')
        roll=self.active_roll()
        if getattr(roll,'edit_target','notes')=='chords' and roll.selected_chords:self.chord_command('copy',set(roll.selected_chords),roll);return
        if roll.selected_ids:self.note_command(roll,'copy:direct');return
        self.clipboard_kind='range'
        self.note_clipboard=None;self.score_view.canvas.has_note_clipboard=False
        for roll in self.editing_rolls():roll.has_note_clipboard=False
        if self.harmony_window:self.harmony_window.roll.has_note_clipboard=False
        ranges=self.roll.selection
        if not ranges:return
        anchor=ranges[0][0];limit=ranges[-1][1]
        notes=[];instrument=[];chords=[];chord_meters=[]
        for a,b in ranges:
            for track,target in enumerate((notes,instrument)):
                for event in self.project.melody_notes(track):
                    if event.start<b and event.end>a:
                        n=copy.deepcopy(event);n.start=max(event.start,a)-anchor;n.duration=min(event.end,b)-max(event.start,a);n.id=uid();target.append(n)
            for event in self.project.chords:
                if event.start<b and event.end>a:
                    from lingfeng.music.meter import signature
                    left,right=max(event.start,a),min(event.end,b)
                    identities={(max(n.start,left)-left,n.pitch):n.event_id or n.id
                                for n in event.render_notes() if n.start<right and n.end>left}
                    chord_meters.append(signature(self.project,event.start));c=event.clip(left,right)
                    # Range clips retain shared MIDI sustains; paste gives the
                    # whole copied group a fresh, independent identity mapping.
                    for n in c.notes:n.event_id=identities[(n.start,n.pitch)]
                    c.start-=anchor;chords.append(c)
        self.clipboard_meters=chord_meters
        from lingfeng.music.drum_clipboard import DrumClipboard
        drums=DrumClipboard.capture(self.project,self.drum_lane.arrangement(),ranges)
        self.clipboard=(notes,chords,limit-anchor,instrument,drums)
        drum_count=sum(b.id not in drums.implicit for b,_ in drums.entries)
        if drum_count:
            self.status_message(tr('已复制 {0} 个音符、{1} 个和弦与 {2} 个节奏块',len(notes)+len(instrument),len(chords),drum_count))
        else:self.status_message(tr('已复制 {0} 个音符与 {1} 个和弦；在目标选区按 Ctrl+V', len(notes)+len(instrument), len(chords)))

    def cut_selection(self):
        lane=self.focused_drum_lane()
        if lane:return lane.command('cut_selection')
        roll=self.active_roll()
        if roll.edit_target=='chords' and roll.selected_chords:
            self.chord_command('cut',set(roll.selected_chords),roll)
        elif roll.selected_ids:self.note_command(roll,'cut')

    def select_all(self):
        lane=self.focused_drum_lane()
        if lane:return lane.command('select_all')
        if self.edit_surface(QApplication.focusWidget())=='score':
            self.score_view.canvas.select_all();return
        roll=self.active_roll()
        if roll.edit_target=='chords':self.chord_selection({c.id for c in self.project.chords},roll)
        else:
            self.select_element('notes',roll);roll.selected_ids={n.id for n in roll.notes};roll.selected_note=next(iter(roll.selected_ids),'');roll.refresh_note_selection()

    def paste_selection(self):
        lane=self.focused_drum_lane()
        if lane:return lane.command('paste_selection')
        if self.clipboard_kind=='chords':
            roll=self.active_roll();self.chord_command('paste',roll.position_tick(),roll);return
        if self.note_clipboard and self.clipboard_kind in ('notes','cut_notes',None):
            roll=self.active_roll();self.note_command(roll,'paste',roll.position_tick());return
        if not self.clipboard or self.clipboard_kind not in ('range',None):return
        notes,chords,_=self.clipboard[:3]
        instrument=self.clipboard[3] if len(self.clipboard)>3 else []
        drums=self.clipboard[4] if len(self.clipboard)>4 else None
        if not self.roll.selection:return
        start=self.roll.selection[0][0]
        if not 0<=start<self.project.end:return
        from lingfeng.music.chord_operations import ChordClipboard
        from lingfeng.music.meter import region_at
        limit=self.project.end
        melody_sources=tuple([n for n in source if n.start+start<limit and n.duration>0] for source in (notes,instrument))
        chord_limit=min(limit,region_at(self.project,start)[1])
        if not any(melody_sources) and not any(c.start+start<chord_limit for c in chords) and not (drums and any(b.start+start<limit for b,_ in drums.entries)):return
        note_ids=(set(),set());chord_ids=set();drum_ids=set()
        def op(p):
            from lingfeng.engraving.lyrics import detach, edit_lyric_track
            for track,source in enumerate(melody_sources):
                if source:edit_lyric_track(p,track,detach)
                for old in source:
                    n=copy.deepcopy(old);n.id=uid();n.start+=start;n.duration=min(n.duration,p.end-n.start);n.lyric=''
                    p.add_note(n,overwrite=True,track=track);note_ids[track].add(n.id)
            chord_ids.update(ChordClipboard(chords).paste(p,start,packed=False))
            if drums:drum_ids.update(drums.paste(p,start,packed=False))
        source=self.active_roll()
        if self.mutate(tr('已粘贴选区'),op,source=source):
            self.select_pasted_range(note_ids,chord_ids,source)
            self.drum_lane.selected=drum_ids;self.drum_lane.update()

    def undo(self):
        self.restore_history(self.undo_history,self.redo_history)

    def redo(self):
        self.restore_history(self.redo_history,self.undo_history)

    def save_preferences(self):
        from lingfeng.audio.velocity import options as velocity_options
        from lingfeng.ui.theme import CUSTOM_PALETTES, ROLL_COLORING, SHOW_NOTE_DEGREES, ACCIDENTAL_PREFERENCE
        from lingfeng.music.chord_operations import QUALITY_ORDER
        from lingfeng.platform.chord_preferences import degree_chord_sizes, settings_dict
        from lingfeng.platform.context_menu_preferences import settings_dict as menu_settings_dict
        from lingfeng.platform.rhythm_preferences import settings_dict as rhythm_settings_dict
        from lingfeng.music.progression_catalog import CATALOG_VERSION
        try:
            from lingfeng.platform.preferences import save_preferences
            self._preferences=save_preferences(user_data_dir(),{
                'degree_chord_sizes':list(degree_chord_sizes()),
                'midi_import_triplets':list(self.midi_import_triplets),
                'roll_wheel_speed':self.roll_wheel_speed,
                'roll_lane_visibility':self.roll_lane_visibility,
                'rhythm_guides':dict(self.rhythm_guides),
                'chord_highlight_enabled':self.chord_highlight_enabled,'highlight_policy':self.highlight_policy,
                'thumbnail_hidden_pitches':sorted(self.thumbnail_hidden_pitches),
                'follow_drum_thumbnail':self.follow_drum_thumbnail,
                'drum_note_label':self.drum_note_label,'drum_velocity_visible':self.drum_velocity_visible,
                'arrangement_visibility':dict(self.arrangement_visibility),'drum_roll_lane_visible':self.drum_roll_lane_visible,
                'drum_show_pitch':self.drum_show_pitch,
                'repeat_project':self.repeat_project,
                'navigator_layout':self.navigator_layout,'navigator_colors':self.navigator_colors,
                'theme':'dark' if is_dark() else 'light','language':self.language,'colors':CUSTOM_PALETTES,'roll_coloring':ROLL_COLORING,'show_note_degrees':SHOW_NOTE_DEGREES,'show_information':self.show_information,'chord_ruler_scale':self.chord_ruler_scale,'chord_lane_height':self.chord_lane_height,'navigator_tracks':list(self.navigator_tracks),'navigator_height':self.navigator_height,'chord_order':QUALITY_ORDER,'chord_edit_options':self.chord_edit_options,'chord_velocity_options':velocity_options(),'keybindings':self.keybindings,'last_project_dir':self.last_project_dir,'progression_presets':self.progression_presets,'progression_catalog_version':CATALOG_VERSION,'accidental_preference':ACCIDENTAL_PREFERENCE,**settings_dict(include_recognition=True),**menu_settings_dict(),**rhythm_settings_dict()},getattr(self,'_preferences',{}))
        except OSError as exc:self.status_message(tr('偏好设置未保存：{0}',exc))

    def change_language(self,language,persist=True):
        if self.language==language:return
        settings_geometry=None
        if self.settings_dialog is not None:
            settings_geometry=self.settings_dialog.saveGeometry()
            self.settings_dialog.close()
        workspace=self.workspace;editing=self.edit_toggle.isChecked();theme='dark' if is_dark() else 'light'
        session=dict(mutes={k:b.isChecked() for k,b in self.mute_buttons.items()},loop=self.loop.isChecked(),follow=self.follow_playhead.isChecked(),dock_height=self.dock_height.currentData())
        session['solos']=self.soloed_tracks()
        session.update(visibility={k:a.isChecked() for k,a in self.visibility_actions.items()},melody_float=self.melody_window.isFloating(),score_float=self.score_tools.isFloating(),tab=self.score_tabs.currentIndex(),logic=self.logic_panel.export_state(),track_sizes=self.tracks.sizes())
        session['timeline_views']=[dict(zoom=r.zoom,scroll=r.horizontalScrollBar().value(),grid=r.grid,grid_bars=r.grid_bars,height=r.row_height,compact=r.compact,pitch_range=r.pitch_range,manual_pitch_range=r.manual_pitch_range) for r in (self.main_roll,self.roll,self.harmony_window.roll)]
        session['timeline_sync']=(self.melody_sync.isChecked(),self.harmony_window.sync.isChecked());session['view_follow']=(self.melody_transport.follow.isChecked(),self.harmony_window.transport_controls.follow.isChecked());session['compose_floats']=self.compose_float_state
        session['float_open']=(self.melody_window.floating_visible,self.harmony_window.floating_visible)
        session['compose_view_state']=getattr(self,'compose_view_state',None);session['compose_float_open']=getattr(self,'compose_float_open',None)
        session['score_panels']=copy.deepcopy(self.score_panel_state);session['score_active']=self.current_score_panel();session['score_geometry']={k:p.saveGeometry() for k,p in self.score_floats.items()}
        session['lyric_drafts']={key:panel.draft_state() for key,panel in self.lyric_panels.items()}
        session['melody_track']=(self.roll.melody_track,dict(self.melody_track_state))
        session['melody_visibility']={track:action.isChecked() for track,action in self.melody_view_actions.items()}
        session['melody_floats']={track:pane.view_state() for track,pane in self.melody_floats.items() if pane.isFloating()}
        session['floating_melody_chords']=self.floating_melody_chords
        session['roll_active_tracks']=(self.roll.active_track,self.harmony_window.roll.active_track)
        session['chord_velocity']=[lane.velocity_visible for lane in (self.chord_lane,self.roll.lane,self.harmony_window.roll.lane)]
        harmony=self.harmony_window.roll;session['harmony_tools']=(self.harmony_window.grid.currentIndex(),self.harmony_window.grid.triplet,self.harmony_window.length.currentIndex(),self.harmony_window.length.triplet,self.harmony_window.dotted.isChecked(),harmony.previous_duration,harmony.previous_note_id);session['harmony_pitch']=harmony.pitch_at(harmony.ruler_height+max(1,harmony.viewport().height()-harmony.ruler_height)/2)
        canvas=self.score_view.canvas;session['score_selection']=(canvas.selection_unit,set(canvas.selected_bars),set(canvas.selected_beats),canvas.selection_anchor,set(canvas.selected_notes))
        session['score_snapshot']=(canvas.project,canvas.layout)
        session['score_view']=(self.score_view.zoom_mode,canvas.scale,self.score_view.horizontalScrollBar().value(),self.score_view.verticalScrollBar().value())
        roll=self.roll;view=dict(compact=roll.compact,height=roll.row_height,zoom=roll.zoom,panels=dict(roll.panels),selected=set(roll.selected_ids),selection=copy.deepcopy(roll.selection),tool=roll.tool,grid=self.grid.currentIndex(),triplet=self.grid.triplet,length=self.length.currentIndex(),dotted=self.dotted.isChecked(),length_triplet=self.length.triplet,previous=roll.previous_duration,previous_id=roll.previous_note_id,scroll=roll.horizontalScrollBar().value(),pitch=roll.pitch_at(roll.ruler_height+max(1,roll.viewport().height()-roll.ruler_height)/2))
        dock=None
        self.workspace_ready=False
        # Transfer Qt's focus chain before retiring peer windows. A focused
        # editor pending deleteLater must not remain the active focus object
        # while the replacement panes are reparented into native windows.
        self.setFocus()
        drum_tab=self.chord_lane.tabs.currentIndex()
        drum_editor_visible=bool(self.drum_window and self.drum_window.isVisible())
        drum_editor_id=self.drum_window.block_id if drum_editor_visible else None
        drum_geometry=self.drum_window.saveGeometry() if drum_editor_visible else None
        drum_selection=set(self.drum_lane.selected)
        drum_anchor,drum_cursor,drum_clipboard=self.drum_lane.anchor,self.drum_lane.cursor,self.drum_lane.clipboard
        if self.drum_window:self.drum_window.hide();self.drum_window.deleteLater()
        if self.harmony_window:
            dock=(self.harmony_window.isVisible(),self.harmony_window.isFloating(),self.harmony_window.current_id)
            self.harmony_window.hide();self.harmony_window.deleteLater();self.harmony_window=None
        for pane in (self.melody_window,self.score_tools,*self.score_floats.values(),*self.melody_floats.values()):pane.hide();pane.deleteLater()
        for shortcut in self.findChildren(QShortcut):shortcut.setEnabled(False);shortcut.deleteLater()
        for action in self.findChildren(QAction):action.setShortcut(QKeySequence())
        old=self.takeCentralWidget();old.hide();old.deleteLater()
        self.setMenuWidget(None);self.setMenuBar(QMenuBar(self))
        self.language=language;set_language(language);self.workspace='compose';self.loading=True
        self.build_ui();self.build_menu();self.refresh();self.set_theme(theme)
        if self.arrangement_visibility.get('drums' if drum_tab else 'chords'):
            self.notify_arrangement_track('drums' if drum_tab else 'chords')
        self.drum_lane.selected=drum_selection
        self.drum_lane.anchor,self.drum_lane.cursor,self.drum_lane.clipboard=drum_anchor,drum_cursor,drum_clipboard
        if drum_editor_visible:
            self.open_drum_roll(drum_editor_id)
            self.drum_window.restoreGeometry(drum_geometry)
        self.score_view.canvas.project,self.score_view.canvas.layout=session['score_snapshot']
        mode,scale,scroll_x,scroll_y=session['score_view'];self.score_view.set_zoom(scale,mode=mode)
        self.restoring_layout=True
        self.switch_melody_track(session['melody_track'][0])
        self.melody_track_state=session['melody_track'][1]
        self.melody_chords_action.setChecked(session['floating_melody_chords'])
        for lane,value in zip((self.chord_lane,self.roll.lane,self.harmony_window.roll.lane),session['chord_velocity']):lane.set_velocity_visible(value)
        for key,value in session['mutes'].items():self.mute_buttons[key].setChecked(value)
        for key in session['solos']:self.solo_buttons[key].setChecked(True)
        self.update_audio();self.loop.blockSignals(True);self.loop.setChecked(session['loop']);self.loop.blockSignals(False);self.follow_playhead.setChecked(session['follow'])
        self.dock_height.setCurrentIndex(self.dock_height.findData(session['dock_height']))
        self.tool.setCurrentIndex(self.tool.findData(view['tool']));self.grid.setCurrentIndex(view['grid']);self.grid.set_triplet(view['triplet'])
        self.length.setCurrentIndex(view['length']);self.length.set_triplet(view['length_triplet']);self.dotted.setChecked(view['dotted']);self.roll.previous_duration=view['previous'];self.roll.previous_note_id=view['previous_id']
        self.roll.zoom=view['zoom'];self.roll.set_row_height(view['height']);self.view_controls.height.setCurrentIndex(self.view_controls.height.findData(view['height']))
        self.view_controls.range.setCurrentIndex(1 if view['compact'] else 0)
        for key,value in view['panels'].items():
            if key not in ('chords','drums'):self.view_controls.panel_actions[key].setChecked(value)
        self.roll.selected_ids=view['selected'];self.roll.selection=view['selection'];self.roll.has_note_clipboard=self.note_clipboard is not None
        self.score_view.canvas.has_note_clipboard=self.note_clipboard is not None
        unit,bars,beats,anchor,notes=session['score_selection'];self.score_selection.setCurrentIndex(self.score_selection.findData(unit));self.score_view.canvas.selected_bars=bars;self.score_view.canvas.selected_beats=beats;self.score_view.canvas.selected_notes=notes;self.score_view.canvas.selection_anchor=anchor
        for key,value in session['visibility'].items():self.visibility_actions[key].setChecked(value)
        for track,value in session['melody_visibility'].items():
            action=self.melody_view_actions[track]
            blocked=action.blockSignals(True);action.setChecked(value);action.blockSignals(blocked)
        self.melody_window.setFloating(session['melody_float']);self.score_tools.setFloating(session['score_float']);self.score_tabs.setCurrentIndex(session['tab']);self.logic_panel.restore_state(session['logic'])
        if workspace=='score':
            if self.switch_workspace('score',refresh_score=False):self.edit_toggle.setChecked(editing);self.toggle_editor()
            else:workspace='compose'
        if dock and workspace=='compose':
            self.harmony_window.setFloating(dock[1]);self.harmony_window.current_id=dock[2]
        for pane,visible in zip((self.melody_window,self.harmony_window),session['float_open']):
            pane.floating_visible=visible
            if workspace=='compose' and pane.isFloating():pane.setVisible(visible)
        if workspace=='score':
            self.compose_float_state=session['compose_floats']
            if session['compose_view_state'] is not None:self.compose_view_state=session['compose_view_state']
            if session['compose_float_open'] is not None:self.compose_float_open=session['compose_float_open']
        self.score_panel_state={key:session['score_panels'].get(key,dict(visible=False,floating=False)) for key in self.score_pages};self.mount_panels()
        for key,geometry in session['score_geometry'].items():
            if key in self.score_floats:self.score_floats[key].restoreGeometry(geometry)
        if session['score_active'] in self.score_pages:self.score_tabs.setCurrentWidget(self.score_pages[session['score_active']])
        for key,panel in self.lyric_panels.items():panel.restore_draft(session['lyric_drafts'][key])
        if not self.rolls_linked():
            grid,triplet,length,ltriplet,dotted,previous,previous_id=session['harmony_tools'];h=self.harmony_window;h.grid.setCurrentIndex(grid);h.grid.set_triplet(triplet);h.length.setCurrentIndex(length);h.length.set_triplet(ltriplet);h.dotted.setChecked(dotted);h.roll.previous_duration=previous;h.roll.previous_note_id=previous_id
        for index,(_,r,check,controls) in enumerate(self.view_panes()):
            check.blockSignals(True);check.setChecked(session['timeline_sync'][index]);check.blockSignals(False);controls.follow.setChecked(session['view_follow'][index])
        self.syncing_views=True;self.syncing_time=True
        try:
            for r,state in zip((self.main_roll,self.roll,self.harmony_window.roll),session['timeline_views']):
                r.zoom=state['zoom'];r.grid=state['grid'];r.grid_bars=state['grid_bars'];r.compact=state['compact'];r.pitch_range=state['pitch_range'];r.manual_pitch_range=state['manual_pitch_range'];r.set_row_height(state['height']);r.update_ranges();r.horizontalScrollBar().setValue(state['scroll'])
                if r is not self.main_roll:
                    controls=self.view_controls if r is self.roll else self.harmony_window.view_controls
                    controls.height.blockSignals(True);controls.height.setValue(state['height']);controls.height.blockSignals(False)
                    controls.sync_range()
        finally:self.syncing_views=False;self.syncing_time=False
        for track,state in session['melody_floats'].items():
            self.set_melody_floating(track,True,focus=False)
            self.melody_floats[track].restore_view_state(state)
        if workspace=='compose':QTimer.singleShot(0,self,lambda:self.tracks.setSizes(session['track_sizes']))
        self.show_cursor(self.playhead);QTimer.singleShot(0,self,lambda:self.roll.center_pitch(view['pitch']));QTimer.singleShot(0,self,lambda:self.harmony_window.roll.center_pitch(session['harmony_pitch']))
        self.restoring_layout=False;self.update_shared_views();self.update_transport_buttons()
        for editor,key in zip((self.roll,self.harmony_window.roll),session['roll_active_tracks']):
            if key and editor.panels[key]:editor.activate_track(key)
        QTimer.singleShot(0,self,lambda:(self.score_view.horizontalScrollBar().setValue(scroll_x),self.score_view.verticalScrollBar().setValue(scroll_y)))
        self.status_message(tr('Smart：空白拖动框选 · Draw：单击写入或删除，拖动编辑 · 右键复制变换'))
        if persist:self.save_preferences()
        if settings_geometry is not None:
            QTimer.singleShot(0,self,lambda:self.open_settings(tr('语言 / Language'),settings_geometry))

    def set_theme(self,mode,persist=False):
        mode='dark' if mode=='dark' else 'light';apply_theme(mode=='dark');self.theme_actions[mode].setChecked(True)
        from lingfeng.ui.windowing import theme_frame
        for window in (self,self.melody_window,self.harmony_window,self.score_tools,*self.score_floats.values()):theme_frame(window)
        if self.drum_window and self.drum_window.isVisible():theme_frame(self.drum_window)
        if persist:self.save_preferences()

    def change_coloring(self,role,key,value):
        import lingfeng.ui.theme as theme
        options=copy.deepcopy(theme.ROLL_COLORING);options[role][key]=value;set_roll_coloring(options)
        for roll in self.editing_rolls():roll.refresh()
        self.save_preferences()

    def change_accidentals(self,value):
        from lingfeng.ui.theme import set_accidental_preference
        set_accidental_preference(value);self.save_preferences()
        for roll in self.editing_rolls():roll.refresh()

    def change_note_degrees(self,visible):
        set_note_degrees(visible)
        for roll in self.editing_rolls():roll.refresh()
        self.save_preferences()

    def change_relative_major(self,enabled):
        from lingfeng.platform.chord_preferences import set_relative_major
        set_relative_major(enabled)
        for roll in self.editing_rolls():roll.refresh()
        self.harmony_window.select_chord(self.harmony_window.current_id,locate=False,select=False)
        self.save_preferences()

    def change_drum_display(self,*,label=None,velocity=None,pitch=None):
        if label is not None:self.drum_note_label=label
        if velocity is not None:self.drum_velocity_visible=velocity
        if pitch is not None:self.drum_show_pitch=pitch
        if self.drum_window is not None:self.drum_window.refresh_display()
        self.save_preferences()

    def change_instrument_recognition(self,enabled):
        from lingfeng.platform.chord_preferences import set_include_instrument_in_recognition
        set_include_instrument_in_recognition(enabled)
        self.project.rescan_instrument_recognition()
        canvas=self.score_view.canvas
        if self.workspace=='score' and canvas.layout is not None:
            canvas.project.rescan_instrument_recognition()
            canvas.rebuild(canvas.project)
        self.refresh()
        self.save_preferences()

    def update_transport_buttons(self):
        kind='pause' if self.transport.playing else 'play';self.play_button.set_kind(kind)
        buttons=[self.play_button]
        if getattr(self,'workspace_ready',False):
            transports=[controls for _,_,_,controls in self.view_panes()]
            if self.drum_window:
                transports.append(self.drum_window.transport_controls)
                drum=self.drum_window
                if self.transport.playing and drum.transport.playing:drum.stop_preview()
            for controls in transports:
                controls.play.set_kind(kind)
                buttons.append(controls.play)
                controls.loop.blockSignals(True);controls.loop.setChecked(self.loop.isChecked());controls.loop.blockSignals(False)
                controls.tempo_control.sync(self.project)
        label=tr('暂停' if self.transport.playing else '播放');key=self.keybindings.get('play','')
        if key:label+=' ('+key+')'
        for btn in buttons:btn.setToolTip(label);btn.setAccessibleName(label)

    def resize_score(self):
        if self.workspace!='score':return
        docked=self.score_tabs.count()>0
        self.score_splitter.setMaximumHeight(16777215)
        self.score_view.setMinimumHeight(100)
        self.score_splitter.setStretchFactor(0,1);self.score_splitter.setStretchFactor(1,0)
        if docked:self.resize_dock()

    def resize_dock(self):
        if self.workspace=='score':
            height=self.dock_height.currentData();self.score_splitter.setSizes([max(150,self.score_splitter.height()-height),height])

    def handle_file_drop(self, path):
        handlers = {
            'project': self.open, 'abc': self.import_abc, 'midi': self.import_midi,
            'musicxml': self.import_musicxml, 'sound_pack': self.import_sound_pack,
        }
        handler = handlers.get(FILE_TYPES.get(path.suffix.lower()))
        if handler is not None:
            handler(path=path)

    def import_sound_pack(self, *, path):
        from lingfeng.audio import soundbanks
        from lingfeng.ui.sound_library import SoundLibraryDialog

        if QMessageBox.question(self, tr('添加音源包'), tr('将「{0}」安装为伶风音源包？', path.name),
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return

        def refresh_sounds(_path):
            try:
                soundbanks.rescan()
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, tr('音源扫描失败'), str(exc))

        dialog = SoundLibraryDialog(self)
        dialog.installed.connect(refresh_sounds)
        dialog.start_install(path)
        dialog.exec()

    def import_abc(self, *, path=None):
        from lingfeng.music.abc_import import read_abc, project_from_abc
        from lingfeng.ui.abc_import_dialog import AbcImportDialog
        if path is None:
            path,_=QFileDialog.getOpenFileName(self,tr('导入 ABC'),self.last_project_dir,tr('ABC 文件 (*.abc)'))
        if not path:return
        try:
            data=read_abc(path)
            dialog=AbcImportDialog(self.project,data,self,bar_index=self.default_import_bar())
            if dialog.exec()!=QDialog.DialogCode.Accepted:return
            project=project_from_abc(data,**dialog.value())
        except (OSError,ValueError) as exc:QMessageBox.warning(self,tr('导入 ABC'),tr(str(exc)));return
        self.insert_import(project,dialog.bar.value()-1,dialog.tempo.isChecked(),tr('已插入 ABC'))

    def import_midi(self, *, path=None):
        from lingfeng.audio.midi_import import read_midi, project_from_midi
        from lingfeng.ui.import_dialog import MidiImportDialog
        if path is None:
            path,_=QFileDialog.getOpenFileName(self,tr('导入 MIDI'),self.last_project_dir,tr('MIDI 文件 (*.mid *.midi)'))
        if not path:return
        try:
            data=read_midi(path)
            dialog=MidiImportDialog(self.project,data,parent=self,bar_index=self.default_import_bar())
            if dialog.exec()!=QDialog.DialogCode.Accepted:return
            options=dialog.value()
            index=options.pop('bar_index')
            measure=self.project.measures[min(index,len(self.project.measures)-1)]
            project=project_from_midi(data,**options,meter=(measure.numerator,measure.denominator),
                                      context=self.project.context_at(self.project.starts[index]))
        except (OSError,ValueError) as exc:QMessageBox.warning(self,tr('导入 MIDI'),tr(str(exc)));return
        self.insert_import(project,index,options['import_tempo'],tr('已插入 MIDI'))

    def default_import_bar(self):
        return len(self.project.measures) if self.playhead>=self.project.end else self.project.measure_at(self.playhead)

    def import_musicxml(self, *, path=None):
        from lingfeng.music.musicxml_import import read_musicxml, project_from_musicxml
        from lingfeng.ui.musicxml_import_dialog import MusicXmlImportDialog
        title=tr('导入 MusicXML')
        if path is None:
            path,_=QFileDialog.getOpenFileName(self,title,self.last_project_dir,tr('MusicXML 文件 (*.musicxml *.xml *.mxl)'))
        if not path:return
        try:
            data=read_musicxml(path)
            dialog=MusicXmlImportDialog(self.project,data,self,bar_index=self.default_import_bar())
            if dialog.exec()!=QDialog.DialogCode.Accepted:return
            project=project_from_musicxml(data,dialog.mapping())
        except (OSError,ValueError) as exc:QMessageBox.warning(self,title,tr(str(exc)));return
        self.insert_import(project,dialog.bar.value()-1,dialog.tempo.isChecked(),tr('已插入 MusicXML'))

    def insert_import(self,project,index,import_tempo,label):
        from lingfeng.music.project_import import insert_project
        def insert(target):
            insert_project(target,index,project)
            if import_tempo:
                target.bpm, target.tempo_unit, target.printed_tempo = project.bpm, project.tempo_unit, project.printed_tempo
        surface='score' if self.workspace=='score' else 'timeline'
        if not self.mutate(label,insert,source=surface):return False
        self.select_section_contents(index,index+len(project.measures),'bars')
        self.jump_to_project_bar(index)
        self.status_message(label)
        return True

    def edit_marker(self,index,kind=None):self.edit_context([self.project.starts[index:index+2]],kind)

    def insert_measure(self,index):
        parent,origin=self.edit_dialog_origin()
        dialog=MarkerDialog(self.project,index,parent,True)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            count=dialog.count.value()
            if self.mutate(tr('已插入 {0} 个小节，后方音乐顺延',count),lambda p:p.insert_measures(index,count,**dialog.value()),source=origin):
                self.roll.selection=[[self.project.starts[index],self.project.starts[index+count]]];self.selection_changed(self.roll.selection);self.roll.ensure_tick(self.project.starts[index]);self.roll.refresh()
        self.restore_dialog_origin(parent,origin)

    def delete_measures(self,bars):
        from lingfeng.music.bar_operations import delete_bars, deletion_has_content
        bars=sorted(set(bars))
        if not bars or len(bars)>=len(self.project.measures):self.status_message(tr('项目至少需要保留一个小节。'));return
        if deletion_has_content(self.project,bars):
            answer=QMessageBox.question(self,tr('删除小节'),tr('删除所选 {0} 个小节及其中内容？跨界音符与和弦会截断，后方音乐前移。可用 Ctrl+Z 撤销。',len(bars)),QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)
            if answer!=QMessageBox.StandardButton.Yes:return
        if self.mutate(tr('已删除所选小节'),lambda p:delete_bars(p,bars)):
            index=min(bars[0],len(self.project.measures)-1);self.selection_changed([self.project.starts[index:index+2]])
            canvas=self.score_view.canvas;canvas.selected_bars={index};canvas.selected_beats.clear();canvas.selectionChanged.emit();canvas.update()
            self.playhead=min(self.playhead,self.project.end-1);self.play_anchor=min(self.play_anchor,self.project.end-1)

    def midi_input_settings(self):
        from lingfeng.audio.midi_input import MidiInputDialog
        self.midi_input.reset();dialog=MidiInputDialog(self.midi_input,self)
        self.edit_setting(dialog,lambda:self.apply_midi_input(dialog))

    def apply_midi_input(self,dialog):
        try:
            self.midi_input.configure(dialog.device.currentData(),dialog.device.currentText(),dialog.target.currentData(),dialog.enabled.isChecked())
            if self.midi_input.enabled and self.midi_input.target=='chords':self.open_harmony()
            elif self.midi_input.enabled:self.melody_roll_for(int(self.midi_input.target=='instrument'),reveal=True)
            self.status_message(tr('MIDI 键盘录入已启用') if self.midi_input.enabled else tr('MIDI 键盘录入已关闭'))
        except (OSError,RuntimeError) as exc:QMessageBox.warning(self,tr('MIDI 键盘输入'),str(exc))

    def sound_settings(self):
        self.transport.close();self.stop()
        dialog=SoundSettingsDialog(self.project.audio,self)
        self.edit_setting(dialog,lambda:self.mutate(tr('已更新轨道音源与音色'),lambda p:setattr(p,'audio',dialog.value())))

    def soloed_tracks(self):
        return {key for key,button in self.solo_buttons.items() if button.isChecked()}

    def effective_volumes(self):
        solos=self.soloed_tracks()
        return {key:0 if mute.isChecked() or (solos and key not in solos) else self.project.volume_for(key)
                for key,mute in self.mute_buttons.items()}

    def melody_audio_role(self):return 'instrument' if self.roll.melody_track else 'melody'

    def track_name(self,key):
        if key=='drums':return tr('鼓组')
        return tr('和弦') if key=='chords' else self.project.melody_name(int(key=='instrument'))

    def update_audio(self):
        self.transport.configure(self.project.audio);self.transport.set_volumes(self.effective_volumes())
        if self.drum_window and self.drum_window.transport.synth:
            self.drum_window.transport.set_volumes(dict(self.project.volumes,drums=self.project.drum_volume))

    def change_loop(self,enabled):
        if not enabled:
            self.loop_range=None;self.sync_loop_range()
            for gesture in (self.timeline.gesture,*(roll.timeline_gesture for roll in self.editing_rolls())):
                if gesture.state and not gesture.state['upper']:gesture.cancel()
        self.update_transport_buttons()
        self.update_playback_loop()

    def change_repeat_project(self,enabled):
        self.repeat_project=bool(enabled)
        self.update_playback_loop()
        self.save_preferences()

    def playback_bounds(self,tick=None):
        if self.loop_active():
            start,end=self.loop_bounds()
            if tick is None or start<=tick<end:return start,end,True
        return 0,None,self.repeat_project

    def update_playback_loop(self):
        if self.transport.playing:
            # While approaching a selected range from the left, latch it at its end.
            position=self.transport.position()
            start,end,repeat=self.playback_bounds()
            if end is not None and position>=end:start,end,repeat=0,None,self.repeat_project
            self.transport.set_loop(self.project,repeat,start,end)

    def start_project_playback(self,tick):
        start,end,repeat=self.playback_bounds(tick)
        self.transport.play(self.project,tick,end,repeat,volumes=self.effective_volumes(),loop_start=start)

    def loop_active(self):return self.loop.isChecked() and self.loop_range is not None

    def loop_bounds(self):return self.loop_range if self.loop_active() else (0,self.project.end)

    def sync_loop_range(self):
        for r in self.editing_rolls():
            r.loop_range=self.loop_range
            if self.loop_range is None:r.loop_anchor=None
            elif r.loop_anchor is None:r.loop_anchor=self.loop_range[0]
            r.refresh()
        self.timeline.update()

    def set_loop_range(self,bounds):
        a,b=bounds;a=max(0,min(int(a),self.project.end-1));b=max(a+1,min(int(b),self.project.end))
        self.loop_range=(a,b);self.sync_loop_range()
        if not self.loop.isChecked():self.loop.setChecked(True)
        else:self.change_loop(True)

    def toggle_play(self):
        from lingfeng.ui.audio_loading import AudioLoadCancelled
        if self.transport.playing:self.playhead=self.transport.position();self.stop();return
        try:
            loop_start,b=self.loop_bounds()
            a=self.playhead if loop_start<=self.playhead<b else loop_start
            if not loop_start<=self.play_anchor<b:self.play_anchor=a
            self.start_project_playback(a);self.transport_active=True;self.show_cursor(a);self.update_transport_buttons()
        except AudioLoadCancelled:self.status_message(tr('音源加载已取消。'));self.update_transport_buttons()
        except Exception as exc:QMessageBox.warning(self,tr('播放不可用'),tr(str(exc)))

    def show_cursor(self,tick):
        tick=max(0,min(tick,self.project.end-1));anchor=self.play_anchor if self.transport.playing else None
        rolls=self.editing_rolls() if getattr(self,'workspace_ready',False) else (self.roll,)
        for r in rolls:
            r.cursor_tick=tick;r.play_tick=tick if self.transport.playing else None;r.anchor_tick=anchor
            r.viewport().update();r.lane.update();r.navigator.update()
            if r.drum_lane is not None and r.panels['drums']:r.drum_lane.update()
        if getattr(self,'workspace_ready',False):
            for widget in (self.timeline,self.navigator,self.chord_lane):widget.update()
            if self.drum_window and self.drum_window.isVisible():
                self.drum_window.arrangement.redraw_cursor()
        if self.workspace=='score':
            self.score_view.canvas.play_tick=tick;self.score_view.canvas.anchor_tick=anchor;self.score_view.canvas.update()

    def stop(self,preserve_auditions=False):
        if not preserve_auditions and hasattr(self,'midi_input'):self.midi_input.reset()
        if preserve_auditions:self.transport.stop(preserve_auditions=True)
        else:self.transport.stop()
        self.transport_active=False
        if hasattr(self,'play_button'):self.update_transport_buttons()
        if hasattr(self,'roll'):self.roll.play_tick=None;self.show_cursor(self.playhead)
        if self.harmony_window:self.harmony_window.roll.play_tick=None;self.harmony_window.roll.refresh()

    def stop_to_anchor(self):self.stop();self.playhead=self.play_anchor;self.show_cursor(self.playhead)
    def replay(self):
        # Restart directly instead of routing through the play/pause toggle.
        # In particular, queued completion signals must not turn this into Pause.
        if not self.transport.playing:
            start=max(0,min(self.play_anchor,self.project.end-1))
            self.playhead=start;self.show_cursor(start)
            for roll in self.editing_rolls():roll.ensure_tick(start)
            if self.workspace=='score':self.score_view.locate_tick(start)
            return
        loop_start,end=self.loop_bounds()
        start=self.play_anchor if loop_start<=self.play_anchor<end else loop_start
        try:
            self.start_project_playback(start)
            self.transport_active=True;self.playhead=start;self.show_cursor(start);self.update_transport_buttons()
        except Exception as exc:QMessageBox.warning(self,tr('播放不可用'),tr(str(exc)))
    def rewind(self):self.return_to_start()
    def return_to_start(self):
        self.stop();self.seek(0);self.roll.ensure_tick(0)
        if self.workspace=='score':self.score_view.locate_bar(0)
    def play_from(self,tick):
        self.seek(tick)
        if not self.transport.playing:self.toggle_play()

    def seek(self,tick):
        playing=self.transport.playing
        self.playhead=max(0,min(tick,self.project.end-1));self.play_anchor=self.playhead
        if playing:
            try:
                self.start_project_playback(self.playhead)
                self.transport_active=True;self.update_transport_buttons()
            except Exception as exc:self.stop();self.status_message(str(exc))
        self.show_cursor(self.playhead)
        self.status_message(tr('定位：第 {0} 小节 · Space 播放 / 暂停', self.project.measure_at(self.playhead) + 1))

    def playback_tick(self):
        if self.transport.playing:
            tick=self.transport.position();self.playhead=tick;self.roll.play_tick=tick
            self.follow_views(tick)
            self.show_cursor(tick)
        elif self.transport_active:self.stop_to_anchor()

    def maybe_save(self):
        if not self.dirty:return True
        result=QMessageBox.question(self,tr('保存修改'),tr('当前作品有未保存的修改。'),QMessageBox.StandardButton.Save|QMessageBox.StandardButton.Discard|QMessageBox.StandardButton.Cancel)
        return self.save() if result==QMessageBox.StandardButton.Save else result==QMessageBox.StandardButton.Discard

    def replace_project(self,p,path=None):
        if self.drum_window:self.drum_window.hide()
        self.drum_lane.selected.clear()
        self.drum_lane.anchor=None
        self.drum_lane.cursor=0
        self.score_view.canvas.clear_layout()
        if not p.chords:p.fill_chord_gaps()
        p.rescan_harmony()
        self.switch_melody_track(0);self.melody_track_state.clear()
        for roll in self.editing_rolls():roll.previous_duration=None;roll.previous_note_id=''
        self.clear_chord_move_session()
        self.loop.setChecked(False);self.loop_range=None;self.sync_loop_range()
        self.commit_volume()
        self.stop();self.project=p;self.path=Path(path) if path else None;self.dirty=False;self.undo_history.clear();self.redo_history.clear();self.playhead=0;self.play_anchor=0;self.roll.cursor_tick=0;self.logic_panel.reset();self.roll.selection=[[0,p.measures[0].ticks]];self.refresh();self.roll.center_pitch(p.context_at(0).tonic+6)
        for panel in self.lyric_panels.values():panel.reset_project()
        if self.workspace=='score':
            if p.notation.get('font_layout_version')!=45:self.prepare_score_font()
            self.prepare_recommended_score_font()
            self.score_view.canvas.rebuild(self.project)

    @staticmethod
    def blank_project():
        return Project(title=tr('未命名作品'))

    def new(self):
        if self.maybe_save():self.replace_project(self.blank_project())

    def load_demo(self):
        if self.maybe_save():self.replace_project(demo_project())

    def open(self, *, path=None):
        if not self.maybe_save():return
        if path is None:
            path,_=QFileDialog.getOpenFileName(self,tr('打开项目'),str(self.path.parent if self.path else Path(self.last_project_dir)),tr('伶风工程 (*.lfs *.leadsheet)'))
        if path:
            try:self.replace_project(Project.load(path),path);self.last_project_dir=str(Path(path).parent);self.save_preferences()
            except Exception as exc:QMessageBox.warning(self,tr('无法打开'),tr(str(exc)))

    def save(self,save_as=False):
        self.commit_volume()
        path=self.path
        if path is not None and path.suffix.lower()!='.lfs':path=path.with_suffix('.lfs')
        if path is None or save_as:
            name,_=QFileDialog.getSaveFileName(self,tr('保存项目'),str(path or Path(self.last_project_dir)/(safe_name(self.project.title)+'.lfs')),tr('伶风工程 (*.lfs)'))
            if not name:return False
            path=Path(name)
            if path.suffix.lower()!='.lfs':path=path.with_suffix('.lfs')
        try:self.project.save(path)
        except Exception as exc:QMessageBox.warning(self,tr('保存失败'),tr(str(exc)));return False
        self.path=path;self.last_project_dir=str(path.parent);self.save_preferences();self.dirty=False;self.refresh();self.status_message(tr('已保存：{0}', path));return True

    def recover_save(self):
        if self.dirty:
            try:
                folder=user_data_dir();folder.mkdir(parents=True,exist_ok=True);self.project.save(folder/'recovery.lfs')
            except OSError:pass

    def restore_recovery(self):
        path=user_data_dir()/'recovery.lfs'
        if path.exists() and self.maybe_save():
            try:self.replace_project(Project.load(path));self.dirty=True;self.refresh()
            except Exception as exc:QMessageBox.warning(self,tr('恢复失败'),tr(str(exc)))
        elif not path.exists():self.status_message(tr('暂无自动保存。编辑后每30秒保存一次恢复副本。'))

    def populate_export_menu(self,menu):
        for label,kind in [('PDF 乐谱…','pdf'),('MusicXML…','musicxml')]:
            menu.addAction(tr(label),lambda checked=False,k=kind:self.open_export(k))
        menu.addAction(tr('ABC…'),self.export_abc)
        menu.addSeparator()
        menu.addAction(tr('MIDI…'),lambda:self.open_export('midi'))
        menu.addAction(tr('MP3…'),lambda:self.open_export('mp3'))
        menu.addAction(tr('DAW 迁移包…'),self.save_daw_bundle)

    def export_abc(self):
        from lingfeng.music.abc_export import write_abc
        from lingfeng.ui.abc_export_dialog import AbcExportDialog
        dialog=AbcExportDialog(self.project,self)
        if dialog.exec()!=QDialog.DialogCode.Accepted:return
        path,_=QFileDialog.getSaveFileName(self,tr('导出 ABC'),str(documents_dir()/(safe_name(self.project.title)+'.abc')),tr('ABC 文件 (*.abc)'))
        if not path:return
        if Path(path).suffix.lower()!='.abc':path+='.abc'
        try:write_abc(self.project,path,**dialog.value())
        except (OSError,ValueError) as exc:QMessageBox.warning(self,tr('导出 ABC'),tr(str(exc)));return
        self.status_message(tr('已导出 ABC'))

    def open_export(self,format,which='both'):
        from lingfeng.ui.export_dialog import ExportDialog
        self.stop();self.transport.cancel_auditions()
        ExportDialog(self,format,which).exec()

    def save_pdf(self):self.open_export('pdf')

    def save_midi(self,which='both'):self.open_export('midi',which)

    def save_daw_bundle(self):
        from lingfeng.ui.track_picker import TrackPicker
        dialog=QDialog(self);dialog.setWindowTitle(tr('导出 DAW 迁移包'))
        layout=QVBoxLayout(dialog);picker=TrackPicker(self.project,parent=dialog,drums=True);layout.addWidget(picker)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(buttons);buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject)
        picker.changed.connect(lambda:buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(picker.roles())))
        if dialog.exec()!=QDialog.DialogCode.Accepted:return
        name,_=QFileDialog.getSaveFileName(self,tr('导出 DAW 迁移包'),str(documents_dir()/(safe_name(self.project.title)+'-DAW.zip')),'ZIP (*.zip)')
        if not name:return
        try:export_daw_bundle(self.project,name,which=picker.roles());self.status_message(tr('已导出含完整 MIDI、独立分轨与时间轴说明的 DAW 迁移包'))
        except Exception as exc:QMessageBox.warning(self,tr('迁移包导出失败'),tr(str(exc)))

    def help(self):
        HelpDialog(self).exec()

    def open_settings(self,category=None,geometry=None):
        from lingfeng.ui.settings_dialog import SettingsDialog
        if self.settings_dialog is None:
            dialog=SettingsDialog(self,self.settings_menu,category=category)
            self.settings_dialog=dialog
            dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            dialog.finished.connect(lambda _:setattr(self,'settings_dialog',None))
            if geometry is not None:dialog.restoreGeometry(geometry)
            dialog.open()
        else:
            if category:self.settings_dialog.select_category(category)
            self.settings_dialog.raise_()
            self.settings_dialog.activateWindow()

    def edit_setting(self,dialog,apply):
        if self.settings_dialog is not None:
            self.settings_dialog.edit(dialog,apply)
        elif dialog.exec()==QDialog.DialogCode.Accepted:
            apply()

    def chord_preferences(self):
        from lingfeng.ui.chord_settings_dialog import ChordSettingsDialog
        from lingfeng.platform.chord_preferences import set_preferences, settings_dict
        dialog=ChordSettingsDialog(self)
        def apply():
            set_preferences({**settings_dict(),**dialog.value()});self.save_preferences()
        self.edit_setting(dialog,apply)

    def chord_scan_preferences(self):
        from lingfeng.ui.chord_settings_dialog import ChordScanDialog
        from lingfeng.platform.chord_preferences import set_chord_scan_ranges
        dialog = ChordScanDialog(self)
        def apply():
            set_chord_scan_ranges(dialog.value())
            self.project.rescan_harmony()
            canvas = self.score_view.canvas
            if self.workspace == 'score' and canvas.layout is not None:
                canvas.project.rescan_harmony()
                canvas.rebuild(canvas.project)
            self.refresh(score_spellings=True)
            self.save_preferences()
        self.edit_setting(dialog, apply)

    def chord_degree_shortcuts(self):
        from lingfeng.ui.chord_settings_dialog import ChordDegreeShortcutsDialog
        from lingfeng.platform.chord_preferences import set_degree_chord_sizes
        dialog=ChordDegreeShortcutsDialog(self)
        def apply():
            set_degree_chord_sizes(dialog.value());self.save_preferences()
        self.edit_setting(dialog,apply)

    def context_menu_preferences(self):
        from lingfeng.ui.context_menu_settings_dialog import ContextMenuSettingsDialog
        from lingfeng.platform.context_menu_preferences import set_preferences
        dialog=ContextMenuSettingsDialog(self)
        def apply():
            set_preferences(dialog.value());self.save_preferences()
        self.edit_setting(dialog,apply)

    def velocity_preferences(self):
        from lingfeng.audio.velocity import options, set_options
        from lingfeng.platform.chord_preferences import set_preferences, settings_dict
        from lingfeng.ui.velocity_dialog import DynamicsSettingsDialog
        dialog=DynamicsSettingsDialog(options(),self.project.audio['chords'],self)
        def apply():
            values=dialog.value()
            set_preferences({**settings_dict(),**values});set_options(values['chord_velocity_options']);self.save_preferences()
        self.edit_setting(dialog,apply)

    def chord_library(self,kind):
        from lingfeng.ui.chord_library import ChordLibraryDialog
        ChordLibraryDialog(self,kind).exec()

    def drum_pattern_library(self):
        from lingfeng.ui.drum_pattern_manager import DrumPatternManager
        DrumPatternManager(self).exec()

    def progression_settings(self,query='',source=None,ids=None):
        from lingfeng.ui.progression_dialogs import ProgressionManagerDialog
        from lingfeng.platform.chord_preferences import display_context
        parent=source.window() if source is not None else self
        from lingfeng.music.progressions import selection_root_query
        tick=min((c.start for c in self.project.chords if c.id in (ids or set())),default=self.playhead)
        context=display_context(self.project.context_at(tick))
        factory=(lambda t:selection_root_query(self.project,ids,t)) if ids else None
        dialog=ProgressionManagerDialog(self.progression_presets,parent,query=query,tonic=context.tonic,mode=context.mode,query_factory=factory)
        def apply():
            self.progression_presets=dialog.value();self.save_preferences()
        self.edit_setting(dialog,apply)
        if source is not None:self.restore_dialog_origin(parent,source)

    def preview_progressions(self):
        from lingfeng.ui.section_progression_dialog import SectionProgressionDialog
        dialog=SectionProgressionDialog(self.project,self.capture_progression,self)
        if dialog.exec()==QDialog.DialogCode.Accepted and dialog.jump_bar is not None:
            self.jump_to_project_bar(dialog.jump_bar,dialog.jump_offset)

    def jump_to_project_bar(self,bar,offset=0):
        if self.workspace=='score':
            canvas=self.score_view.canvas
            if canvas.layout is None or canvas.project.starts!=self.project.starts:canvas.rebuild(self.project)
            self.seek(self.project.starts[bar]+offset)
            self.score_view.locate_bar(bar)
        else:
            self.docked_roll().jump_to_measure(bar,offset)

    def search_progressions(self,ids,source=None):
        from lingfeng.music.progressions import selection_root_query
        try:query=selection_root_query(self.project,ids)
        except ValueError as exc:self.status_message(str(exc));return
        self.progression_settings(query,source or self.active_roll(),ids)

    def apply_progression(self,cid,source):
        from lingfeng.ui.progression_dialogs import ProgressionDialog
        from lingfeng.music.progressions import apply
        dialog=ProgressionDialog(self.project,cid,self.progression_presets,self)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            ids=[]
            if self.mutate(tr('已应用和弦进行'),lambda p:ids.extend(apply(p,cid,**dialog.value())),source=source):self.chord_selection(set(ids),source)

    def capture_progression(self,ids,*,parent=None,context_tick=None,bounds=None):
        from lingfeng.music.progressions import presets
        from lingfeng.ui.progression_dialogs import CaptureProgressionDialog
        if parent is None:parent,_=self.edit_dialog_origin()
        try:dialog=CaptureProgressionDialog(self.project,ids,parent,context_tick=context_tick,bounds=bounds)
        except ValueError as exc:self.status_message(str(exc));return False
        if dialog.exec()==QDialog.DialogCode.Accepted:
            self.progression_presets=presets([*presets(self.progression_presets),dialog.value()])
            self.save_preferences();self.status_message(tr('已保存和弦进行预设'))
            return True
        return False

    def color_settings(self):
        dialog=ColorSettingsDialog(self)
        if dialog.exec()==QDialog.DialogCode.Accepted:set_roll_palettes(dialog.values);self.save_preferences()

    def score_command(self,command,payload):
        if command.startswith('compress:') or command=='expand':return
        if command=='remove_structure' and payload.get('key',(None,))[0]!='symbols':return
        if not self.score_structure_current():return
        bars=payload['bars'];ranges=payload['ranges']
        if command=='delete_bars':self.delete_measures(bars);return
        def operation(p):
            if command=='force_row':
                if not forced_row_allowed(p,bars,self.score_view.canvas.layout.systems):raise ValueError(tr('需要连续小节，且选区从当前谱行开头开始。'))
                apply_forced_row(p,bars)
            elif command=='auto_rows':
                p.notation['forced_rows']=[r for r in p.notation.get('forced_rows',[]) if not set(bars)&set(range(*r))]
                p.notation['forced_row_fonts']=[r for r in p.notation.get('forced_row_fonts',[]) if not set(bars)&set(range(r[0],r[1]))]
            elif command.startswith('compress:'):add_compression(p,bars,command.split(':')[1])
            elif command=='expand':p.notation['compressions']=[c for c in p.notation.get('compressions',[]) if not set(bars)&set(range(c['start'],c['end']))]
            elif command.startswith('symbol:'):
                if len(ranges)!=1:raise ValueError(tr('请选择连续的小节或拍。'))
                add_annotation(p,command.split(':')[1],*ranges[0])
            elif command=='slur':
                from lingfeng.engraving.presentation import add_slur
                add_slur(p,payload.get('note_ids',[]))
            elif command=='clear_symbols':p.notation['symbols']=[item for item in p.notation.get('symbols',[]) if not any(item['start']<b and a<item['end'] for a,b in ranges)]
            elif command=='remove_structure':
                key,index=payload['key']
                if key in ('compressions','symbols') and 0<=index<len(p.notation.get(key,[])):p.notation[key].pop(index)
            if command in ('force_row','auto_rows'):self.apply_recommended_score_font(p)
        self.mutate(tr('已更新谱面排版与符号，演奏时间线保持不变'),operation)

    def score_structure_current(self):
        canvas=self.score_view.canvas
        if canvas.layout is not None and canvas.project.starts!=self.project.starts:
            self.status_message(tr('小节结构已改变，请重新切入制谱模式同步后操作。'));return False
        return True

    def closeEvent(self,event):
        if self.maybe_save():
            self.midi_input.close()
            self.transport.close()
            if self.drum_window:self.drum_window.hide()
            for pane in (self.melody_window,self.harmony_window,self.score_tools,*self.score_floats.values(),*self.melody_floats.values()):pane.hide()
            event.accept()
        else:event.ignore()


def run(path=None):
    app=QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName('Lingfeng');app.setApplicationDisplayName('伶风 Lingfeng — For Pop Music');app.setFont(QFont('Microsoft YaHei',9));app.setStyle('Fusion');app.setStyleSheet(STYLE)
    from lingfeng.platform.preferences import load_preferences
    set_language(load_preferences(user_data_dir()).get('language'))
    project=Project.load(path) if path else None
    window=MainWindow(project)
    if path:window.path=Path(path)
    window.show()
    return app.exec()
