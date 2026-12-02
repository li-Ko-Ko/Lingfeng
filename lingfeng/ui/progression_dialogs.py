"""Progression library editing and audition-independent recipe dialogs."""
import copy
from lingfeng.platform.i18n import tr
from lingfeng.platform.chord_preferences import display_context
from lingfeng.music.model import PATTERNS, PPQ, Chord
from lingfeng.music.catalog_tags import parse_tags
from lingfeng.music.progressions import capture_preset, recipe_chord_name, recipe_summary, root_match_rank
from lingfeng.music.progressions import tokens, resolve, progression_label, progression_key, preset_label, make_preset, presets, load_library, root_identity, matches_roots, targets, common_patterns, apply, capture, selection_root_query, search_recipe, DEFAULT_PRESETS, progression_tags
from lingfeng.music.progressions import progression_source
from lingfeng.music.texture_catalog import ALL_METERS
from lingfeng.ui.catalog_index import MeterSourceFilter, reference_links

from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QComboBox,QLabel,QLineEdit,QCheckBox,
    QSpinBox,QDialogButtonBox,QPushButton,QTableWidget,QTableWidgetItem,QAbstractItemView,QHeaderView,
    QFrame,QListView,QScrollArea,QWidget)

from PySide6.QtCore import Qt

def tonic_selector(base,mode='Ionian'):
    """Modal degree labels, ordered chromatically from the anchor tonic."""
    from lingfeng.ui.theme import pitch_class_choices, pitch_class_names
    combo=QComboBox()
    names=pitch_class_names(base,mode)
    for label,pc in pitch_class_choices(base,mode):
        combo.addItem(label,pc)
        combo.setItemData(combo.count()-1,names[pc],Qt.ItemDataRole.UserRole+1)
    combo.setToolTip(tr('1 对应卷帘当前采用的参考主音。可改选其他音作为本次和弦进行的主音。'))
    return combo

class ProgressionEntryDialog(QDialog):
    """A recipe first, then an optional descriptive name; no name is music data."""
    def __init__(self,entry=None,parent=None):
        super().__init__(parent);self.setWindowTitle(tr('修改和弦进行' if entry else '添加和弦进行'));self.setMinimumWidth(480)
        layout=QVBoxLayout(self);form=QFormLayout();self.form=form;layout.addLayout(form)
        entry=entry or {};sequence=entry.get('sequence','');name=entry.get('name','')
        self.original=entry
        self.original_sequence=sequence
        self.original_cycle=entry.get('cycle')
        self.sequence=QLineEdit(progression_label(sequence) if sequence else '')
        self.sequence.setPlaceholderText('IV – iv – I');form.addRow(tr('罗马数字进行'),self.sequence)
        self.name=QLineEdit(name);self.name.setMaxLength(120);form.addRow(tr('名称（可选）'),self.name)
        self.tags=QLineEdit(', '.join(entry.get('tags',())))
        self.tags.setPlaceholderText(tr('用逗号分隔标签'));form.addRow(tr('标签'),self.tags)
        self.meter=QComboBox()
        self.meter.addItem(tr('不限拍号'),[])
        for n,d in sorted(ALL_METERS,key=lambda m:(m[1],m[0])):
            self.meter.addItem(f'{n}/{d}',[[n,d]])
        meters=entry.get('meters',[])
        if len(meters)>1:self.meter.addItem(' · '.join(f'{n}/{d}' for n,d in meters),meters)
        self.meter.setCurrentIndex(max(0,self.meter.findData(meters)))
        form.addRow(tr('拍号'),self.meter)
        self.auto_name=not name or bool(sequence and name==progression_label(sequence))
        hint=QLabel(tr('名称留空时使用罗马数字进行。支持 I/3（指定低音）、V/vi（副属）及 V/vi/#5（副属指定低音）。'))
        hint.setWordWrap(True);layout.addWidget(hint)
        self.cycle_info=QLabel();self.cycle_info.setWordWrap(True);layout.addWidget(self.cycle_info)
        self.error=QLabel();self.error.setWordWrap(True);layout.addWidget(self.error)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(self.buttons);self.buttons.accepted.connect(self.accept);self.buttons.rejected.connect(self.reject)
        self.name.textEdited.connect(self.name_edited);self.sequence.textChanged.connect(self.validate);self.validate()

    def name_edited(self,text):self.auto_name=not text.strip()
    def validate(self):
        try:
            entry=self.value()
            if self.auto_name:self.name.setText(progression_label(entry['sequence']))
            self.cycle_info.setText(recipe_summary(entry))
            self.error.clear();valid=True
        except ValueError as exc:
            self.cycle_info.clear()
            self.error.setText(str(exc) if self.sequence.text().strip() else tr('请输入罗马数字进行。'));valid=False
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(valid)
    def value(self):
        entry=make_preset(self.sequence.text(),self.name.text(),parse_tags(self.tags.text()),meters=self.meter.currentData())
        if entry['sequence']==self.original_sequence and self.original_cycle:
            entry['cycle']=dict(self.original_cycle)
        if (self.original.get('source')=='user' or not self.original or
                any(entry[k]!=self.original.get(k) for k in ('sequence','name','meters') if k in entry or k in self.original)):
            if progression_source(entry)!='用户自定义':entry['source']='user'
        return entry
    def accept(self):
        try:self.value()
        except ValueError:self.validate();return
        super().accept()

