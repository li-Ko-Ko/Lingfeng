"""Browse the percussion catalog and manage the patterns embedded in a project."""
from dataclasses import replace

from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QVBoxLayout)

from lingfeng.audio.events import DRUM_DEVICE
from lingfeng.audio.playback import ProcessRouter
from lingfeng.audio.transport import Transport
from lingfeng.music.beat_groups import beat_groups
from lingfeng.music.drum_styles import DRUM_METERS, GROUPS, REFERENCE_METERS, SOURCES, TWO_BAR_PATTERNS
from lingfeng.music.catalog_tags import parse_tags, set_catalog_tags
from lingfeng.music.drums import BUILTINS, builtin_pattern
from lingfeng.music.meter import signature
from lingfeng.music.model import Context, DrumBlock, DrumPattern, Measure, Project, uid
from lingfeng.platform.i18n import tr
from lingfeng.ui.catalog_index import CatalogIndex, reference_links
from lingfeng.ui.drum_names import preset_name
from lingfeng.ui.pattern_preview import PatternPreview


class DrumPatternManager(QDialog):
    def __init__(self, owner, *, roll=None):
        super().__init__(roll or owner)
        self.owner = owner
        self.roll = roll
        self.translate = tr
        translate = self.translate
        self.setWindowTitle(translate('管理鼓型'))
        self.resize(900, 610)
        self.transport = roll.transport if roll is not None else Transport(self)
        if roll is None:
            self.transport.router_opener = lambda settings:ProcessRouter(
                {'drums':settings.get('drums', dict(device=DRUM_DEVICE, program=0))})
            self.transport.error.connect(owner.status_message)
        self.finished.connect(self.finish_preview)
        layout = QHBoxLayout(self)
        self.index = CatalogIndex(translate=translate, meter_source=True)
        layout.addWidget(self.index, 1)
        details = QVBoxLayout()
        layout.addLayout(details, 1)
        form = QFormLayout()
        details.addLayout(form)
        self.name = QLineEdit()
        self.category = QComboBox()
        self.category.setEditable(True)
        self.tags = QLineEdit()
        self.tags.setPlaceholderText(translate('用逗号分隔标签'))
        form.addRow(translate('名称'), self.name)
        form.addRow(translate('分类'), self.category)
        tag_row = QHBoxLayout()
        tag_row.addWidget(self.tags, 1)
        self.tag_button = QPushButton(translate('保存标签'))
        self.tag_button.clicked.connect(self.save_factory_tags)
        tag_row.addWidget(self.tag_button)
        form.addRow(translate('自定义标签'), tag_row)
        self.meter = QLabel()
        self.reference = QLabel()
        self.reference.setWordWrap(True)
        self.reference.setOpenExternalLinks(True)
        self.destination = QLabel()
        self.destination.setWordWrap(True)
        details.addWidget(self.meter)
        details.addWidget(self.reference)
        details.addWidget(reference_links('更多鼓型', (
            ('Lumbeat','https://lumbeat.com/drum-machine/patterns/'),
            ('Plastic','https://plastic.audio/drum-patterns/'),
            ('Super Simple Drum','https://supersimpledrum.com/gallery'),
        )))
        self.note_preview=PatternPreview()
        details.addWidget(self.note_preview)
        legend=QLabel(self.note_preview.toolTip());legend.setWordWrap(True);details.addWidget(legend)
        details.addWidget(self.destination)
        actions = QHBoxLayout()
        details.addLayout(actions)
        self.preview_button = QPushButton(translate('试听'))
        self.apply_button = QPushButton(translate('应用鼓型'))
        actions.addWidget(self.preview_button)
        actions.addWidget(self.apply_button)
        details.addStretch()
        self.copy_button = QPushButton(translate('复制为工程鼓型'))
        self.save_button = QPushButton(translate('保存名称、分类与标签'))
        self.delete_button = QPushButton(translate('删除工程鼓型…'))
        close_button = QPushButton(translate('关闭'))
        for button in (self.copy_button, self.save_button, self.delete_button, close_button):
            details.addWidget(button)
        self.preview_button.clicked.connect(self.preview)
        self.apply_button.clicked.connect(self.apply)
        self.copy_button.clicked.connect(self.copy_pattern)
        self.save_button.clicked.connect(self.save_details)
        self.delete_button.clicked.connect(self.delete_pattern)
        close_button.clicked.connect(self.accept)
        self.index.selected.connect(self.show_pattern)
        targets = self.target_blocks()
        target=targets[0] if len(targets)==1 else None
        self.refresh((target.last_pattern_edit or {}).get('pattern_id',target.pattern) if target else None)

    def target_blocks(self):
        if self.roll is not None:
            block = self.roll.block()
            return [block] if block else []
        lane = self.owner.drum_lane
        selected = lane.selected_blocks()
        if selected:
            return selected
        tick = self.owner.docked_roll().position_tick()
        return [b for b in lane.arrangement() if b.start<=tick<b.end]

    def refresh(self, selected=None):
        project = self.owner.project
        targets = self.target_blocks()
        self.target_bar=project.measures[project.measure_at(targets[0].start if targets else 0)]
        meter = self.target_bar.numerator,self.target_bar.denominator
        self.patterns = {}
        families = {key:family for family, keys in GROUPS.items() for key in keys}
        self.category.clear()
        categories = list(dict.fromkeys([*GROUPS, *(p.category for p in project.drum_patterns if p.category)]))
        self.category.addItem('', '')
        for category in categories:
            self.category.addItem(self.translate(category), category)
        rows = []
        for key,family in families.items():
            n,d = meter if meter in DRUM_METERS[key] else REFERENCE_METERS[key]
            self.patterns[key] = DrumPattern(BUILTINS[key],n,d,[],id=key,bars=2 if key in TWO_BAR_PATTERNS else 1,
                                             category=family,tags=list(project.catalog_tags.get('drums',{}).get(key,())))
        self.patterns.update((p.id,p) for p in project.drum_patterns)
        for key, pattern in self.patterns.items():
            built_in = key in BUILTINS
            name = preset_name(key,pattern.name)
            source = SOURCES[key][0] if built_in else '用户自定义'
            meters = DRUM_METERS[key] if built_in else ((pattern.numerator,pattern.denominator),)
            rows.append((key,name,meters,source))
        self.index.set_patterns(rows, selected)

    def compatible(self, pattern, blocks):
        meters = {signature(self.owner.project,b.start) for b in blocks}
        if pattern.id in BUILTINS:return meters<=DRUM_METERS[pattern.id]
        return meters=={(pattern.numerator,pattern.denominator)}

    def selected_pattern(self):
        pattern = self.patterns.get(self.index.current_id())
        if pattern is not None and pattern.id in BUILTINS:
            meter=pattern.numerator,pattern.denominator
            groups=beat_groups(self.target_bar) if meter==(self.target_bar.numerator,self.target_bar.denominator) else ()
            music = builtin_pattern(pattern.id,*meter,groups)
            return replace(pattern,hits=music.hits)
        return pattern

    def show_pattern(self, key):
        pattern = self.patterns.get(key)
        built_in = key in BUILTINS
        self.reference.setVisible(built_in)
        if built_in:
            author,url=SOURCES[key]
            n,d=REFERENCE_METERS[key]
            about=self.translate('参考拍号 {0}/{1}',n,d)
            kind=self.translate('教学鼓型')
            self.reference.setText(f'<a href="{url}">{author}</a> · {kind} · {about}')
        editable = pattern is not None and not built_in
        self.name.setReadOnly(not editable)
        self.category.setEnabled(editable)
        self.tags.setReadOnly(pattern is None)
        self.tag_button.setVisible(built_in)
        for button in (self.save_button,self.delete_button):button.setEnabled(editable)
        for button in (self.copy_button,self.preview_button):button.setEnabled(pattern is not None)
        blocks = self.target_blocks()
        can_apply = bool(pattern and blocks and self.compatible(pattern,blocks))
        self.apply_button.setEnabled(can_apply)
        if pattern is None:
            self.name.clear();self.category.setCurrentIndex(0);self.tags.clear()
            self.meter.clear();self.destination.clear()
            self.note_preview.set_music([],0,(4,4),{})
            return
        self.name.setText(preset_name(key,pattern.name))
        self.category.setCurrentIndex(max(0,self.category.findData(pattern.category)))
        self.tags.setText(', '.join(pattern.tags))
        from lingfeng.ui.drum_roll import kit_name
        preview,block=self.preview_material(self.selected_pattern())
        notes=preview.drum_hits()
        self.note_preview.set_music(notes,block.duration,preview.measures[0],
                                    {n.pitch:kit_name(n.pitch) for n in notes},
                                    self.owner.project.notation.get('beat_lines','grouped'))
        self.meter.setText(self.translate('鼓型预览 · {0}/{1} · {2} 小节 · {3} 次击打',
                                         pattern.numerator,pattern.denominator,pattern.bars,len(notes)))
        if blocks:
            first = self.owner.project.measure_at(blocks[0].start)+1
            text = self.translate('目标：从第 {0} 小节起的 {1} 个节奏块',first,len(blocks))
            if not can_apply:text += '\n'+self.translate('鼓型与目标拍号不匹配。')
            self.destination.setText(text)
        else:self.destination.clear()

    def change(self, label, operation):
        return self.owner.mutate(self.translate(label), operation, source='drum_roll' if self.roll is not None else 'drums')

    def copy_pattern(self):
        source = self.selected_pattern()
        if source is None:return
        name = preset_name(source.id,source.name)
        base = self.translate('{0} 副本',name)
        names = {p.name for p in self.owner.project.drum_patterns}
        name = base
        suffix = 2
        while name in names:
            name = f'{base} {suffix}'
            suffix += 1
        copied = replace(source, id=uid(), name=name, hits=[replace(h) for h in source.hits], tags=list(source.tags))
        if self.change('复制为工程鼓型',lambda p:p.drum_patterns.append(copied)):
            self.refresh(copied.id)
            self.name.setFocus();self.name.selectAll()

    def save_details(self):
        key = self.index.current_id()
        if not key or key in BUILTINS:return
        pattern = self.patterns[key]
        name = self.name.text().strip()
        if not name:
            self.name.setFocus()
            return
        index = self.category.findText(self.category.currentText())
        category = self.category.itemData(index) if index>=0 else self.category.currentText().strip()
        tags = parse_tags(self.tags.text())
        updated = replace(pattern, name=name, category=category, tags=tags)
        if updated!=pattern and self.change('保存名称、分类与标签',
                lambda p:setattr(p,'drum_patterns',[updated if item.id==key else item for item in p.drum_patterns])):
            self.refresh()

    def save_factory_tags(self):
        key = self.index.current_id()
        if key not in BUILTINS:return
        tags = parse_tags(self.tags.text())
        if self.owner.project.catalog_tags.get('drums',{}).get(key,[])==tags:return
        if self.change('保存标签',lambda p:set_catalog_tags(p,'drums',key,tags)):
            self.refresh()

    def delete_pattern(self):
        key = self.index.current_id()
        if not key or key in BUILTINS:return
        pattern = self.patterns[key]
        affected = sum(b.pattern==key for b in self.owner.project.drum_blocks)
        prompt = self.translate('删除工程鼓型“{0}”？此操作可以撤销。',pattern.name)
        if affected:prompt += '\n'+self.translate('将保留 {0} 个已用节奏块的鼓点和播放效果。',affected)
        if QMessageBox.question(self,self.windowTitle(),prompt)!=QMessageBox.StandardButton.Yes:return
        def remove(project):
            project.drum_patterns = [p for p in project.drum_patterns if p.id!=key]
            for block in project.drum_blocks:
                if block.pattern!=key:continue
                block.pattern = ''
                if block.hits is None:
                    block.hits = [replace(hit) for hit in pattern.hits]
                    block.bars = pattern.bars
        if self.change('删除工程鼓型…',remove):self.refresh()

    def apply(self):
        from lingfeng.music.drums import apply_drum_pattern
        key = self.index.current_id()
        pattern = self.patterns.get(key)
        blocks = self.target_blocks()
        if not pattern or not blocks or not self.compatible(pattern,blocks):return
        changes=[apply_drum_pattern(self.owner.project,b,key) for b in blocks]
        if changes==blocks:return
        def assign(project):
            for b in changes:project.put_drum_block(b)
        if self.change('应用鼓型',assign):self.refresh(key)

    def preview_material(self,pattern):
        project = self.owner.project
        groups=(self.target_bar.beat_groups
                if (pattern.numerator,pattern.denominator)==(self.target_bar.numerator,self.target_bar.denominator)
                else ())
        bar = Measure(pattern.numerator,pattern.denominator,beat_groups=groups)
        length = pattern.bars*bar.ticks
        block = DrumBlock(0,length,'',hits=pattern.hits,bars=pattern.bars)
        preview = Project(bpm=project.bpm,measures=[bar]*pattern.bars,contexts=[Context(0,length)],
                          drum_blocks=[block],audio=project.audio,drum_volume=project.drum_volume)
        return preview,block

    def preview(self):
        pattern=self.selected_pattern()
        if not pattern:return
        preview,block=self.preview_material(pattern)
        project=self.owner.project
        try:
            self.transport.hidden_drum_pitches=self.owner.transport.hidden_drum_pitches
            self.transport.configure(project.audio)
            self.transport.set_volumes(dict(project.volumes,drums=project.drum_volume))
            self.transport.audition_drum_blocks(preview,[block])
        except (RuntimeError,OSError) as exc:self.owner.status_message(str(exc))

    def finish_preview(self, *_):
        if self.roll is None:self.transport.close()
        else:self.transport.cancel_auditions()
