"""Project chord and accompaniment libraries with a searchable tag index."""
import re
from dataclasses import replace
from types import SimpleNamespace

from PySide6.QtCore import QSignalBlocker, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox,QDialog,QDialogButtonBox,QFormLayout,QHBoxLayout,QHeaderView,
                               QLabel,QLineEdit,QMessageBox,QPushButton,QSpinBox,QTableWidget,
                               QTableWidgetItem,QVBoxLayout,QWidget)

from lingfeng.music.chord_library import (LIBRARY_MODES,ChordPreset,RhythmPreset,RhythmStroke,apply_preset,built_in_chords,
        built_in_rhythms,capture_chord,capture_bar_rhythm,render_rhythm,save_preset,validate_library)
from lingfeng.music.catalog_tags import parse_tags, set_catalog_tags, unique_tags
from lingfeng.music.chord_operations import quality_items
from lingfeng.music.texture_catalog import ALL_METERS, TEXTURES, preview_meter
from lingfeng.music.chord_aliases import aliases_for
from lingfeng.music.model import FLAT
from lingfeng.platform.chord_preferences import add_named_quality, custom_aliases, set_quality_aliases
from lingfeng.music.model import Chord,Measure,Note,PATTERNS,PPQ,SHARP,pitch_name,uid
from lingfeng.music.model import MODE_KEY_LABELS, MODE_NAMES_ZH
from lingfeng.platform.i18n import tr
from lingfeng.ui.catalog_index import CatalogIndex
from lingfeng.ui.pattern_preview import PatternPreview


def _button(text,slot,layout):
    button=QPushButton(tr(text))
    button.clicked.connect(slot)
    layout.addWidget(button)
    return button


def _tag_label(tag):
    return tr(MODE_NAMES_ZH.get(tag,tag))