class CaptureProgressionDialog(ProgressionEntryDialog):
    def __init__(self,project,ids,parent=None,*,context_tick=None,bounds=None):
        entry=capture_preset(project,ids,context_tick=context_tick,bounds=bounds)
        super().__init__(entry,parent)
        self.setWindowTitle(tr('保存和弦进行'))
        start=min(c.start for c in project.chords if c.id in ids and not c.empty) if context_tick is None else context_tick
        context=display_context(project.context_at(start));self.tonic=tonic_selector(context.tonic,context.mode)
        self.form.insertRow(0,tr('主音'),self.tonic);self.sequence.setReadOnly(True)
        named_ids={c.id for c in project.chords if c.id in ids and not c.empty}
        def rebase():
            self.original_sequence=capture(project,named_ids,self.tonic.currentData(),context_tick=context_tick)
            self.sequence.setText(progression_label(self.original_sequence))
        self.tonic.currentIndexChanged.connect(rebase)

class ProgressionManagerDialog(QDialog):
    def __init__(self,values,parent=None,query='',tonic=0,query_factory=None,mode='Ionian'):
        super().__init__(parent);self.setWindowTitle(tr('管理和弦进行'));self.resize(760,520);self.entries=presets(values)
        self.selection_query=query_factory
        box=QVBoxLayout(self);search=QHBoxLayout();box.addLayout(search)
        search.addWidget(QLabel(tr('主音')));self.tonic=tonic_selector(tonic,mode);search.addWidget(self.tonic)
        self.search_mode=QComboBox();self.search_mode.addItem(tr('按根音序列'), 'roots');self.search_mode.addItem(tr('按名称'),'name');search.addWidget(self.search_mode)
        self.search=QLineEdit();self.search.setClearButtonEnabled(True);search.addWidget(self.search,1)
        self.enharmonic=QCheckBox(tr('包含等音根音'));self.enharmonic.setChecked(True);search.addWidget(self.enharmonic)
        self.enharmonic.setToolTip(tr('等音根音须同音，且双方各自最多带一个升降号。结果先按等音替换次数，再按跳过的和弦数、进行长度和命中位置排列。'))
        lookup=bool(query or query_factory)
        for control in (self.search_mode,self.search,self.enharmonic):control.setVisible(lookup)
        self.filters=MeterSourceFilter()
        search.addWidget(self.filters)
        self.refresh_filters()
        hint=QLabel(tr('输入罗马数字或实际和弦名（如 Gm C F）。所选和弦随主音重新换算；手输罗马数字保持相对关系。检索忽略性质与转位，可跳过中间和弦。'))
        hint.setWordWrap(True);hint.setVisible(lookup);box.addWidget(hint)
        self.table=QTableWidget(0,5);self.table.setHorizontalHeaderLabels([tr('名称'),tr('罗马数字进行'),tr('和弦名称（所选主音）'),tr('拍号'),tr('预设来源')])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);self.table.verticalHeader().hide();self.table.setWordWrap(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch);box.addWidget(self.table,1)
        self.info=QLabel();self.info.setWordWrap(True);self.filter_status='';box.addWidget(self.info)
        box.addWidget(reference_links('更多和弦进行', (
            ('Super Simple Chords','https://supersimplechords.com/progressions'),
            ('Hooktheory','https://www.hooktheory.com/theorytab'),
        )))
        actions=QHBoxLayout();box.addLayout(actions)
        self.add_button=QPushButton(tr('添加…'));self.edit_button=QPushButton(tr('修改…'));self.remove_button=QPushButton(tr('删除'))
        for button in (self.add_button,self.edit_button,self.remove_button):actions.addWidget(button)
        actions.addStretch();self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);actions.addWidget(self.buttons)
        self.buttons.accepted.connect(self.accept);self.buttons.rejected.connect(self.reject)
        self.add_button.clicked.connect(self.add_entry);self.edit_button.clicked.connect(self.edit_entry);self.remove_button.clicked.connect(self.remove_entry)
        self.table.itemSelectionChanged.connect(self.update_actions);self.table.cellDoubleClicked.connect(lambda *args:self.edit_entry())
        self.search.textChanged.connect(self.filter_entries);self.search_mode.currentIndexChanged.connect(self.filter_entries)
        self.enharmonic.toggled.connect(self.filter_entries)
        self.filters.changed.connect(self.filter_entries)
        self.search.textEdited.connect(self.manual_query);self.tonic.currentIndexChanged.connect(self.change_tonic)
        self.search.setText(progression_label(query) if query else '');self.filter_entries()

    def manual_query(self,*args):self.selection_query=None
    def refresh_filters(self):
        self.filters.set_options(ALL_METERS, {progression_source(e) for e in self.entries} | {'用户自定义'})

    def matches_filters(self,entry):
        meters=[f'{n}/{d}' for n,d in entry.get('meters',())]
        return self.filters.matches(meters,progression_source(entry))

    def change_tonic(self):
        if self.selection_query and self.search_mode.currentData()=='roots':
            self.search.setText(progression_label(self.selection_query(self.tonic.currentData())))
        self.filter_entries()
    def current_index(self):
        item=self.table.item(self.table.currentRow(),0)
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None
    def filter_entries(self,*args,select=None):
        by_root=self.search_mode.currentData()=='roots'
        self.enharmonic.setEnabled(by_root)
        self.search.setPlaceholderText('I – IV – III / C F E' if by_root else tr('输入名称关键词'))
        query=self.search.text().strip();indices=[];error=''
        tonic=self.tonic.currentData()
        tonic_name=self.tonic.currentData(Qt.ItemDataRole.UserRole+1)
        try:
            candidates=[i for i,e in enumerate(self.entries) if self.matches_filters(e)]
            if query and by_root:
                query=search_recipe(query,tonic,tonic_name)
                wanted=[root_identity(token) for token in query.split()]
                ranked=[]
                for index in candidates:
                    rank=root_match_rank(self.entries[index]['sequence'],wanted,enharmonic=self.enharmonic.isChecked())
                    if rank is not None:ranked.append((rank,index))
                indices=[index for rank,index in sorted(ranked)]
            else:
                indices=[i for i in candidates if query.casefold() in self.entries[i]['name'].casefold()]
        except ValueError as exc:error=str(exc)
        self.table.setRowCount(0)
        for row,index in enumerate(indices):
            entry=self.entries[index];self.table.insertRow(row)
            names=' – '.join(recipe_chord_name(t,tonic,tonic_name) for t in tokens(entry['sequence']))
            for col,text in enumerate((entry['name'],progression_label(entry['sequence']),names,' · '.join(f'{n}/{d}' for n,d in entry.get('meters',())) or tr('不限拍号'),tr(progression_source(entry)))):
                item=QTableWidgetItem(text);item.setToolTip(text+'\n'+recipe_summary(entry) if col==1 else text);item.setData(Qt.ItemDataRole.UserRole,index);self.table.setItem(row,col,item)
        self.filter_status=error or tr('显示 {0} / {1} 个和弦进行',len(indices),len(self.entries))
        if indices:self.table.selectRow(indices.index(select) if select in indices else 0)
        self.update_actions()
    def update_actions(self):
        index=self.current_index()
        enabled=index is not None and index<len(self.entries)
        self.edit_button.setEnabled(enabled);self.remove_button.setEnabled(enabled and len(self.entries)>1)
        self.info.setText(self.filter_status+('  '+recipe_summary(self.entries[index]) if enabled else ''))
    def store_entry(self,entry,index=None):
        self.selection_query=None
        if index is None:self.entries.append(entry)
        else:self.entries[index]=entry
        self.entries=presets(self.entries);self.refresh_filters()
        index=self.entries.index(entry)
        self.filter_entries(select=index)
        if self.current_index()!=index:
            self.search.clear()
            if not self.matches_filters(entry):self.filters.clear_selection()
            self.filter_entries(select=index)
    def add_entry(self):
        from lingfeng.ui.settings_dialog import edit_subpage
        dialog=ProgressionEntryDialog(parent=self)
        edit_subpage(self,dialog,lambda:self.store_entry(dialog.value()))
    def edit_entry(self):
        from lingfeng.ui.settings_dialog import edit_subpage
        index=self.current_index()
        if index is None:return
        dialog=ProgressionEntryDialog(self.entries[index],self)
        edit_subpage(self,dialog,lambda:self.store_entry(dialog.value(),index))
    def remove_entry(self):
        index=self.current_index()
        if index is not None and len(self.entries)>1:self.entries.pop(index);self.refresh_filters();self.filter_entries()
    def value(self):return copy.deepcopy(self.entries)

