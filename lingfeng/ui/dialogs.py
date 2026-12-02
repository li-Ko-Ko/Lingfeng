from lingfeng.platform.i18n import tr
import copy
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog,QFormLayout,QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit,QDialogButtonBox,QLabel,QVBoxLayout,QHBoxLayout,QPlainTextEdit,QCheckBox,QListWidget,QListWidgetItem,QAbstractItemView,QPushButton,QMessageBox
from lingfeng.music.model import Note, Chord, PPQ, QUALITIES, SHARP, MODES, MODE_NAMES_ZH, pitch_name, degree_text
from lingfeng.music.quality_catalog import written_quality
from lingfeng.music.block_accompaniment import PULSES, DEFAULT_BASS_START, DEFAULT_CHORD_START, valid_registers, block_notes
from lingfeng.platform.chord_preferences import display_context


class MarkerDialog(QDialog):
    def __init__(self,project,index,parent=None,inserting=False,bars=None,kind=None):
        super().__init__(parent);self.setWindowTitle(tr('插入小节') if inserting else tr('第 {0} 小节标记', index + 1))
        form=QFormLayout(self);form.setSpacing(12)
        from lingfeng.ui.controls import SizeControl
        self.count=None
        if inserting:
            self.count=SizeControl(1,1,max(1,1000-len(project.measures)));self.count.setSuffix('');form.addRow(tr('小节数量'),self.count)
        source=min(index,len(project.measures)-1);m=project.measures[source];c=project.context_at(project.starts[source])
        self.kind = kind
        if kind != 'meter':
            from lingfeng.ui.theme import roll_pitch_name, roll_degree_text
            self.tonic=QComboBox()
            for pitch in range(21,109):self.tonic.addItem(roll_degree_text(pitch,c.tonic,c.mode)+' · '+roll_pitch_name(pitch),pitch)
            self.tonic.setCurrentIndex(self.tonic.findData(c.tonic));form.addRow(tr('调式主音'),self.tonic)
            self.mode=QComboBox()
            for mode in MODES:self.mode.addItem(mode,mode)
            self.mode.setCurrentIndex(self.mode.findData(c.mode));form.addRow(tr('调式'),self.mode)
            self.tonic.currentIndexChanged.connect(self.update_modes);self.update_modes()
        if kind != 'key':
            self.numerator=SizeControl(m.numerator,1,16);self.numerator.setSuffix('');form.addRow(tr('拍号 · 分子'),self.numerator)
            self.denominator=QComboBox()
            for d in (2,4,8,16):self.denominator.addItem(str(d),d)
            self.denominator.setCurrentIndex(self.denominator.findData(m.denominator));form.addRow(tr('拍号 · 分母'),self.denominator)
            self.grouping=QLineEdit('+'.join(map(str,m.beat_groups)))
            self.had_groups=any(project.measures[i].beat_groups for i in (bars or [source]))
            form.addRow(tr('拍组（分子单位）'),self.grouping)
        bars=bars or [index]
        if not inserting:
            title = {'meter': tr('设置所选小节拍号'), 'key': tr('设置所选小节调号')}
            self.setWindowTitle(title.get(kind, tr('设置所选小节拍号与调性')))
        text=tr('新小节独立标记；后方原有小节保留原标记。跨越插入点的音符和和弦分开，插入处留空。') if inserting else tr('应用到 {0} 个小节：{1}。未选小节保留原设置；相同标记只显示一次。改变拍号会顺延后续音乐。',len(bars),', '.join(str(i+1) for i in bars))
        if kind:
            text = tr('应用到第 {0} 小节。', ', '.join(str(i+1) for i in bars))
        info=QLabel(text);info.setWordWrap(True);form.addRow(info)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);form.addRow(buttons);self.setMinimumWidth(360)
        if kind != 'key':
            from lingfeng.music.beat_groups import default_groups
            def update_grouping():
                n=self.numerator.value()
                groups=default_groups(n,self.denominator.currentData())
                self.grouping.setPlaceholderText(tr('自动（{0}）','+'.join(map(str,groups))))
                parts=[part.strip() for part in self.grouping.text().split('+')]
                valid=(parts==[''] or all(p.isascii() and p.isdigit() and len(p)<=2 and int(p)>0 for p in parts)
                       and sum(map(int,parts))==n)
                buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(valid and not (inserting and len(project.measures)>=1000))
            def reset_grouping():
                self.grouping.clear()
                update_grouping()
            self.numerator.valueChanged.connect(reset_grouping)
            self.denominator.currentIndexChanged.connect(reset_grouping)
            self.grouping.textChanged.connect(update_grouping)
            update_grouping()
        if inserting and len(project.measures)>=1000:
            buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False);info.setText(tr('插入后项目不能超过 1000 小节。'))

    def update_modes(self):
        import lingfeng.ui.theme as theme
        from lingfeng.music.model import FLAT
        tonic=self.tonic.currentData();names=FLAT if theme.ACCIDENTAL_PREFERENCE=='flat' else SHARP
        for i in range(self.mode.count()):
            mode=self.mode.itemData(i)
            degrees='  '.join(degree_text(tonic+offset,tonic,unicode=False,mode=mode)+':'+names[(tonic+offset)%12] for offset in MODES[mode])
            self.mode.setItemText(i,tr(MODE_NAMES_ZH[mode])+' · '+degrees)
        self.mode.setMinimumContentsLength(48)

    def value(self):
        settings = {}
        if self.kind != 'meter':
            settings.update(tonic=self.tonic.currentData(), mode=self.mode.currentData())
        if self.kind != 'key':
            settings.update(numerator=self.numerator.value(), denominator=self.denominator.currentData())
            if self.had_groups or self.grouping.text().strip():
                settings['beat_groups']=tuple(map(int,self.grouping.text().split('+'))) if self.grouping.text().strip() else ()
        return settings


