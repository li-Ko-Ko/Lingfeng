"""Independent percussion editor sharing the project's transport and time ruler."""
from dataclasses import replace
from math import ceil

from PySide6.QtCore import QPoint, Qt, QSignalBlocker, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QComboBox, QLabel, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

from lingfeng.audio.events import DRUM_DEVICE
from lingfeng.audio.playback import ProcessRouter
from lingfeng.audio.transport import Transport
from lingfeng.music.drums import has_drawn_performance, pattern_for_block, reusable_pattern
from lingfeng.music.model import Context, DrumBlock, DrumHit, Measure, PPQ, Project, pitch_name
from lingfeng.music.percussion import KIT_LABELS
from lingfeng.music.drum_edit import edit_drum_hits, performed_hits
from lingfeng.platform.i18n import tr, tr_en
from lingfeng.ui.flow_layout import FlowLayout
from lingfeng.ui.controls import GridSelector, SizeControl
from lingfeng.ui.panes import FloatingPane, RollTransport, RollVolumeControls
from lingfeng.ui.drum_grid import DrumGrid
from lingfeng.ui.drum_pattern_picker import GroupedKitCombo
from lingfeng.ui.drum_velocity import DrumVelocityLane
from lingfeng.ui.theme import color


COMMON_PITCHES={36,37,38,42,46,45,48,49,51}


def kit_name(pitch):
    return tr_en(KIT_LABELS[pitch-35]) if 35<=pitch<35+len(KIT_LABELS) else f'MIDI {pitch}'


def kit_label(pitch):
    return f'{pitch} · {pitch_name(pitch)}  {kit_name(pitch)}'


