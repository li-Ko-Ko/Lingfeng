"""Choose the General MIDI percussion onsets and inks used by rhythm guides."""
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QColorDialog, QDialog, QDialogButtonBox,
    QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton, QStyledItemDelegate, QTableWidget, QTableWidgetItem,
    QVBoxLayout,
)

from lingfeng.platform.i18n import tr
from lingfeng.ui.drum_pattern_picker import GroupedKitCombo
from lingfeng.ui.rhythm_guides import DEFAULT_COLOR, GUIDE_PIECES, GUIDE_PITCHES, guide_preferences
from lingfeng.ui.theme import PANEL_BORDERS, is_dark


class PieceCheckDelegate(QStyledItemDelegate):
    """Treat a click on the kit piece's name like a click on its checkbox."""
    def editorEvent(self,event,model,option,index):
        if (event.type()==QEvent.Type.MouseButtonRelease and event.button()==Qt.MouseButton.LeftButton
                and option.rect.contains(event.position().toPoint())
                and index.flags() & Qt.ItemFlag.ItemIsEnabled):
            role=Qt.ItemDataRole.CheckStateRole
            checked=model.data(index,role)==Qt.CheckState.Checked.value
            state=Qt.CheckState.Unchecked if checked else Qt.CheckState.Checked
            return model.setData(index,state.value,role)
        return super().editorEvent(event,model,option,index)


class RhythmGuideMenu(QMenu):
    """Keep the leading check indicator independent of the trailing guide color."""
    def __init__(self,title,parent):
        super().__init__(title,parent)
        self.setObjectName('rhythmGuideMenu')

    def paintEvent(self,event):
        super().paintEvent(event)
        painter=QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(PANEL_BORDERS[is_dark()]))
        for action in self.actions():
            ink=action.property('guideColor')
            if ink and action.isVisible():
                rect=self.actionGeometry(action)
                painter.setOpacity(1 if action.isEnabled() else .5)
                painter.setBrush(QColor(ink))
                painter.drawRoundedRect(rect.right()-18,rect.center().y()-5,10,10,2,2)


class ThumbnailPiecesMenu(QMenu):
    """Leave the checklist open while the user adjusts several thumbnail rows."""
    def __init__(self,title,parent):
        super().__init__(title,parent)
        self.setObjectName('rhythmGuideMenu')

    def mouseReleaseEvent(self,event):
        action=self.actionAt(event.position().toPoint())
        if event.button()==Qt.MouseButton.LeftButton and action and action.isCheckable():
            action.trigger();event.accept();return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self,event):
        action=self.activeAction()
        if event.key()==Qt.Key.Key_Space and action and action.isCheckable():
            action.trigger();event.accept();return
        super().keyPressEvent(event)


class ThumbnailPiecesDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        from lingfeng.music.percussion import KIT_LABELS
        from lingfeng.ui.drum_roll import kit_name

        self.setWindowTitle(tr('节奏块缩略图鼓件'))
        layout = QVBoxLayout(self)
        self.pieces = QListWidget()
        self.pieces.setAccessibleName(self.windowTitle())
        self.pieces.setItemDelegate(PieceCheckDelegate(self.pieces))
        layout.addWidget(self.pieces)
        standard = range(35, 35 + len(KIT_LABELS))
        pitches = sorted(set(standard).union(owner.drum_lane.thumbnails().pitches))
        self.other_hidden = owner.thumbnail_hidden_pitches.difference(pitches)
        self.items = {}
        for pitch in pitches:
            label = f'{kit_name(pitch)} · {pitch}' if pitch in standard else kit_name(pitch)
            item = QListWidgetItem(label, self.pieces)
            item.setCheckState(Qt.CheckState.Unchecked if pitch in owner.thumbnail_hidden_pitches else Qt.CheckState.Checked)
            self.items[pitch] = item

        kinds = QDialogButtonBox.StandardButton
        buttons = QDialogButtonBox(kinds.Ok | kinds.Cancel | kinds.RestoreDefaults)
        buttons.button(kinds.RestoreDefaults).setText(tr('恢复默认设置'))
        buttons.button(kinds.RestoreDefaults).clicked.connect(self.restore_defaults)
        buttons.button(kinds.Ok).setText(tr('确定'))
        buttons.button(kinds.Cancel).setText(tr('取消'))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def restore_defaults(self):
        from lingfeng.ui.drum_thumbnail import DEFAULT_THUMBNAIL_PITCHES
        self.other_hidden = set(range(128)).difference(self.items)
        for pitch, item in self.items.items():
            item.setCheckState(Qt.CheckState.Checked if pitch in DEFAULT_THUMBNAIL_PITCHES else Qt.CheckState.Unchecked)

    def hidden_pitches(self):
        return self.other_hidden | {pitch for pitch, item in self.items.items() if item.checkState() == Qt.CheckState.Unchecked}