from lingfeng.ui.sound_dialog import SoundSettingsDialog


class NoteDialog(QDialog):
    def __init__(self,note,project,parent=None):
        super().__init__(parent);self.setWindowTitle(tr('编辑音符'));self.note=copy.deepcopy(note)
        form=QFormLayout(self);form.setSpacing(14)
        self.pitch=QComboBox()
        for p in range(21,109):self.pitch.addItem(pitch_name(p),p)
        self.pitch.setCurrentIndex(self.pitch.findData(note.pitch));form.addRow(tr('音高'),self.pitch)
        self.duration=QComboBox()
        for label,value in [(tr('全音符'),3840),(tr('附点二分音符'),2880),(tr('二分音符'),1920),(tr('附点四分音符'),1440),(tr('四分音符'),960),(tr('附点八分音符'),720),(tr('四分音符三连音'),640),(tr('八分音符'),480),(tr('附点十六分音符'),360),(tr('八分音符三连音'),320),(tr('十六分音符'),240),(tr('附点三十二分音符'),180),(tr('十六分音符三连音'),160),(tr('三十二分音符'),120),(tr('六十四分音符'),60)]:self.duration.addItem(label,value)
        if self.duration.findData(note.duration)<0:self.duration.addItem(tr('自定义 · {0:g} 个四分音符', note.duration / PPQ),note.duration)
        self.duration.setCurrentIndex(self.duration.findData(note.duration));form.addRow(tr('时值'),self.duration)
        self.start=QSpinBox();self.start.setRange(0,project.end-1);self.start.setValue(note.start);self.start.setSingleStep(60);form.addRow(tr('起点（tick）'),self.start)
        self.velocity=QSpinBox();self.velocity.setRange(1,127);self.velocity.setValue(note.velocity);self.velocity.setToolTip(tr('MIDI 力度（1–127）'));form.addRow(tr('力度'),self.velocity)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept);self.buttons.rejected.connect(self.reject);form.addRow(self.buttons)
        self.setMinimumWidth(320)

    def value(self):
        self.note.pitch=self.pitch.currentData();self.note.start=self.start.value();self.note.duration=self.duration.currentData();self.note.velocity=self.velocity.value()
        return self.note


def chord_edit_defaults(options,legacy=False):
    """Load only musical fields, including partial options from older versions."""
    if not isinstance(options,dict):return {}
    result={}
    for key,low,high in (('root',0,11),('bass',0,11),('gate',5,100),('velocity',1,127)):
        value=options.get(key)
        if type(value) is int and low<=value<=high:result[key]=value
    quality=options.get('quality')
    if isinstance(quality,str) and quality in QUALITIES:result['quality']='add2' if legacy and quality=='add9' else quality
    for key in ('bass_rhythm', 'chord_rhythm'):
        if isinstance(options.get(key),str) and options[key] in PULSES:result[key]=options[key]
    bass_start=options.get('bass_start',DEFAULT_BASS_START)
    chord_start=options.get('chord_start',DEFAULT_CHORD_START)
    if valid_registers(bass_start,chord_start):
        result.update(bass_start=bass_start,chord_start=chord_start)
    return result


