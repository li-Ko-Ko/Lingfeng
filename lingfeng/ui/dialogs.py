from lingfeng.platform.i18n import tr
import copy
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog,QFormLayout,QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit,QDialogButtonBox,QLabel,QVBoxLayout,QHBoxLayout,QPlainTextEdit,QCheckBox,QListWidget,QListWidgetItem,QAbstractItemView,QPushButton,QMessageBox
from lingfeng.music.model import Note, Chord, PPQ, QUALITIES, PATTERNS, SHARP, MODES, MODE_NAMES_ZH, pitch_name, degree_text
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
    for key,low,high in (('root',0,11),('bass',0,11),('gate',5,100),('velocity',1,127),('octave',-1,2)):
        value=options.get(key)
        if type(value) is int and low<=value<=high:result[key]=value
    quality=options.get('quality')
    if isinstance(quality,str) and quality in QUALITIES:result['quality']='add2' if legacy and quality=='add9' else quality
    pattern=options.get('pattern')
    if isinstance(pattern,str) and pattern in PATTERNS:result['pattern']=pattern
    return result


class ChordDialog(QDialog):
    def __init__(self,chord,project,parent=None,defaults=None):
        super().__init__(parent);self.setWindowTitle(tr('编辑和弦'));self.chord=copy.deepcopy(chord);self.project=project
        symbol=None if chord.empty else chord.display_symbol
        self.creating=symbol is None
        options=chord_edit_defaults(defaults) if self.creating else {}
        tonic=project.context_at(chord.start).tonic%12
        root=options.get('root',tonic) if symbol is None else symbol.root%12
        quality=options.get('quality',chord.quality) if symbol is None else symbol.quality
        bass=options.get('bass',root) if symbol is None else root if symbol.bass is None else symbol.bass%12
        form=QFormLayout(self);form.setSpacing(14)
        self.root=QComboBox()
        for pc,name in enumerate(SHARP):self.root.addItem(name,pc)
        self.root.setCurrentIndex(self.root.findData(root));form.addRow(tr('根音'),self.root)
        self.quality=QComboBox()
        from lingfeng.music.chord_operations import quality_items
        from lingfeng.platform.chord_preferences import quick_qualities
        self.quality_labels=dict(quality_items())
        from lingfeng.music.quality_catalog import yue2_lossless_quality
        codes=quick_qualities()
        legacy_quality=yue2_lossless_quality(quality) is None
        if legacy_quality and not codes:codes=['']
        if quality not in codes:codes=codes+[quality]
        for code in codes:self.quality.addItem(self.quality_labels[code],code)
        current=self.quality.findData(quality)
        self.quality.setCurrentIndex(current)
        if legacy_quality and 'quality' not in options:
            item=self.quality.model().item(current)
            item.setEnabled(False)
            item.setToolTip(tr('工程原有和弦，导出 YuE2 时可确认替换。'))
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
        self.pattern=QComboBox()
        for code,label in PATTERNS.items():self.pattern.addItem(tr(label),code)
        from lingfeng.music.rhythm import analyze_performed
        rhythm=analyze_performed(chord,project);self.recognized_rhythm=rhythm
        if self.creating:
            pattern=options.get('pattern',chord.pattern)
        elif rhythm is not None:
            pattern=rhythm.pattern
        else:
            pattern=chord.pattern if chord.notes is None else 'block'
        self.pattern.setCurrentIndex(self.pattern.findData(pattern));form.addRow(tr('节奏型'),self.pattern)
        self.gate=QSpinBox();self.gate.setRange(5,100);self.gate.setValue(options.get('gate',round((rhythm.gate if rhythm else chord.gate)*100)));self.gate.setSuffix('%');form.addRow(tr('发音长度'),self.gate)
        from lingfeng.platform.chord_preferences import default_velocity
        velocity=options.get('velocity',default_velocity('harmony')) if self.creating else chord.velocity
        self.velocity=QSpinBox();self.velocity.setRange(1,127);self.velocity.setValue(velocity);self.velocity.setToolTip(tr('MIDI 力度（1–127）'));form.addRow(tr('力度'),self.velocity)
        self.octave=QSpinBox();self.octave.setRange(-1,2);self.octave.setValue(options.get('octave',chord.octave));form.addRow(tr('伴奏八度'),self.octave)
        self.regenerate=QCheckBox(tr('重新生成和弦'));self.regenerate.setChecked(True);form.addRow(self.regenerate)
        self.pattern.currentIndexChanged.connect(lambda:self.regenerate.setChecked(True))
        self.regenerate.toggled.connect(self.update_patterns)
        self.start.valueChanged.connect(self.update_patterns);self.update_patterns()
        if chord.notes is not None:
            label=QLabel(tr('默认重新生成完整和弦音。取消勾选且根音、性质不变时，保留实际音符编辑。'));label.setWordWrap(True);form.addRow(label)
        self.preview=QLabel();form.addRow(tr('罗马数字 / 和弦名称'),self.preview)
        self.root.currentIndexChanged.connect(self.follow_root)
        for combo in [self.root,self.quality,self.bass,self.start,self.duration]:
            signal=combo.currentIndexChanged if isinstance(combo,QComboBox) else combo.valueChanged
            signal.connect(self.update_preview)
        if rhythm is not None and chord.recognized:self.root.currentIndexChanged.connect(lambda:self.regenerate.setChecked(True))
        self.initial_options=self.options()
        self.update_preview()
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);form.addRow(buttons);self.setMinimumWidth(340)

    def options(self):
        return dict(root=self.root.currentData(),quality=self.quality.currentData(),bass=self.bass.currentData(),
                    pattern=self.pattern.currentData(),gate=self.gate.value(),velocity=self.velocity.value(),
                    octave=self.octave.value())

    def choose_full_quality(self):
        from lingfeng.ui.chord_settings_dialog import ChordQualityPickerDialog
        dialog=ChordQualityPickerDialog(self.root.currentData(),self.quality.currentData(),self)
        code=dialog.value() if dialog.exec()==QDialog.DialogCode.Accepted else None
        dialog.deleteLater()
        if code is None:return
        index=self.quality.findData(code)
        if index<0:
            self.quality.addItem(self.quality_labels[code],code)
            index=self.quality.count()-1
        self.quality.model().item(index).setEnabled(True)
        self.quality.setCurrentIndex(index)

    def follow_root(self):
        self.bass.setCurrentIndex(self.bass.findData(self.root.currentData()))

    def value(self):
        from lingfeng.music.chord_operations import change_root, change_quality, replace_bass
        chord=copy.deepcopy(self.chord)
        options=self.options();initial=self.initial_options
        root,quality,bass=options['root'],options['quality'],options['bass']
        rebuild=self.regenerate.isChecked() or (self.recognized_rhythm is not None and (root,quality)!=(initial['root'],initial['quality']))
        if not rebuild and (self.creating or chord.instrument_analysis is not None):
            # Template values and a symbol derived from the instrument roll are
            # suggestions here. Only fields the user changed should edit MIDI.
            if (root,bass)==(initial['root'],initial['bass']):bass=chord.bass
            if root==initial['root']:root=chord.root%12
            if quality==initial['quality']:quality=chord.quality
        if bass==root:bass=None # Root-position bass keeps the existing project representation.
        symbol_changed=(root,quality,bass)!=(chord.root%12,chord.quality,chord.bass)
        from lingfeng.platform.rhythm_preferences import enabled as rhythm_recognition_enabled
        if not rebuild and not rhythm_recognition_enabled():chord.materialize()
        if not rebuild and not chord.recognition_disabled:
            if root!=chord.root%12:change_root(chord,root,self.project,regenerate_notes=False)
            if quality!=chord.quality:change_quality(chord,quality,self.project,regenerate_notes=False)
            if bass!=chord.bass:replace_bass(chord,root if bass is None else bass,self.project)
        chord.start=round(self.start.value()*PPQ);chord.duration=round(self.duration.value()*PPQ)
        for name in ('gate','velocity','octave'):
            if rebuild or not self.creating or options[name]!=initial[name]:
                setattr(chord,name,options[name]/100 if name=='gate' else options[name])
        if rebuild or symbol_changed:
            chord.root=48+root;chord.quality=quality;chord.bass=bass;chord.recognized=True
            chord.marked=chord.marked and not rebuild;chord.recognition_disabled=chord.marked
            chord.instrument_symbol_preference=None
        if rebuild:chord.pattern=self.pattern.currentData();chord.notes=None;chord.custom_rhythm=False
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
        if self.quality.currentIndex()<0:return
        chord=self.value()
        if hasattr(chord,'_instrument_analysis'):del chord._instrument_analysis
        self.preview.setText(roman_label(self.project,chord,roll=True)+'   '+contextual_chord_name(self.project,chord))

    def update_patterns(self):
        from lingfeng.music.rhythm import supports
        tick=round(self.start.value()*PPQ)
        for i in range(self.pattern.count()):self.pattern.model().item(i).setEnabled(supports(self.pattern.itemData(i),self.project,tick))
        if self.regenerate.isChecked() and not supports(self.pattern.currentData(),self.project,tick):self.pattern.setCurrentIndex(0)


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
        info=QLabel(tr('仅修改罗马数字与字母标识，不改变 MIDI；确认后同时禁用和弦及节奏型识别。取消禁用和弦识别将移除标记并恢复自动识别。'))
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