class ChordLibraryDialog(QDialog):
    def __init__(self,owner,kind,*,target_id=None,source=None):
        super().__init__(source.window() if source is not None else owner)
        self.owner=owner
        self.origin=source
        self.kind=kind
        self.is_chords=kind=='chords'
        self.library_attr='chord_presets' if self.is_chords else 'chord_rhythm_presets'
        self.setWindowTitle(tr('管理和弦' if self.is_chords else '管理和弦节奏型'))
        self.resize(920,710)
        layout=QVBoxLayout(self)
        top=QFormLayout()
        layout.addLayout(top)
        self.target=QComboBox()
        top.addRow(tr('目标和弦块'),self.target)
        if not self.is_chords:
            self.meter_filter=QComboBox()
            self.meter_filter.addItem(tr('全部拍号'),None)
            self.meter_filter.addItem(tr('跟随目标小节'),'target')
            for n,d in sorted(ALL_METERS,key=lambda m:(m[1],m[0])):
                self.meter_filter.addItem(f'{n}/{d}',(n,d))
            top.addRow(tr('按拍号筛选'),self.meter_filter)
        self.tonic=QComboBox()
        if self.is_chords:
            self.tonic.addItem(tr('跟随目标小节'),None)
            for i,n in enumerate(SHARP):self.tonic.addItem(n,i)
            top.addRow(tr('调式主音'),self.tonic)
        body=QHBoxLayout()
        layout.addLayout(body,1)
        self.index=CatalogIndex()
        body.addWidget(self.index,2)
        edit=QWidget()
        body.addWidget(edit,3)
        fields=QVBoxLayout(edit)
        form=QFormLayout()
        fields.addLayout(form)
        self.name=QLineEdit()
        self.tag_edit=QLineEdit()
        self.tag_edit.setPlaceholderText(tr('多个标签用逗号分隔'))
        form.addRow(tr('名称'),self.name)
        self.factory_tags=QLabel()
        self.factory_tags.setWordWrap(True)
        self.factory_label=QLabel(tr('内置标签'))
        form.addRow(self.factory_label,self.factory_tags)
        tag_row=QHBoxLayout()
        tag_row.addWidget(self.tag_edit,1)
        self.tag_button=_button('保存标签',self.save_factory_tags,tag_row)
        form.addRow(tr('自定义标签'),tag_row)
        if self.is_chords:
            self.root=QComboBox()
            self.root.addItems(SHARP)
            self.quality=QComboBox()
            for code,label in quality_items():self.quality.addItem(label,code)
            self.bass=QComboBox()
            self.bass.addItem(tr('根音'),None)
            for i,n in enumerate(SHARP):self.bass.addItem(n,i)
            self.pitches=QLineEdit()
            form.addRow(tr('根音'),self.root)
            quality_row=QHBoxLayout()
            quality_row.addWidget(self.quality,1)
            _button('添加和弦性质…',self.add_quality,quality_row)
            form.addRow(tr('和弦性质'),quality_row)
            self.builtin_aliases=QLabel()
            self.builtin_aliases.setWordWrap(True)
            form.addRow(tr('内置识别别名'),self.builtin_aliases)
            aliases=QHBoxLayout()
            self.alias_edit=QLineEdit()
            self.alias_edit.setPlaceholderText(tr('输入性质后缀，多个别名用分号分隔'))
            aliases.addWidget(self.alias_edit)
            _button('保存别名',self.save_aliases,aliases)
            form.addRow(tr('自定义识别别名'),aliases)
            self.alias_status=QLabel()
            self.alias_status.setWordWrap(True)
            form.addRow(self.alias_status)
            self.quality.currentIndexChanged.connect(self.show_aliases)
            form.addRow(tr('低音'),self.bass)
            form.addRow(tr('声部音高（MIDI）'),self.pitches)
            self.voice_button=_button('由和弦性质填入音高',self.fill_pitches,fields)
            for combo in (self.root,self.quality,self.bass):combo.activated.connect(self.fill_pitches)
            fields.addStretch()
        else:
            self.generator=QComboBox()
            self.generator.addItem(tr('自定义击打'), '')
            for key,label in PATTERNS.items():self.generator.addItem(label,key)
            form.addRow(tr('节奏型'),self.generator)
            self.compatible_meters=QLabel()
            self.compatible_meters.setWordWrap(True)
            form.addRow(tr('适用拍号'),self.compatible_meters)
            self.length=QSpinBox()
            self.length.setRange(1,64*1000*PPQ)
            self.voices=QSpinBox()
            self.voices.setRange(1,88)
            form.addRow(tr('循环长度（tick）'),self.length)
            form.addRow(tr('声部数'),self.voices)
            self.events=QTableWidget(0,4)
            self.events.setHorizontalHeaderLabels([tr(s) for s in ('起点（tick）','时值（tick）','声部','力度')])
            self.events.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            fields.addWidget(self.events,1)
            tools=QHBoxLayout()
            fields.addLayout(tools)
            self.add_row=_button('添加击打',self.append_event,tools)
            self.remove_row=_button('删除击打',self.remove_event,tools)
            self.generator.currentIndexChanged.connect(self.update_event_controls)
            self.capture_preview=QLabel();self.capture_preview.setWordWrap(True);fields.addWidget(self.capture_preview)
        preview_row=QHBoxLayout();fields.addLayout(preview_row)
        self.preview_caption=QLabel();self.preview_caption.setWordWrap(True);preview_row.addWidget(self.preview_caption,1)
        self.listen_button=_button('试听',self.listen,preview_row)
        self.note_preview=PatternPreview();fields.addWidget(self.note_preview)
        legend=QLabel(self.note_preview.toolTip());legend.setWordWrap(True);fields.addWidget(legend)
        self.preview_chord=None;self.preview_transport=None
        self.preview_timer=QTimer(self);self.preview_timer.setSingleShot(True)
        self.preview_timer.timeout.connect(self.update_preview)
        signals=([self.pitches.textChanged] if self.is_chords else
                 [self.generator.currentIndexChanged,self.length.valueChanged,self.voices.valueChanged,self.events.itemChanged,
                  self.events.model().rowsRemoved,self.events.model().rowsInserted])
        for signal in signals:signal.connect(lambda *args:self.preview_timer.start(0))
        self.finished.connect(self.close_preview)
        self.source_button=_button('查看来源',self.open_source,fields)
        first=QHBoxLayout()
        layout.addLayout(first)
        self.capture_button=_button('从目标和弦块读取',self.capture_target,first)
        self.new_button=_button('保存为新预设',self.save_new,first)
        self.save_button=_button('保存修改',self.save_current,first)
        self.delete_button=_button('删除预设',self.delete_current,first)
        self.apply_button=_button('应用到目标和弦块',self.apply_current,first)
        close=QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        layout.addWidget(close)
        self.catalog={}
        self.draft=None
        self.index.selected.connect(self.select_item)
        self.target.currentIndexChanged.connect(self.refresh)
        if not self.is_chords:self.meter_filter.currentIndexChanged.connect(self.refresh)
        self.tonic.currentIndexChanged.connect(self.refresh)
        selected=set(getattr(owner.roll,'selected_chords',()))
        harmony=getattr(owner,'harmony_window',None)
        if harmony and harmony.isVisible():
            selected=set(harmony.roll.selected_chords) or selected
        chord=owner.project.chord_at(owner.playhead)
        preferred=next((c.id for c in owner.project.chords if c.id in selected),chord.id if chord else None)
        self.refresh_targets(target_id or preferred)
        self.refresh()

    def target_chord(self):
        return next((c for c in self.owner.project.chords if c.id==self.target.currentData()),None)

    def refresh_targets(self,preferred):
        project=self.owner.project
        with QSignalBlocker(self.target):
            self.target.clear()
            for c in project.chords:
                pos=project.measure_at(c.start)
                offset=c.start-project.starts[pos]
                self.target.addItem(f'{pos+1} + {offset} tick · {c.name}',c.id)
            self.target.setCurrentIndex(max(0,self.target.findData(preferred)))

    def refresh(self,*args,selected_id=None):
        project=self.owner.project
        chord=self.target_chord()
        tonic=self.tonic.currentData()
        if tonic is None:tonic=project.context_at(chord.start if chord else 0).tonic%12
        native=built_in_chords(tonic) if self.is_chords else built_in_rhythms()
        custom=getattr(project,self.library_attr)
        self.catalog={p.id:p for p in (*native,*custom)}
        self.custom_ids={p.id for p in custom}
        rows=[]
        tag_groups={tr(s):'预设来源' for s in ('工程预设','内置预设')}
        sources={entry.source.publisher for entry in TEXTURES.values()} if not self.is_chords else set()
        styles={'流行与舞曲','爵士常用','摇滚常用'}
        if not self.is_chords:styles.update(entry.style for entry in TEXTURES.values())
        meter=None if self.is_chords else self.meter_filter.currentData()
        if meter=='target':
            from lingfeng.music.rhythm import meters_in_span
            meters=meters_in_span(project,chord.start,chord.end) if chord else meters_in_span(project,0)
        else:meters={meter} if meter else set()
        for tag in {tag for p in native for tag in p.tags}:
            if tag in sources:family='预设来源'
            elif tag in LIBRARY_MODES:family='调式'
            elif tag in styles:family='风格'
            else:family='音乐特征'
            tag_groups[_tag_label(tag)]=family
        for p in self.catalog.values():
            if meters and p.pattern and not meters.issubset(TEXTURES[p.pattern].meters):continue
            own=p.id in self.custom_ids
            tags=tuple(p.tags) if own else (*[_tag_label(t) for t in p.tags],
                                            *project.catalog_tags.get(self.kind,{}).get(p.id,()))
            label=p.name
            if p.id.startswith('quality:'):
                symbol,_,quality=label.partition(' · ')
                label=symbol+' · '+tr(quality)
            keywords=[p.id,p.name,*p.tags]
            if self.is_chords:
                names=aliases_for(p.quality)+aliases_for(p.quality,custom=custom_aliases())
                keywords.extend(root+name for root in {SHARP[p.root],FLAT[p.root]} for name in names)
            for tag in p.tags:
                if tag in MODE_KEY_LABELS:
                    keywords.extend((MODE_KEY_LABELS[tag],MODE_NAMES_ZH[tag]))
            rows.append((p.id,label,(*tags,tr('工程预设' if own else '内置预设')),keywords))
        self.index.set_entries(rows,selected_id=selected_id,tag_groups=tag_groups)
        self.capture_button.setEnabled(bool(chord and chord.render_notes()))

    def select_item(self,key):
        self.draft=self.catalog.get(key)
        self.display(self.draft)

    def show_aliases(self):
        quality=self.quality.currentData()
        if quality is None:return
        self.builtin_aliases.setText(' · '.join(aliases_for(quality)) or '—')
        self.alias_edit.setText('; '.join(aliases_for(quality,custom=custom_aliases())))
        self.alias_status.hide()

    def add_quality(self):
        dialog=QDialog(self)
        dialog.setWindowTitle(tr('添加和弦性质'))
        form=QFormLayout(dialog)
        name=QLineEdit()
        degrees=QLineEdit()
        degrees.setPlaceholderText('1 3 5 9')
        form.addRow(tr('和弦名称后缀'),name)
        form.addRow(tr('相对根音的音级'),degrees)
        notice=QLabel()
        notice.setWordWrap(True)
        form.addRow(notice)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        form.addRow(buttons)
        def save():
            formula=degrees.text().strip().replace('♭','b').replace('♯','#')
            try:
                code=add_named_quality(name.text(),re.split(r'[\s,，]+',formula))
            except ValueError as error:
                notice.setText(tr(str(error)))
                return
            self.owner.save_preferences()
            with QSignalBlocker(self.quality):
                self.quality.clear()
                for key,label in quality_items():self.quality.addItem(label,key)
            self.refresh(selected_id='quality:'+code)
            self.quality.setCurrentIndex(self.quality.findData(code))
            self.fill_pitches()
            dialog.accept()
        buttons.accepted.connect(save)
        buttons.rejected.connect(dialog.reject)
        dialog.exec()

    def save_aliases(self):
        names=[word.strip() for word in re.split('[;；]',self.alias_edit.text()) if word.strip()]
        try:
            set_quality_aliases(self.quality.currentData(),names)
        except ValueError as error:
            self.alias_status.setText(str(error))
        else:
            self.owner.save_preferences()
            with QSignalBlocker(self.index):
                self.refresh(selected_id=self.index.current_id())
            self.show_aliases()
            self.alias_status.setText(tr('已保存此和弦性质的识别别名'))
        self.alias_status.show()

    def display(self,p):
        if not self.is_chords:self.capture_preview.clear()
        self.name.setText(p.name if p else '')
        factory=bool(p and p.id in self.catalog and p.id not in self.custom_ids)
        self.factory_tags.setText(' · '.join(_tag_label(t) for t in p.tags) if factory else '')
        self.factory_tags.setVisible(factory)
        self.factory_label.setVisible(factory)
        self.tag_button.setVisible(factory)
        tags=self.owner.project.catalog_tags.get(self.kind,{}).get(p.id,()) if factory else (p.tags if p else ())
        self.tag_edit.setText(', '.join(tags))
        if self.is_chords:
            self.root.setCurrentIndex(p.root if p else 0)
            self.quality.setCurrentIndex(self.quality.findData(p.quality if p else ''))
            self.show_aliases()
            self.bass.setCurrentIndex(self.bass.findData(p.bass if p else None))
            self.pitches.setText(' '.join(str(n) for n in p.pitches) if p else '')
        else:
            meters=TEXTURES[p.pattern].meters if p and p.pattern else ALL_METERS
            text=tr('全部拍号') if meters==ALL_METERS else ' · '.join(
                f'{n}/{d}' for n,d in sorted(meters,key=lambda m:(m[1],m[0])))
            self.compatible_meters.setText(text if p else '')
            self.generator.setCurrentIndex(self.generator.findData(p.pattern if p else ''))
            self.length.setValue(p.length if p and p.length else 4*PPQ)
            self.voices.setValue(p.voices if p else 1)
            self.events.setRowCount(0)
            for e in (p.events if p else ()):self.put_row(e)
            self.update_event_controls()
        mine=p is not None and p.id in self.custom_ids
        self.delete_button.setEnabled(mine)
        self.save_button.setEnabled(mine)
        self.source_button.setVisible(bool(p and p.source_url))
        if factory and not self.is_chords:
            source=TEXTURES[p.pattern].source
            self.source_button.setToolTip(f'{source.publisher} ({source.year})' if source.year else source.publisher)
        else:self.source_button.setToolTip('')
        chord=self.target_chord()
        compatible=True
        if chord and p and not self.is_chords and p.pattern:
            from lingfeng.music.rhythm import supports
            compatible=supports(p.pattern,self.owner.project,chord.start,chord.end)
        self.apply_button.setEnabled(bool(compatible and chord and p and (self.is_chords or (chord.render_notes() and (p.pattern or p.events)))))
        self.apply_button.setToolTip('' if compatible else tr('该节奏型不支持目标小节的拍号。'))
        self.update_preview()

    def update_preview(self):
        self.preview_timer.stop()
        if self.preview_transport:self.preview_transport.cancel_auditions()
        self.preview_chord=None
        target=self.target_chord()
        project=self.owner.project
        bar=project.measures[project.measure_at(target.start if target else 0)]
        meter=(bar.numerator,bar.denominator)
        notes=[];length=0;caption=''
        if self.draft:
            try:
                preset=replace(self.read_form('preview'),name='Preview')
                validate_library(SimpleNamespace(chord_presets=[preset] if self.is_chords else [],
                                                 chord_rhythm_presets=[] if self.is_chords else [preset]))
                if self.is_chords:
                    length=bar.ticks;notes=[Note(0,length,p,80) for p in preset.pitches]
                    caption=tr('和弦预览 · {0}', ' · '.join(pitch_name(p) for p in preset.pitches))
                else:
                    from lingfeng.music.rhythm import PATTERN_METERS, Rhythm, clipped_bar_events, rhythm_bar
                    chord=target if target and target.render_notes() else Chord(0,bar.ticks,60,'')
                    pitches=sorted({n.pitch for n in chord.render_notes()})
                    if preset.pattern:
                        available=PATTERN_METERS[preset.pattern]
                        if meter not in available:
                            meter=preview_meter(preset.pattern)
                            bar=Measure(*meter)
                        length=bar.ticks
                        events=clipped_bar_events(Rhythm(preset.pattern,tuple(pitches),chord.gate),length,
                                                  [rhythm_bar(bar)])
                        notes=[Note(t,d,p,chord.velocity_for_pitch(p,pitches)) for t,d,p in events]
                    else:
                        length=preset.length;notes=render_rhythm(preset,pitches,length)
                    caption=tr('节奏型预览 · {0} · {1}/{2} · {3} 次发音',chord.name,*meter,len(notes))
            except (ValueError,KeyError,IndexError):
                caption=tr('请补全有效的音高或击打数据以预览。')
        if notes:self.preview_chord=Chord(0,length,notes=notes)
        self.note_preview.set_music(notes,length,bar,{n.pitch:pitch_name(n.pitch) for n in notes},
                                    project.notation.get('beat_lines','grouped'))
        self.preview_caption.setText(caption);self.listen_button.setEnabled(bool(notes))

    def listen(self):
        self.update_preview()
        if not self.preview_chord:return
        from lingfeng.audio.transport import Transport
        if self.preview_transport is None:
            self.preview_transport=Transport(self)
            self.preview_transport.error.connect(self.owner.status_message)
        project=self.owner.project
        self.preview_transport.configure(project.audio)
        self.preview_transport.set_volumes(project.volumes)
        self.preview_transport.begin_chord_audition(self.preview_chord,project.bpm)
        self.preview_transport.end_audition(True)

    def close_preview(self,*args):
        self.preview_timer.stop()
        if self.preview_transport:self.preview_transport.close()

    def fill_pitches(self):
        from lingfeng.music.model import Chord
        c=Chord(0,PPQ,self.root.currentIndex(),self.quality.currentData(),self.bass.currentData())
        self.pitches.setText(' '.join(map(str,c.pitches)))

    def update_event_controls(self,*args):
        enabled=not self.generator.currentData()
        for w in (self.length,self.voices,self.events,self.add_row,self.remove_row):w.setEnabled(enabled)

    def put_row(self,e):
        row=self.events.rowCount()
        self.events.insertRow(row)
        for i,x in enumerate((e.start,e.duration,e.voice+1,e.velocity)):self.events.setItem(row,i,QTableWidgetItem(str(x)))

    def append_event(self):
        self.put_row(RhythmStroke(0,min(self.length.value(),PPQ),0))
        self.events.setCurrentCell(self.events.rowCount()-1,0)

    def remove_event(self):
        if self.events.currentRow()>=0:self.events.removeRow(self.events.currentRow())

    def capture_target(self):
        chord=self.target_chord()
        if chord is None:return
        if self.is_chords:
            self.draft=capture_chord(chord,chord.name)
        else:
            from lingfeng.music.cycles import cycle_summary
            try:
                self.draft,period,count=capture_bar_rhythm(self.owner.project,chord,tr('自定义节奏型'))
            except ValueError as exc:
                self.capture_preview.setText(tr(str(exc)));return
            self.display(self.draft)
            self.capture_preview.setText(cycle_summary(period,count));return
        self.display(self.draft)

    def read_form(self,key):
        tags=parse_tags(self.tag_edit.text())
        if self.draft and self.draft.id in self.catalog and self.draft.id not in self.custom_ids:
            tags=unique_tags([*[tr(t) for t in self.draft.tags],*tags])
        tags=tuple(tags)
        name=self.name.text().strip()
        url=self.draft.source_url if self.draft else ''
        if self.is_chords:
            try:pitches=tuple(sorted({int(n) for n in re.split(r'[\s,，]+',self.pitches.text().strip()) if n}))
            except ValueError as exc:raise ValueError('和弦预设音高无效。') from exc
            return ChordPreset(key,name,tags,self.root.currentIndex(),self.quality.currentData(),
                               self.bass.currentData(),pitches,url)
        pattern=self.generator.currentData()
        if pattern:return RhythmPreset(key,name,tags,pattern=pattern,source_url=url)
        events=[]
        for row in range(self.events.rowCount()):
            try:start,duration,voice,velocity=(int(self.events.item(row,i).text()) for i in range(4))
            except (ValueError,AttributeError) as exc:raise ValueError('和弦节奏预设数据无效。') from exc
            events.append(RhythmStroke(start,duration,voice-1,velocity))
        return RhythmPreset(key,name,tags,self.length.value(),self.voices.value(),tuple(events),source_url=url)

    def _save(self,key):
        try:item=self.read_form(key)
        except ValueError as exc:
            QMessageBox.warning(self,self.windowTitle(),tr(str(exc)))
            return
        if self.owner.mutate(tr('保存预设'),lambda p:save_preset(p,item),source=self.origin):
            self.refresh(selected_id=None if key in self.custom_ids else key)

    def save_new(self):self._save(uid())

    def save_factory_tags(self):
        if not self.draft or self.draft.id not in self.catalog or self.draft.id in self.custom_ids:return
        key=self.draft.id
        tags=parse_tags(self.tag_edit.text())
        if self.owner.project.catalog_tags.get(self.kind,{}).get(key,[])==tags:return
        if self.owner.mutate(tr('保存标签'),lambda p:set_catalog_tags(p,self.kind,key,tags),source=self.origin):
            self.refresh()

    def save_current(self):
        if self.draft and self.draft.id in self.custom_ids:self._save(self.draft.id)

    def delete_current(self):
        if not self.draft or self.draft.id not in self.custom_ids:return
        key=self.draft.id
        def remove(project):
            rows=getattr(project,self.library_attr)
            rows[:]=[p for p in rows if p.id!=key]
        if self.owner.mutate(tr('删除预设'),remove,source=self.origin):self.refresh()

    def apply_current(self):
        chord=self.target_chord()
        if not chord or not self.draft:return
        if self.owner.mutate(tr('应用预设'),lambda p:apply_preset(p,chord.id,self.draft),source=self.origin):
            self.refresh_targets(chord.id)
            self.refresh(selected_id=self.draft.id)

    def open_source(self):
        if self.draft and self.draft.source_url:QDesktopServices.openUrl(QUrl(self.draft.source_url))
