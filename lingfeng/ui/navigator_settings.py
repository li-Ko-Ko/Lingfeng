"""Navigator controls in the application settings window."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QActionGroup, QColor
from PySide6.QtWidgets import QColorDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from lingfeng.platform.i18n import tr
from lingfeng.ui.piano_roll import NAVIGATOR_DEFAULT_COLORS


class NavigatorColorEditor(QWidget):
    def __init__(self, window, parent):
        super().__init__(parent)
        self.window = window
        self.buttons = {}
        self.editing = None
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(QLabel(tr('导航颜色')))
        row = QHBoxLayout()
        root.addLayout(row)
        for role, label in (('vocal', '人声'), ('instrument', '乐器'), ('chords', '和弦')):
            button = QPushButton(tr(label))
            button.setAutoDefault(False)
            button.clicked.connect(lambda checked=False, key=role: self.edit_color(key))
            row.addWidget(button)
            self.buttons[role] = button
        reset = QPushButton(tr('恢复默认颜色'))
        reset.setAutoDefault(False)
        reset.clicked.connect(self.reset_colors)
        row.addWidget(reset)
        row.addStretch()
        self.panel = QWidget()
        self.panel_layout = QVBoxLayout(self.panel)
        self.panel_layout.setContentsMargins(0, 0, 0, 0)
        self.picker = None
        self.panel.hide()
        root.addWidget(self.panel)
        self.refresh()

    def refresh(self):
        for role, button in self.buttons.items():
            color = QColor(self.window.navigator_colors[role])
            text = '#14181e' if color.lightnessF() > .56 else '#ffffff'
            button.setStyleSheet(f'background-color: {color.name()}; color: {text}')
            button.setToolTip(color.name())

    def edit_color(self, role):
        if self.picker is None:
            self.picker = QColorDialog(self.panel)
            self.picker.setOptions(QColorDialog.ColorDialogOption.DontUseNativeDialog |
                                   QColorDialog.ColorDialogOption.NoButtons)
            self.picker.setWindowFlags(Qt.WindowType.Widget)
            self.panel_layout.addWidget(self.picker)
            buttons = QHBoxLayout()
            self.panel_layout.addLayout(buttons)
            for label, callback in (('应用', self.apply_color), ('取消', self.panel.hide)):
                button = QPushButton(tr(label))
                button.setAutoDefault(False)
                button.clicked.connect(callback)
                buttons.addWidget(button)
            buttons.addStretch()
        self.editing = role
        self.picker.setCurrentColor(QColor(self.window.navigator_colors[role]))
        self.picker.setAccessibleName(self.buttons[role].text())
        self.panel.show()

    def apply_color(self):
        colors = dict(self.window.navigator_colors)
        colors[self.editing] = self.picker.currentColor().name()
        self.window.set_navigator_appearance(self.window.navigator_layout, colors)
        self.panel.hide()
        self.refresh()

    def reset_colors(self):
        self.window.set_navigator_appearance(self.window.navigator_layout, dict(NAVIGATOR_DEFAULT_COLORS))
        self.panel.hide()
        self.refresh()


def add_navigator_settings(window, settings, view_menu, height_action):
    page = settings.addMenu(tr('导航器'))
    tracks = page.addMenu(tr('显示轨道'))
    for action in window.navigator_track_actions.values():
        tracks.addAction(action)
    layout = page.addMenu(tr('旋律排布'))
    group = QActionGroup(layout)
    for key, label in (('pitch', '按音高排列'), ('stacked', '上下排列')):
        action = layout.addAction(tr(label))
        action.setCheckable(True)
        action.setChecked(window.navigator_layout == key)
        group.addAction(action)
        action.triggered.connect(lambda checked=False, mode=key:
                                 window.set_navigator_appearance(mode, window.navigator_colors))
    colors = page.addAction(tr('导航颜色'))
    colors.settings_control_factory = lambda parent: NavigatorColorEditor(window, parent)
    height = page.addMenu(tr('导航器高度'))
    height.addAction(window.navigator_auto_height_action)
    height.addAction(height_action)
    view_menu.addSeparator()
    view_menu.addAction(tr('导航器设置…'), lambda: window.open_settings('导航器'))