class VoiceRegister(QComboBox):
    """Accept a starting pitch and show the inclusive upper bound alongside it."""
    def __init__(self, start):
        super().__init__()
        from lingfeng.music.model import FLAT
        self.names={}
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        for pitch in range(21,98):
            name=pitch_name(pitch)
            self.addItem(name)
            self.names[name.casefold()]=pitch
            self.names[f'{FLAT[pitch%12]}{pitch//12-1}'.casefold()]=pitch
        self.setCurrentText(pitch_name(start))
        self.limit=QLabel()
        self.editTextChanged.connect(self.show_limit)
        self.show_limit()

    def pitch(self):
        text=self.currentText().strip().replace('♭','b').replace('♯','#')
        return self.names.get(text.casefold())

    def show_limit(self):
        pitch=self.pitch()
        self.limit.setText('– '+pitch_name(pitch+11) if pitch is not None else '– ?')


class ChordDialog(QDialog):
    def __init__(self,chord,project,parent=None,defaults=None):
        super().__init__(parent);self.setWindowTitle(tr('编辑和弦'));self.chord=copy.deepcopy(chord);self.project=project
        symbol=None if chord.empty else chord.display_symbol
        self.creating=symbol is None
        generation=chord_edit_defaults(defaults)
        options=generation if self.creating else {}
        tonic=project.context_at(chord.start).tonic%12
        root=options.get('root',tonic) if symbol is None else symbol.root%12
        quality=options.get('quality',chord.quality) if symbol is None else symbol.quality
        bass=options.get('bass',root) if symbol is None else root if symbol.bass is None else symbol.bass%12
        form=QFormLayout(self);form.setSpacing(14)
        self.root=QComboBox()
        for pc,name in enumerate(SHARP):self.root.addItem(name,pc)
        self.root.setCurrentIndex(self.root.findData(root));form.addRow(tr('根音'),self.root)
        self.quality=QComboBox()
        from lingfeng.music.chord_operations import chord_edit_state, quality_items
        from lingfeng.platform.chord_preferences import quick_qualities
        self.local_symbol, bass_voicing=chord_edit_state(chord,project)
        self.editable_bass=bool(bass_voicing)
        self.rebuild_selections={}
        self.reapply_quality=False
        self.quality_labels=dict(quality_items())
        codes=quick_qualities()
        for value in (quality, self.local_symbol.quality if self.local_symbol else quality):
            if value not in codes:codes=codes+[value]
        for code in codes:self.quality.addItem(self.quality_labels.get(code,written_quality(code)),code)
        self.quality.setCurrentIndex(self.quality.findData(quality))
        quality_controls=QHBoxLayout()
        quality_controls.addWidget(self.quality,1)
        self.full_quality_button=QPushButton(tr('从完整和弦列表选择…'))
        self.full_quality_button.setAutoDefault(False)
        self.full_quality_button.clicked.connect(self.choose_full_quality)
        quality_controls.addWidget(self.full_quality_button)
        form.addRow(tr('和弦性质'),quality_controls)
        self.bass=QComboBox()
        for pc,name in enumerate(SHARP):self.bass.addItem(name,pc)
        self.bass.setCurrentIndex(self.bass.findData(bass));form.addRow(tr('指定低音 / 转位'),self.bass)
        self.bass.setToolTip(tr('改变根音时低音同步跟随；单独改变低音不会改变根音。'))
        self.start=QDoubleSpinBox();self.start.setDecimals(4);self.start.setRange(0,(project.end-1)/PPQ);self.start.setSingleStep(.25);self.start.setValue(chord.start/PPQ);self.start.setToolTip(tr('从项目起点 0 开始，以四分音符为单位。'));form.addRow(tr('起点（四分音符）'),self.start)
        self.start.valueChanged.connect(self.update_root_labels);self.update_root_labels()
        self.duration=QDoubleSpinBox();self.duration.setDecimals(4);self.duration.setRange(1/PPQ,project.end/PPQ);self.duration.setSingleStep(.25);self.duration.setValue(chord.duration/PPQ);form.addRow(tr('时长（四分音符）'),self.duration)
        self.bass_register=VoiceRegister(generation.get('bass_start',DEFAULT_BASS_START))
        self.chord_register=VoiceRegister(generation.get('chord_start',DEFAULT_CHORD_START))
        self.bass_rhythm=QComboBox()
        self.chord_rhythm=QComboBox()
        for label,register,combo,key in (
                ('低音节奏与音域',self.bass_register,self.bass_rhythm,'bass_rhythm'),
                ('和弦节奏与音域',self.chord_register,self.chord_rhythm,'chord_rhythm')):
            for code,title in PULSES.items():combo.addItem(tr(title),code)
            combo.setCurrentIndex(combo.findData(generation.get(key,'sustain')))
            row=QHBoxLayout()
            row.addWidget(combo,1);row.addWidget(register);row.addWidget(register.limit)
            form.addRow(tr(label),row)
        self.gate=QSpinBox();self.gate.setRange(5,100);self.gate.setValue(generation.get('gate',90));self.gate.setSuffix('%');form.addRow(tr('发音长度'),self.gate)
        from lingfeng.platform.chord_preferences import default_velocity
        velocity=options.get('velocity',default_velocity('harmony')) if self.creating else chord.velocity
        self.velocity=QSpinBox();self.velocity.setRange(1,127);self.velocity.setValue(velocity);self.velocity.setToolTip(tr('MIDI 力度（1–127）'));form.addRow(tr('力度'),self.velocity)
        self.regenerate=QCheckBox(tr('重新生成和弦'));self.regenerate.setChecked(True);form.addRow(self.regenerate)
        for combo in (self.bass_rhythm,self.chord_rhythm):
            combo.currentIndexChanged.connect(lambda:self.regenerate.setChecked(True))
        if chord.notes is not None:
            label=QLabel(tr('默认重新生成完整和弦音。取消勾选且根音、性质不变时，保留实际音符编辑。'));label.setWordWrap(True);form.addRow(label)
        self.quality_rebuild_notice=QLabel(tr('更改性质将按当前根音重新生成标准原位和弦，替换块内 MIDI。'))
        self.quality_rebuild_notice.setWordWrap(True)
        self.quality_rebuild_notice.hide()
        form.addRow(self.quality_rebuild_notice)
        self.preview=QLabel();form.addRow(tr('罗马数字 / 和弦名称'),self.preview)
        self.quality.activated.connect(self.quality_chosen)
        self.root.currentIndexChanged.connect(self.follow_root)
        for combo in [self.root,self.quality,self.bass,self.start,self.duration]:
            signal=combo.currentIndexChanged if isinstance(combo,QComboBox) else combo.valueChanged
            signal.connect(self.update_preview)
        self.initial_options=self.options()
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept);self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons);self.setMinimumWidth(420)
        for combo in (self.root,self.quality,self.bass):
            combo.setPlaceholderText('?')
        self.regenerate.toggled.connect(self.update_editable_fields)
        self.regenerate.toggled.connect(self.update_preview)
        for register in (self.bass_register,self.chord_register):
            register.editTextChanged.connect(self.update_preview)
        self.update_preview()

    def options(self):
        return dict(root=self.root.currentData(),quality=self.quality.currentData(),bass=self.bass.currentData(),
                    bass_rhythm=self.bass_rhythm.currentData(),chord_rhythm=self.chord_rhythm.currentData(),
                    bass_start=self.bass_register.pitch(),chord_start=self.chord_register.pitch(),
                    gate=self.gate.value(),velocity=self.velocity.value())

    def update_editable_fields(self,rebuild):
        self.reapply_quality=False
        symbol=self.local_symbol
        bass=None if symbol is None or symbol.bass_unknown else symbol.root if symbol.bass is None else symbol.bass
        for combo,key,actual,editable in (
                (self.root,'root',symbol.root if symbol else None,self.editable_bass),
                (self.quality,'quality',symbol.quality if symbol else None,symbol is not None),
                (self.bass,'bass',bass,self.editable_bass)):
            blocked=combo.blockSignals(True)
            current=combo.currentData()
            if not rebuild and (not editable or current==self.initial_options[key]):
                self.rebuild_selections[combo]=(current,actual)
                combo.setCurrentIndex(combo.findData(actual) if actual is not None else -1)
            elif rebuild and combo in self.rebuild_selections:
                previous,original=self.rebuild_selections.pop(combo)
                if not editable or current==original:
                    combo.setCurrentIndex(combo.findData(previous))
            combo.setEnabled(rebuild or editable)
            combo.blockSignals(blocked)
        self.full_quality_button.setEnabled(rebuild or self.local_symbol is not None)
        self.quality_rebuild_notice.setVisible(not rebuild and self.local_symbol is not None and not self.editable_bass)

    def choose_full_quality(self):
        from lingfeng.ui.chord_settings_dialog import ChordQualityPickerDialog
        dialog=ChordQualityPickerDialog(self.root.currentData(),self.quality.currentData(),self,
                                       rebuilds_block=not self.regenerate.isChecked() and not self.editable_bass)
        code=dialog.value() if dialog.exec()==QDialog.DialogCode.Accepted else None
        dialog.deleteLater()
        if code is None:return
        index=self.quality.findData(code)
        if index<0:
            self.quality.addItem(self.quality_labels.get(code,written_quality(code)),code)
            index=self.quality.count()-1
        self.quality.model().item(index).setEnabled(True)
        self.quality.setCurrentIndex(index)
        self.quality_chosen()

    def quality_chosen(self):
        if not self.regenerate.isChecked() and self.local_symbol is not None and not self.editable_bass:
            self.reapply_quality=True
            self.update_preview()

    def follow_root(self):
        if self.bass.isEnabled():self.bass.setCurrentIndex(self.bass.findData(self.root.currentData()))

    def value(self):
        from lingfeng.music.chord_operations import change_root, change_quality, replace_bass
        chord=copy.deepcopy(self.chord)
        options=self.options();initial=self.initial_options
        root,quality,bass=options['root'],options['quality'],options['bass']
        rebuild=self.regenerate.isChecked()
        symbol_changed=False
        rebuild_quality=False
        if rebuild:
            if bass==root:bass=None
        else:
            chord.materialize()
            symbol=self.local_symbol
            if symbol is not None:
                if self.editable_bass and root!=symbol.root:
                    change_root(chord,root,self.project,regenerate_notes=False)
                    symbol_changed=True
                if quality!=symbol.quality or self.reapply_quality:
                    rebuild_quality=not self.editable_bass
                    if not rebuild_quality:
                        change_quality(chord,quality,self.project,regenerate_notes=False)
                    symbol_changed=True
                if self.editable_bass:
                    requested_bass=None if bass==root else bass
                    if requested_bass!=chord.bass and (symbol_changed or requested_bass!=symbol.bass):
                        replace_bass(chord,root if requested_bass is None else requested_bass,self.project)
                        symbol_changed=True
        chord.start=round(self.start.value()*PPQ);chord.duration=round(self.duration.value()*PPQ)
        for name in ('gate','velocity'):
            if rebuild or not self.creating or options[name]!=initial[name]:
                setattr(chord,name,options[name]/100 if name=='gate' else options[name])
        if rebuild_quality:
            change_quality(chord,quality,self.project,regenerate_notes=False)
        if rebuild or symbol_changed:
            chord.instrument_symbol_preference=None
        if rebuild:
            if root!=chord.root%12:chord.root_accidental=None
            chord.root=48+root;chord.quality=quality;chord.bass=bass;chord.recognized=True
            chord.marked=False;chord.recognition_disabled=False
            chord.bass_unknown=False
            chord.notes=block_notes(chord,self.project,**{key:options[key] for key in
                                   ('bass_start','chord_start','bass_rhythm','chord_rhythm')})
            chord.pattern='block';chord.custom_rhythm=False;chord.bar_aligned=False
        if chord.notes is not None:
            chord.notes=[n for n in chord.notes if n.start<chord.duration]
            for n in chord.notes:n.duration=min(n.duration,chord.duration-n.start)
        return chord

    def update_root_labels(self):
        from lingfeng.ui.theme import pitch_class_choices
        context=display_context(self.project.context_at(round(self.start.value()*PPQ)))
        for combo in (self.root,self.bass):
            selected=combo.currentData();blocked=combo.blockSignals(True);combo.clear()
            for label,pc in pitch_class_choices(context.tonic,context.mode):combo.addItem(label,pc)
            combo.setCurrentIndex(combo.findData(selected));combo.blockSignals(blocked)

    def update_preview(self):
        from lingfeng.music.chord_operations import roman_label, contextual_chord_name
        valid=valid_registers(self.bass_register.pitch(),self.chord_register.pitch())
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(valid)
        if not valid:
            self.preview.setText(tr('低音与和弦音域须各占十二个半音，且不能重叠。'))
            return
        chord=self.value()
        if hasattr(chord,'_instrument_analysis'):del chord._instrument_analysis
        self.preview.setText(roman_label(self.project,chord,roll=True)+'   '+contextual_chord_name(self.project,chord))

    def accept(self):
        if valid_registers(self.bass_register.pitch(),self.chord_register.pitch()):
            super().accept()

