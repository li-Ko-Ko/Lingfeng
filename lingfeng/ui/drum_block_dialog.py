"""Edit the pattern, source cycle, rate and ending of one rhythm block."""
from dataclasses import replace

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout

from lingfeng.music.drums import (DRUM_SPEEDS, MAX_CYCLE_BARS, has_drawn_performance,
                                 last_applied_pattern, pattern_for_block, pattern_groups,
                                 resize_cycle, stamp_drum_pattern, with_block_fill, with_block_pattern)
from lingfeng.music.drum_fills import FILL_GROUPS, FILL_NAMES
from lingfeng.music.drum_styles import DRUM_METERS
from lingfeng.ui.drum_fill_menu import group_label
from lingfeng.platform.i18n import tr
from lingfeng.ui.drum_names import preset_name, source_name
from lingfeng.ui.drum_pattern_picker import GroupedPatternCombo, PatternList


class DrumBlockDialog(QDialog):
    saveRequested = Signal()

    def __init__(self, project, block, parent=None, *, translate=tr):
        super().__init__(parent)
        tr=translate
        self.setWindowTitle(tr('编辑节奏块'))
        self.block = block
        self.project = project
        self.translate = translate
        self.open_roll = False
        self.reapply_preset=False
        self.reapply_fill=False
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.patterns = GroupedPatternCombo()
        self.patterns.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.patterns.setMinimumContentsLength(22)
        self.pattern_list = PatternList(self.patterns)
        self.patterns.setModel(self.pattern_list)
        self.load_patterns(project)
        form.addRow(tr('鼓型'), self.patterns)
        self.standard_length=QLabel()
        form.addRow(tr('鼓型标准长度'),self.standard_length)
        self.start_bar=QSpinBox()
        self.start_bar.setKeyboardTracking(False)
        self.start_bar.setToolTip(tr('从所选鼓型的这一个小节开始，播放到末尾后回到第一小节。'))
        form.addRow(tr('从鼓型第几小节开始'),self.start_bar)
        self.bars=QSpinBox()
        self.bars.setRange(1,MAX_CYCLE_BARS)
        self.bars.setKeyboardTracking(False)
        form.addRow(tr('源循环小节数'),self.bars)
        self.speed = QComboBox()
        for speed in DRUM_SPEEDS:
            self.speed.addItem(f'{speed:g}×', speed)
        self.speed.setCurrentIndex(self.speed.findData((block.last_pattern_edit or {}).get('speed',block.speed)))
        form.addRow(tr('播放倍率'), self.speed)
        fill = block.fill
        self.fill_enabled = QCheckBox(tr('块尾加花（Fill）'))
        self.fill_enabled.setChecked(bool(fill))
        self.fill_group = QComboBox()
        self.fill_pattern = QComboBox()
        for group in FILL_GROUPS:
            self.fill_group.addItem(tr(group_label(group)), group)
        self.fill_group.currentIndexChanged.connect(self.populate_fills)
        active_group = next((group for group, keys in FILL_GROUPS.items() if fill in keys),None)
        if active_group:self.fill_group.setCurrentIndex(self.fill_group.findData(active_group))
        self.populate_fills()
        if fill:self.fill_pattern.setCurrentIndex(self.fill_pattern.findData(fill))
        self.fill_group.setEnabled(bool(fill))
        self.fill_pattern.setEnabled(bool(fill))
        self.fill_enabled.toggled.connect(self.fill_group.setEnabled)
        self.fill_enabled.toggled.connect(self.fill_pattern.setEnabled)
        choices = QHBoxLayout()
        choices.addWidget(self.fill_group)
        choices.addWidget(self.fill_pattern,1)
        form.addRow(self.fill_enabled, choices)
        self.patterns.currentIndexChanged.connect(self.change_preset)
        self.patterns.activated.connect(self.select_preset)
        self.fill_pattern.activated.connect(self.select_fill)
        self.fill_group.activated.connect(self.select_fill)
        self.fill_enabled.clicked.connect(self.select_fill)
        self.change_preset()
        if self.saved_source:
            settings=block.last_pattern_edit
            self.start_bar.setValue(settings['start_bar'])
            self.bars.setValue(settings['bars'])
        self.opening_options=self.pattern_options()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setToolTip(tr('将所选鼓型写入节奏块当前的全部范围。'))
        self.save_button=buttons.addButton(tr('另存为鼓型…'),QDialogButtonBox.ButtonRole.ActionRole)
        self.save_button.setToolTip(tr('保存工程选区中的演奏。点「确定」可先应用块属性。'))
        self.save_button.clicked.connect(self.saveRequested.emit)
        self.roll_button = buttons.addButton(tr('打开节奏卷帘'), QDialogButtonBox.ButtonRole.ActionRole)
        self.roll_button.setToolTip(tr('进入卷帘；保留当前鼓点并应用本次修改的选项。'))
        self.roll_button.clicked.connect(self.continue_in_roll)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def continue_in_roll(self):
        self.open_roll = True
        self.accept()

    def load_patterns(self,project):
        block=self.block
        tr=self.translate
        current=block.pattern
        rows=[(tr('空白节奏块'),'',False)]
        if block.hits is not None and (block.hits or block.pattern or has_drawn_performance(block)):
            current=None
            rows.append((source_name(project,block,tr),current,False))
        self.saved_source=last_applied_pattern(project,block)
        if self.saved_source and self.saved_source.id in DRUM_METERS:
            bar=project.measures[project.measure_at(block.start)]
            if (bar.numerator,bar.denominator) not in DRUM_METERS[self.saved_source.id]:
                self.saved_source=None
        groups=pattern_groups(project,block.start,labels_only=True)
        if self.saved_source:
            saved=self.saved_source
            current=saved.id
            listed=next((p for _,patterns in groups for p in patterns if p.id==current),None)
            label=preset_name(current,saved.name)
            if listed is None:
                rows.append((label,current,False))
            elif 'source' in block.last_pattern_edit and listed!=saved:
                # A saved recipe and an edited library preset can legitimately share an ID.
                current=('last_recipe',saved.id)
                rows.append((tr('上次应用：{0}',label),current,False))
        if current and not self.saved_source and not any(p.id==current for _, items in groups for p in items):
            rows.append((source_name(project,block,tr),current,False))
        selected=self.patterns.currentData() if self.patterns.count() else current
        for group,patterns in groups:
            if patterns:
                rows.append((tr(group),None,True))
                rows.extend((preset_name(p.id,p.name),p.id,False) for p in patterns)
        indices={key:i for i,(_,key,heading) in enumerate(rows) if not heading}
        self.original_index=indices[current]
        with QSignalBlocker(self.patterns):
            self.pattern_list.set_rows(rows)
            self.patterns.setCurrentIndex(indices.get(selected,self.original_index))
        self.project=project

    def populate_fills(self):
        with QSignalBlocker(self.fill_pattern):
            self.fill_pattern.clear()
            for key in FILL_GROUPS[self.fill_group.currentData()]:
                self.fill_pattern.addItem(FILL_NAMES[key], key)

    def select_preset(self):
        self.reapply_preset=True

    def select_fill(self):
        self.reapply_fill=self.fill_enabled.isChecked()

    def change_preset(self):
        key=self.patterns.currentData()
        if key:
            if self.saved_source and self.patterns.currentIndex()==self.original_index:
                self.source=self.saved_source
            else:self.source=pattern_for_block(self.project,replace(self.block,pattern=key,hits=None))
            bars=self.source.bars
            text=self.translate('1 小节') if bars==1 else self.translate('{0} 小节',bars)
        else:
            self.source=None
            bars=self.block.bars if key is None else 1
            text='—'
        self.patterns.setToolTip(self.patterns.currentText())
        self.standard_length.setText(text)
        self.start_bar.setRange(1,self.source.bars if self.source else 1)
        self.start_bar.setEnabled(bool(self.source and self.source.bars>1))
        self.start_bar.setValue(1)
        self.bars.setValue(bars)

    def pattern_options(self):
        return self.patterns.currentData(),self.start_bar.value(),self.bars.value(),self.speed.currentData()

    def value(self):
        block=self.block
        options=self.pattern_options()
        key,start,bars,speed=options
        changed=options!=self.opening_options
        deploy=not self.open_roll or self.reapply_preset or changed
        if self.source and deploy:
            block=stamp_drum_pattern(self.project,block,self.source,start,speed=speed,bars=bars)
        elif not self.saved_source or changed:
            if key=='' and (self.patterns.currentIndex()!=self.original_index or self.reapply_preset):
                block=with_block_pattern(block,'')
            elif key is None and self.reapply_preset and block.hits and not self.saved_source:
                block=replace(with_block_pattern(block,block.pattern),hits=block.hits,bars=block.bars)
            source=pattern_for_block(self.project,block)
            if bars!=source.bars:
                source=resize_cycle(source,bars)
                block=replace(block,hits=source.hits,bars=bars)
            block=replace(block,speed=speed)
        fill = self.fill_pattern.currentData() if self.fill_enabled.isChecked() else None
        return with_block_fill(block,fill,reapply=self.reapply_fill)