ProgressionSettingsDialog=ProgressionManagerDialog

class ProgressionDialog(QDialog):
    def __init__(self,project,cid,values,parent=None):
        super().__init__(parent);self.setWindowTitle(tr('应用和弦进行'));self.project=project;self.cid=cid
        self.setMinimumWidth(490);layout=QVBoxLayout(self)
        self.scroll=QScrollArea();self.scroll.setWidgetResizable(True);self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body=QWidget();form=QFormLayout(body);form.setContentsMargins(0,0,0,0)
        self.scroll.setWidget(body);layout.addWidget(self.scroll,1)
        self.preset=QComboBox()
        # The menu-style popup can ignore maxVisibleItems and fill the screen.
        self.preset.setStyleSheet('QComboBox { combobox-popup: 0; }')
        self.preset.setMaxVisibleItems(10)
        self.preset.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.preset.setMinimumContentsLength(24)
        view=QListView(self.preset)
        view.setStyleSheet('QListView::item { padding: 4px 6px; }')
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.preset.setView(view)
        self.entries=presets(values)
        for entry in self.entries:
            label=preset_label(entry)
            self.preset.addItem(label,entry['sequence'])
            self.preset.setItemData(self.preset.count()-1,label+'\n'+recipe_summary(entry),Qt.ItemDataRole.ToolTipRole)
        if self.preset.count()>self.preset.maxVisibleItems():
            view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        form.addRow(tr('预设'),self.preset)
        dest=targets(project,cid,1);context=display_context(project.context_at(dest[0].start if dest else 0))
        self.tonic=tonic_selector(context.tonic,context.mode)
        form.addRow(tr('主音'),self.tonic)
        self.sequence=QLineEdit(self.preset.currentData() or '',self);self.sequence.hide()
        self.roman=QLabel();self.roman.setWordWrap(True);self.roman.setTextFormat(Qt.TextFormat.PlainText);form.addRow(tr('罗马数字进行'),self.roman)
        self.resolved=QLabel();self.resolved.setWordWrap(True);self.resolved.setTextFormat(Qt.TextFormat.PlainText);form.addRow(tr('和弦名称（所选主音）'),self.resolved)
        self.preset.currentIndexChanged.connect(lambda:self.sequence.setText(self.preset.currentData() or ''))
        self.pattern=QComboBox();form.addRow(tr('节奏型'),self.pattern)
        from lingfeng.platform.chord_preferences import default_velocity
        self.velocity_check=QCheckBox(tr('统一力度'));self.velocity=QSpinBox();self.velocity.setRange(1,127);self.velocity.setValue(default_velocity('harmony'));form.addRow(self.velocity_check,self.velocity)
        self.gate_check=QCheckBox(tr('统一发音长度'));self.gate=QSpinBox();self.gate.setRange(5,100);self.gate.setValue(90);self.gate.setSuffix('%');form.addRow(self.gate_check,self.gate)
        self.info=QLabel();self.info.setWordWrap(True);form.addRow(self.info)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);layout.addWidget(self.buttons);self.buttons.accepted.connect(self.accept);self.buttons.rejected.connect(self.reject)
        self.sequence.textChanged.connect(self.refresh);self.tonic.currentIndexChanged.connect(self.refresh);self.refresh()
        self.resize(550,min(430,int(self.screen().availableGeometry().height()*.7)))
    def refresh(self):
        try:
            seq=tokens(self.sequence.text());dest=targets(self.project,self.cid,len(seq));available=common_patterns(self.project,dest)
            self.roman.setText(progression_label(self.sequence.text()))
            tonic=self.tonic.currentData()
            tonic_name=self.tonic.currentData(Qt.ItemDataRole.UserRole+1)
            self.resolved.setText(' – '.join(recipe_chord_name(token,tonic,tonic_name) for token in seq))
            old=self.pattern.currentData();self.pattern.clear()
            for key in available:self.pattern.addItem(tr(PATTERNS[key]),key)
            self.pattern.setCurrentIndex(max(0,self.pattern.findData(old)))
            entry=self.entries[self.preset.currentIndex()] if self.preset.currentIndex()>=0 else {}
            summary=recipe_summary(entry) if entry.get('sequence')==self.sequence.text() else ''
            self.info.setText((summary+'\n' if summary else '')+tr('将替换 {0} 个现有和弦；到工程末尾停止。全部按所选主音解释，区间和谱面调号不变。',len(dest)))
            self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(dest))
        except ValueError as exc:self.roman.clear();self.resolved.clear();self.info.setText(str(exc));self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
    def value(self):return dict(text=self.sequence.text(),tonic=self.tonic.currentData(),tonic_name=self.tonic.currentData(Qt.ItemDataRole.UserRole+1),pattern=self.pattern.currentData(),velocity=self.velocity.value() if self.velocity_check.isChecked() else None,gate=self.gate.value()/100 if self.gate_check.isChecked() else None)