class ChordMarkerDialog(QDialog):
    """A display-only symbol editor; its value contains no MIDI parameters."""
    def __init__(self,chord,project,parent=None):
        super().__init__(parent);self.setWindowTitle(tr('和弦标记'));self.project=project;self.chord=chord
        form=QFormLayout(self);form.setSpacing(14)
        from lingfeng.ui.theme import pitch_class_choices
        from lingfeng.music.chord_operations import quality_items
        context=display_context(project.context_at(chord.start))
        self.root=QComboBox();self.bass=QComboBox();self.quality=QComboBox()
        self.bass.addItem(tr('跟随根音'),None)
        for label,pc in pitch_class_choices(context.tonic,context.mode):
            self.root.addItem(label,pc);self.bass.addItem(label,pc)
        for code,label in quality_items():self.quality.addItem(label,code)
        symbol=chord.display_symbol or chord
        self.root.setCurrentIndex(self.root.findData(symbol.root%12))
        self.quality.setCurrentIndex(self.quality.findData(symbol.quality))
        self.bass.setCurrentIndex(self.bass.findData(symbol.bass))
        form.addRow(tr('根音'),self.root);form.addRow(tr('和弦性质'),self.quality);form.addRow(tr('指定低音 / 转位'),self.bass)
        self.preview=QLabel();self.preview.setWordWrap(True);form.addRow(tr('罗马数字 / 和弦名称'),self.preview)
        info=QLabel(tr('手工指定罗马数字与和弦名称并保留实际 MIDI。恢复和弦识别会移除这处标记。'))
        info.setWordWrap(True);form.addRow(info)
        for control in (self.root,self.quality,self.bass):control.currentIndexChanged.connect(self.update_preview)
        self.update_preview()
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);form.addRow(buttons);self.setMinimumWidth(460)

    def value(self):
        return dict(root=48+self.root.currentData(),quality=self.quality.currentData(),bass=self.bass.currentData())

    def update_preview(self):
        from lingfeng.music.chord_operations import roman_label, contextual_chord_name
        symbol=Chord(self.chord.start,self.chord.duration,**self.value())
        self.preview.setText(roman_label(self.project,symbol,roll=True)+'   '+contextual_chord_name(self.project,symbol))