class DrumRoll(FloatingPane):
    kit_name=staticmethod(kit_name)
    kit_label=staticmethod(kit_label)

    def __init__(self,owner):
        super().__init__(tr('节奏卷帘'),owner,'drums')
        self.title_bar.dock.hide()
        body=QWidget();self.setWidget(body)
        self.block_id=None;self.extra_pitches=set();self.selection=None
        self.pitches=[];self.shown_project=None
        self.preview_frame_tick=None
        self.transport=Transport(self)
        self.transport.hidden_drum_pitches=owner.transport.hidden_drum_pitches
        # The preview must not open or reprogram the project's pitched MIDI devices.
        self.transport.router_opener=lambda settings:ProcessRouter({'drums':settings.get('drums',dict(device=DRUM_DEVICE,program=0))},language=owner.language)
        self.transport.error.connect(self.audio_error)
        self.timer=QTimer(self);self.timer.setInterval(30);self.timer.timeout.connect(self.update_cursor)
        layout=QVBoxLayout(body);layout.setContentsMargins(2,2,2,2);layout.setSpacing(3)
        self.transport_controls=RollTransport(owner);layout.addWidget(self.transport_controls)
        self.play_button=self.transport_controls.play
        self.bpm=self.transport_controls.bpm
        self.bpm.setKeyboardTracking(False)
        self.transport_controls.follow.setChecked(owner.follow_playhead.isChecked())
        self.transport_controls.follow.toggled.connect(owner.follow_playhead.setChecked)
        owner.follow_playhead.toggled.connect(self.transport_controls.follow.setChecked)
        options=self.transport_controls.options.menu()
        options.addAction(owner.drum_velocity_action)
        self.step=GridSelector()
        self.grid=DrumGrid(self)
        self.velocity_lane=DrumVelocityLane(self)
        from lingfeng.ui.drum_editor_timeline import DrumEditorTimeline
        self.arrangement=DrumEditorTimeline(self)
        self.lane_action=options.addAction(tr('显示节奏轨'))
        self.lane_action.setCheckable(True);self.lane_action.setChecked(owner.drum_roll_lane_visible)
        self.arrangement.set_lane_visible(owner.drum_roll_lane_visible)
        self.lane_action.toggled.connect(self.set_lane_visible)
        self.edit_toolbar=QWidget();tools=FlowLayout(self.edit_toolbar)
        tools.setContentsMargins(3,0,3,0);layout.addWidget(self.edit_toolbar)
        self.tool=QComboBox()
        for label,key in [('智能工具','smart'),('绘制工具','draw')]:self.tool.addItem(tr(label),key)
        tools.addWidget(self.tool)
        self.step.currentIndexChanged.connect(lambda _:self.grid.viewport().update())
        tools.addWidget(QLabel(tr('网格')));tools.addWidget(self.step)
        self.kit=GroupedKitCombo(tr);self.kit.addItem(tr('添加鼓件…'),None)
        for pitch in reversed(range(35,35+len(KIT_LABELS))):self.kit.addItem(kit_label(pitch),pitch)
        self.kit.activated.connect(self.add_kit_row);tools.addWidget(self.kit)
        tools.addWidget(QLabel(tr('力度')))
        self.velocity=QSpinBox();self.velocity.setRange(1,127);self.velocity.setValue(90)
        self.velocity.setKeyboardTracking(False);self.velocity.valueChanged.connect(self.change_velocity)
        tools.addWidget(self.velocity)
        self.row_size=SizeControl(self.grid.row_height,18,80)
        self.row_size.valueChanged.connect(self.grid.set_row_height)
        tools.addWidget(QLabel(tr('行高')));tools.addWidget(self.row_size)
        for sign,factor,label in [('−',1/1.2,'缩小'),('+',1.2,'放大')]:
            button=QPushButton(sign);button.setFixedWidth(30);button.setToolTip(tr(label))
            button.clicked.connect(lambda checked=False,f=factor:self.grid.zoom_at(f));tools.addWidget(button)
        tools.addStretch()
        layout.addWidget(self.arrangement)
        layout.addWidget(self.grid,1)
        layout.addWidget(self.velocity_lane)
        self.refresh_display()
        self.error_label=QLabel();self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label);self.error_label.hide()
        self.volume_controls=RollVolumeControls(owner)
        self.volume_controls.set_mixer_visible(owner.visibility_actions['volume'].isChecked())
        layout.addWidget(self.volume_controls)
        self.shortcuts={};self.velocity_shortcuts={}
        for command,slot in [('undo',owner.undo),('redo',owner.redo),('redo_alt',owner.redo),('save',owner.save),
                             ('play',owner.toggle_play),('replay',owner.replay),('beginning',owner.return_to_start),
                             ('toggle_tool',lambda:self.tool.setCurrentIndex(1-self.tool.currentIndex())),
                             ('smart',lambda:self.tool.setCurrentIndex(self.tool.findData('smart'))),
                             ('draw',lambda:self.tool.setCurrentIndex(self.tool.findData('draw'))),
                             ('grid_triplet',lambda:self.step.set_triplet(not self.step.triplet)),
                             ('copy_selection',self.grid.copy_hits),('cut_selection',lambda:self.grid.copy_hits(True)),
                             ('paste_selection',self.grid.paste_hits),('select_all',self.grid.select_all),
                             ('delete',self.remove_hit),('delete_alt',self.remove_hit)]:
            parent=self.grid if command in ('delete','delete_alt','copy_selection','cut_selection','paste_selection','select_all') else self
            shortcut=QShortcut(parent)
            if parent is self.grid:shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(slot);self.shortcuts[command]=shortcut
            if parent is self.grid:
                lane_shortcut=QShortcut(self.velocity_lane)
                lane_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
                lane_shortcut.activated.connect(slot);self.velocity_shortcuts[command]=lane_shortcut
        self.update_shortcuts()
        self.setFloating(True)
        self.resize(1050,620)

    def set_lane_visible(self,visible):
        self.owner.drum_roll_lane_visible=bool(visible)
        self.arrangement.set_lane_visible(visible)
        self.owner.save_preferences()

    def update_shortcuts(self):
        for command,shortcut in (*self.shortcuts.items(),*self.velocity_shortcuts.items()):
            sequence=self.owner.keybindings.get(command,'')
            shortcut.setKey(QKeySequence(sequence));shortcut.setEnabled(bool(sequence))

    def refresh_display(self):
        self.velocity_lane.setVisible(self.owner.drum_velocity_visible)
        self.grid.viewport().update();self.velocity_lane.update()

    def block(self):
        return self.owner.drum_lane.block(self.block_id)

    def load_block(self,block_id):
        changed=self.block_id!=block_id
        if changed:
            self.selection=None;self.extra_pitches.clear();self.grid.selected.clear()
        self.block_id=block_id
        self.refresh()
        if changed and (block:=self.block()):self.grid.ensure_project(block.start)

    def refresh(self,*args):
        self.velocity_lane.cancel()
        project=self.owner.project
        hits=self.grid.hits if project is self.shown_project else performed_hits(project)
        self.shown_project=project
        block=self.block()
        pattern=pattern_for_block(project,block) if block else None
        source_pitches={h.pitch for h in pattern.hits} if pattern else set()
        self.pitches=sorted(COMMON_PITCHES|self.extra_pitches|source_pitches|{p for t,p in hits},reverse=True)
        self.grid.set_pattern(block,pattern,hits)
        if self.selection:
            if self.selection[0]>=project.end or self.selection[1] not in self.pitches:self.selection=None
            else:self.select_cell(self.selection)
        self.arrangement.refresh();self.sync_cycle_preview()
        self.transport_controls.tempo_control.sync(project)

    def select_cell(self,cell):
        self.selection=cell
        hit=self.grid.hits.get(cell)
        if hit:
            with QSignalBlocker(self.velocity):self.velocity.setValue(hit.velocity)

    def add_kit_row(self,index):
        pitch=self.kit.itemData(index)
        if pitch is None:return
        self.extra_pitches.add(pitch);self.selection=(self.selection[0] if self.selection else 0,pitch)
        self.kit.setCurrentIndex(0);self.refresh()
        if self.grid.row_y(pitch)<0 or self.grid.row_y(pitch)+self.grid.row_height>self.grid.viewport().height():
            self.grid.verticalScrollBar().setValue(self.pitches.index(pitch)*self.grid.row_height)

    def change_hits(self,removed,added):
        edits=edit_drum_hits(self.owner.project,removed,added,self.tool.currentData()=='smart',
                             self.owner.drum_lane.arrangement())
        if not edits:return
        self.error_label.hide()
        if added:self.selection=(added[0].start,added[0].pitch)
        def apply(project):
            blocks={b.id:b for b in project.drum_blocks}
            blocks.update({b.id:b for b in edits})
            project.drum_blocks=sorted(blocks.values(),key=lambda b:b.start)
        if self.owner.mutate(tr('编辑鼓点'),apply,source='drum_roll'):
            self.grid.selected={(h.start,h.pitch) for h in added if (h.start,h.pitch) in self.grid.hits}
            self.grid.update_selection()

    def write_hits(self,command,cell=None):
        cell=self.selection if cell is None else cell
        if not cell:return
        if cell in self.grid.hits:self.change_hits({cell},[])
        elif command=='toggle':self.change_hits(set(),[DrumHit(*cell,self.velocity.value())])

    def toggle_hit(self):self.write_hits('toggle')

    def remove_hit(self):
        if self.grid.selected:self.change_hits(self.grid.selected,[])
        else:self.write_hits('remove')

    def change_velocity(self,value):
        keys=self.grid.selected or {self.selection}
        self.change_hits(set(),[replace(self.grid.hits[k],velocity=value) for k in sorted(k for k in keys if k in self.grid.hits)])

    def audition_pitch(self,pitch):
        project=self.owner.project
        self.error_label.hide()
        try:
            self.transport.configure(project.audio)
            self.transport.set_volumes(dict(project.volumes,drums=project.drum_volume))
            self.transport.audition([pitch],allow_during_playback=True,role='drums')
        except (RuntimeError,OSError) as exc:self.audio_error(str(exc))

    def audio_error(self,message):
        self.stop_preview()
        self.show_error(message)

    def show_error(self,message):
        self.error_label.setText(tr(message));self.error_label.show()
        self.owner.status_message(tr(message))

    def preview_project(self):
        block=self.block();project=self.owner.project
        pattern=reusable_pattern(project,block)
        bar=Measure(pattern.numerator,pattern.denominator)
        speed=1 if has_drawn_performance(block) else block.speed
        length=ceil(pattern.bars*bar.ticks/speed)
        count=ceil(length/bar.ticks)
        loop=DrumBlock(0,length,'',hits=pattern.hits,bars=pattern.bars,speed=speed)
        preview=Project(bpm=project.bpm,measures=[bar]*count,contexts=[Context(0,count*bar.ticks)],
                        drum_blocks=[loop],audio=project.audio,drum_volume=project.drum_volume)
        return preview,length

    def play_cycle(self,revise=False):
        self.error_label.hide()
        try:
            project,end=self.preview_project()
            if not project.drum_blocks[0].hits:
                self.stop_preview()
                return
            block=self.block()
            self.preview_origin=(self.owner.project.starts[self.owner.project.measure_at(block.start)]
                                 if has_drawn_performance(block) else self.grid.origin)
            if revise:
                self.transport.requested_bounds=(True,0,end)
                self.transport.revise(project)
            else:self.transport.play(project,start=0,end=end,loop=True,melody=False,harmony=False,loop_start=0)
        except (ValueError,RuntimeError,OSError) as exc:
            self.audio_error(str(exc));return
        self.timer.start()
        self.update_cursor()

    def sync_cycle_preview(self):
        enabled=bool(self.block() and not self.owner.transport.playing)
        if self.transport.playing:
            if enabled:self.play_cycle(revise=True)
            else:self.stop_preview()

    def preview_tick(self):
        # The project clock was sampled by show_cursor; the local loop by update_cursor.
        return self.owner.main_roll.cursor_tick if self.preview_frame_tick is None else self.preview_frame_tick

    def paint_playhead(self,painter,surface):
        viewport=self.grid.viewport()
        x=round(self.grid.project_x(self.preview_tick()))
        if not self.grid.gutter_width<=x<viewport.width():return
        if surface is not viewport:
            x+=viewport.mapTo(self,QPoint()).x()-surface.mapTo(self,QPoint()).x()
        painter.fillRect(x-1,0,2,surface.height(),color('#D15F49'))

    def update_cursor(self):
        if not self.transport.playing:self.stop_preview()
        else:
            self.preview_frame_tick=self.preview_origin+self.transport.position()
            self.arrangement.redraw_cursor()

    def stop_preview(self):
        self.timer.stop()
        self.transport.close()
        self.preview_frame_tick=None
        self.arrangement.redraw_cursor()

    def hideEvent(self,event):
        if hasattr(self,'grid'):self.stop_preview()
        super().hideEvent(event)

    def closeEvent(self,event):
        self.floating_visible=False
        self.hide()
        event.ignore()

    def showEvent(self,event):
        self.floating_visible=True
        super().showEvent(event)
        from lingfeng.ui.windowing import theme_frame
        theme_frame(self)
