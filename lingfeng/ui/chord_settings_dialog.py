"""Quick-chord selection and the complete quality reference."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from lingfeng.music.model import QUALITIES, SHARP
from lingfeng.music.chord_aliases import aliases_for
from lingfeng.platform.chord_preferences import custom_aliases
from lingfeng.ui.workspace_tabs import WorkspaceTabs
from lingfeng.music.quality_catalog import written_quality, yue2_lossless_quality
from lingfeng.platform.chord_preferences import (DEFAULT_QUICK_QUALITIES, degree_chord_sizes,
                                               normalize_qualities,
                                               settings_dict)
from lingfeng.platform.i18n import tr


def quality_formula(code):
    """Written chord degrees, retaining compound and double-altered degrees."""
    from lingfeng.music.quality_catalog import degree_formula
    return degree_formula(code)


class ChordScanDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        from lingfeng.music.model import pitch_name
        from lingfeng.platform.chord_preferences import chord_scan_ranges
        self.setWindowTitle(tr('和弦识别音域'))
        form = QFormLayout(self)
        self.fields = []
        for label, current in zip(('低音下限', '低音上限', '和弦下限', '和弦上限'), chord_scan_ranges()):
            field = QComboBox()
            for pitch in range(21, 109):
                field.addItem(pitch_name(pitch), pitch)
            field.setCurrentIndex(field.findData(current))
            form.addRow(tr(label), field)
            self.fields.append(field)
        self.notice = QLabel()
        form.addRow(self.notice)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons)
        for field in self.fields:
            field.currentIndexChanged.connect(self.validate_ranges)
        self.validate_ranges()

    def value(self):
        return tuple(field.currentData() for field in self.fields)

    def validate_ranges(self):
        from lingfeng.platform.chord_preferences import valid_scan_ranges
        valid = valid_scan_ranges(self.value())
        self.notice.setText(tr('音域包含两端的音。') if valid else tr('低音与和弦的识别音域必须有效且互不重叠。'))
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(valid)
        return valid

    def accept(self):
        if self.validate_ranges():
            super().accept()


class ChordDegreeShortcutsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr('和弦音级快捷键'))
        form = QFormLayout(self)
        hint = QLabel(tr('在和弦轨选中和弦后，按 1–7 按各和弦起点的调性输入调内和弦。'))
        hint.setWordWrap(True)
        form.addRow(hint)
        self.fields = []
        for degree, size in enumerate(degree_chord_sizes(), 1):
            field = QComboBox()
            field.addItem(tr('三和弦'), 3)
            field.addItem(tr('七和弦'), 4)
            field.setCurrentIndex(field.findData(size))
            form.addRow(str(degree), field)
            self.fields.append(field)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def value(self):
        return tuple(field.currentData() for field in self.fields)


class ChordQualityReference(QWidget):
    """Searchable catalogue shared by the settings and the chord picker."""

    def __init__(self, labels, root=0, parent=None):
        super().__init__(parent)
        self.labels = labels
        box = QVBoxLayout(self)
        controls = QHBoxLayout()
        controls.addWidget(QLabel(tr('预览根音')))
        self.preview_root = QComboBox()
        for pc, name in enumerate(SHARP):
            self.preview_root.addItem(name, pc)
        self.preview_root.setCurrentIndex(root % 12)
        controls.addWidget(self.preview_root)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr('搜索名称、性质或数字关系'))
        self.search.setClearButtonEnabled(True)
        controls.addWidget(self.search, 1)
        box.addLayout(controls)
        self.codes = [q for q in QUALITIES if q in labels]
        self.preview = QTableWidget(len(self.codes), 3)
        self.preview.setHorizontalHeaderLabels([tr('和弦名称'), tr('和弦性质'), tr('数字关系（根音 = 1）')])
        self.preview.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.preview.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.preview.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.preview.verticalHeader().setVisible(False)
        self.preview.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.preview.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.preview.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        box.addWidget(self.preview, 1)
        note = QLabel(tr('数字以和弦根音为 1，保留升降号及 9、11、13 等扩展音；同义名称分别列出。'))
        note.setWordWrap(True)
        box.addWidget(note)
        self.preview_root.currentIndexChanged.connect(self.update_preview)
        self.search.textChanged.connect(self.filter_preview)
        self.update_preview()

    def update_preview(self):
        root = SHARP[self.preview_root.currentData()]
        custom = custom_aliases()
        self.alias_search = []
        for row, code in enumerate(self.codes):
            names = aliases_for(code) + aliases_for(code, custom=custom)
            self.alias_search.append(' '.join(root + name for name in names).casefold())
            values = (root + written_quality(code), self.labels[code], quality_formula(code))
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, code)
                item.setToolTip(' · '.join((value, *names)) if column==1 else value)
                self.preview.setItem(row, column, item)
        self.filter_preview()

    def filter_preview(self):
        query = self.search.text().strip().casefold()
        for row in range(self.preview.rowCount()):
            text = ' '.join(self.preview.item(row, column).text() for column in range(self.preview.columnCount()))
            self.preview.setRowHidden(row, bool(query) and query not in text.casefold() and query not in self.alias_search[row])
        row = self.preview.currentRow()
        if row >= 0 and self.preview.isRowHidden(row):
            self.preview.clearSelection()


class ChordQualityPickerDialog(QDialog):
    def __init__(self, root, quality, parent=None, *, rebuilds_block=False):
        super().__init__(parent)
        self.setWindowTitle(tr('从完整和弦列表选择…'))
        self.resize(740, 560)
        self.setMinimumSize(540, 380)
        from lingfeng.music.chord_operations import quality_items
        box = QVBoxLayout(self)
        self.warning = QLabel(tr('部分和弦性质可能与 YuE2 生态不兼容。导出 YuE2 兼容版 ABC 时，无法无损转换的和弦需确认替换或省略。'))
        self.warning.setWordWrap(True)
        font = self.warning.font()
        font.setBold(True)
        self.warning.setFont(font)
        box.addWidget(self.warning)
        if rebuilds_block:
            notice = QLabel(tr('更改性质将按当前根音重新生成标准原位和弦，替换块内 MIDI。'))
            notice.setWordWrap(True)
            box.addWidget(notice)
        reference = ChordQualityReference(dict(quality_items()), root)
        self.preview, self.search = reference.preview, reference.search
        box.addWidget(reference, 1)
        self.compatibility = QLabel()
        self.compatibility.setWordWrap(True)
        box.addWidget(self.compatibility)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        box.addWidget(self.buttons)
        self.preview.itemSelectionChanged.connect(self.update_selection)
        self.search.textChanged.connect(self.update_selection)
        self.preview.itemDoubleClicked.connect(self.accept)
        if quality in reference.codes:
            row = reference.codes.index(quality)
            self.preview.selectRow(row)
            self.preview.scrollToItem(self.preview.item(row, 0))
        self.update_selection()

    def update_selection(self):
        quality = self.value()
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(quality is not None)
        if quality is None:
            text = ''
        elif yue2_lossless_quality(quality) is None:
            text = tr('此和弦性质无法无损转换为 YuE2 和弦。')
        else:
            text = tr('此和弦性质可无损转换为 YuE2 和弦。')
        self.compatibility.setText(text)

    def accept(self):
        if self.value() is not None:
            super().accept()

    def value(self):
        items = self.preview.selectedItems()
        return items[0].data(Qt.ItemDataRole.UserRole) if items and not self.preview.isRowHidden(items[0].row()) else None


class ChordSettingsDialog(QDialog):
    def __init__(self, parent=None, values=None):
        super().__init__(parent)
        self.setWindowTitle(tr('和弦性质'))
        self.resize(740, 600)
        self.setMinimumSize(570, 480)
        values = settings_dict() if values is None else values
        selected = normalize_qualities(values.get('quick_chord_qualities'))
        from lingfeng.music.chord_operations import quality_items
        self.quality_labels = dict(quality_items())

        box = QVBoxLayout(self)
        self.tabs = WorkspaceTabs()
        box.addWidget(self.tabs, 1)
        quick = QWidget()
        quick_box = QVBoxLayout(quick)
        note = QLabel(tr('勾选要用于快捷编辑的和弦性质，拖动选项可调整显示顺序。'))
        note.setWordWrap(True)
        quick_box.addWidget(note)
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        quick_box.addWidget(self.list, 1)
        self.summary = QLabel()
        quick_box.addWidget(self.summary)
        actions = QHBoxLayout()
        for label, callback in ((tr('上移'), lambda: self.move_item(-1)),
                                (tr('下移'), lambda: self.move_item(1)),
                                (tr('全选'), lambda: self.set_all(True)),
                                (tr('全不选'), lambda: self.set_all(False)),
                                (tr('恢复常用选项'), self.reset_quick)):
            button = QPushButton(label)
            button.clicked.connect(callback)
            actions.addWidget(button)
        quick_box.addLayout(actions)
        self.tabs.addTab(quick, tr('快速创建和弦'))
        self.list.itemChanged.connect(self.update_summary)
        self.populate_quick(selected)

        reference = ChordQualityReference(self.quality_labels)
        self.preview, self.preview_root, self.search = reference.preview, reference.preview_root, reference.search
        self.tabs.addTab(reference, tr('所有支持的和弦'))

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        box.addWidget(self.buttons)

    def populate_quick(self, selected):
        self.list.clear()
        order = selected + [code for code in self.quality_labels if code not in selected]
        for code in order:
            if code not in self.quality_labels:
                continue
            formula = quality_formula(code)
            item = QListWidgetItem(self.quality_labels[code] + '    ' + formula)
            item.setData(Qt.ItemDataRole.UserRole, code)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if code in selected else Qt.CheckState.Unchecked)
            item.setToolTip('C' + written_quality(code) + ' = ' + formula)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
        self.update_summary()

    def move_item(self, delta):
        row = self.list.currentRow()
        target = row + delta
        if row >= 0 and 0 <= target < self.list.count():
            item = self.list.takeItem(row)
            self.list.insertItem(target, item)
            self.list.setCurrentRow(target)

    def set_all(self, checked):
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for row in range(self.list.count()):
            self.list.item(row).setCheckState(state)

    def reset_quick(self):
        self.populate_quick(list(DEFAULT_QUICK_QUALITIES))

    def update_summary(self):
        count = sum(self.list.item(row).checkState() == Qt.CheckState.Checked for row in range(self.list.count()))
        self.summary.setText(tr('已选 {0} / {1} 个和弦性质', count, self.list.count()))

    def value(self):
        selected = [self.list.item(row).data(Qt.ItemDataRole.UserRole) for row in range(self.list.count())
                    if self.list.item(row).checkState() == Qt.CheckState.Checked]
        return {'quick_chord_qualities': selected}