class ChordPreferenceDialog(QDialog):
    def __init__(self,parent=None):
        from lingfeng.music.chord_operations import quality_items
        from PySide6.QtCore import Qt
        super().__init__(parent);self.setWindowTitle(tr('和弦菜单偏好'));box=QVBoxLayout(self)
        info=QLabel(tr('拖动调整和弦性质顺序，也可使用上移、下移按钮。'));info.setWordWrap(True);box.addWidget(info)
        self.list=QListWidget();self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        for code,label in quality_items():
            item=QListWidgetItem(label);item.setData(Qt.ItemDataRole.UserRole,code);self.list.addItem(item)
        box.addWidget(self.list);row=QHBoxLayout()
        for label,delta in [('上移',-1),('下移',1)]:
            button=QPushButton(tr(label));button.clicked.connect(lambda checked=False,d=delta:self.move_item(d));row.addWidget(button)
        box.addLayout(row);buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);box.addWidget(buttons);self.resize(400,550)
    def move_item(self,delta):
        index=self.list.currentRow();target=index+delta
        if index>=0 and 0<=target<self.list.count():item=self.list.takeItem(index);self.list.insertItem(target,item);self.list.setCurrentRow(target)
    def value(self):
        from PySide6.QtCore import Qt
        return [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())]