class RhythmGuideDialog(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr('节奏组提示'))
        self.resize(560, 390)
        root = QVBoxLayout(self)
        self.enabled = QCheckBox(tr('显示节奏组提示'))
        root.addWidget(self.enabled, 0, Qt.AlignmentFlag.AlignLeft)

        self.table = QTableWidget(0, 3)
        self.table.setObjectName('rhythmGuideTable')
        self.table.setItemDelegateForColumn(0,PieceCheckDelegate(self.table))
        self.table.setHorizontalHeaderLabels([tr('启用鼓件'), tr('GM 音符'), tr('边线颜色')])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(2, 134)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        root.addWidget(self.table, 1)

        edit = QHBoxLayout()
        root.addLayout(edit)
        label = QLabel(tr('鼓件'))
        self.choices = GroupedKitCombo(tr, lambda key: GUIDE_PITCHES[key][0])
        label.setBuddy(self.choices)
        self.choices.setAccessibleName(label.text())
        edit.addWidget(label)
        edit.addWidget(self.choices, 1)
        self.add_button = QPushButton(tr('添加'))
        self.remove_button = QPushButton(tr('移除所选鼓件'))
        edit.addWidget(self.add_button)
        edit.addWidget(self.remove_button)
        self.add_button.clicked.connect(self.add_piece)
        self.remove_button.clicked.connect(self.remove_piece)
        self.table.itemSelectionChanged.connect(self.update_remove_button)

        kinds = QDialogButtonBox.StandardButton
        self.buttons = QDialogButtonBox(kinds.RestoreDefaults | kinds.Ok | kinds.Cancel)
        self.buttons.button(kinds.RestoreDefaults).setText(tr('恢复默认设置'))
        self.buttons.button(kinds.RestoreDefaults).clicked.connect(lambda: self.load(guide_preferences(None)))
        self.buttons.button(kinds.Ok).setText(tr('确定'))
        self.buttons.button(kinds.Cancel).setText(tr('取消'))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)
        self.load(guide_preferences(settings))

    def load(self, settings):
        self.enabled.setChecked(settings['enabled'])
        self.table.setRowCount(0)
        for entry in settings['items']:
            self.append_row(entry['piece'], entry['enabled'], entry['color'])
        self.refresh_choices()
        if self.table.rowCount():
            self.table.selectRow(0)
        self.update_remove_button()

    def append_row(self, piece, enabled, ink):
        row = self.table.rowCount()
        self.table.insertRow(row)
        name = QTableWidgetItem(tr(GUIDE_PIECES[piece]))
        name.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
        name.setCheckState(Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)
        name.setData(Qt.ItemDataRole.UserRole, piece)
        self.table.setItem(row, 0, name)
        pitches = QTableWidgetItem(', '.join(str(pitch) for pitch in GUIDE_PITCHES[piece]))
        pitches.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table.setItem(row, 1, pitches)
        button = QPushButton()
        button.setAccessibleName(tr('边线颜色') + ' · ' + name.text())
        self.show_color(button, QColor(ink))
        button.clicked.connect(lambda: self.choose_color(button, name))
        self.table.setCellWidget(row, 2, button)
        self.table.setRowHeight(row, max(button.sizeHint().height() + 3, self.fontMetrics().height() + 12))

    def show_color(self, button, ink):
        swatch = QPixmap(22, 14)
        swatch.fill(ink)
        painter = QPainter(swatch)
        painter.setPen(self.palette().mid().color())
        painter.drawRect(0, 0, swatch.width() - 1, swatch.height() - 1)
        painter.end()
        button.setIcon(QIcon(swatch))
        button.setText(ink.name().upper())

    def choose_color(self, button, name):
        self.table.selectRow(name.row())
        ink = QColorDialog.getColor(QColor(button.text()), self, button.accessibleName())
        if ink.isValid():
            self.show_color(button, ink)

    def refresh_choices(self):
        selected = {self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) for row in range(self.table.rowCount())}
        self.choices.clear()
        for key in sorted(GUIDE_PIECES, key=lambda piece: GUIDE_PITCHES[piece][0]):
            if key not in selected:
                numbers = ', '.join(map(str, GUIDE_PITCHES[key]))
                self.choices.addItem(f'{tr(GUIDE_PIECES[key])} · GM {numbers}', key)
        self.add_button.setEnabled(self.choices.count() > 0)
        self.choices.setEnabled(self.choices.count() > 0)

    def update_remove_button(self):
        self.remove_button.setEnabled(bool(self.table.selectedItems()))

    def add_piece(self):
        piece = self.choices.currentData()
        if piece is not None:
            self.append_row(piece, True, DEFAULT_COLOR)
            self.table.selectRow(self.table.rowCount() - 1)
            self.refresh_choices()

    def remove_piece(self):
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)
            self.refresh_choices()
            if self.table.rowCount():
                self.table.selectRow(min(row, self.table.rowCount() - 1))
            self.update_remove_button()

    def value(self):
        items = []
        for row in range(self.table.rowCount()):
            name = self.table.item(row, 0)
            items.append(dict(piece=name.data(Qt.ItemDataRole.UserRole),
                              enabled=name.checkState() == Qt.CheckState.Checked,
                              color=self.table.cellWidget(row, 2).text().lower()))
        return dict(enabled=self.enabled.isChecked(), items=items)
