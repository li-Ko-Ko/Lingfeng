"""Searchable application settings backed by the commands used by the editor."""
from PySide6.QtCore import QEvent, QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QMenu, QPushButton, QScrollArea, QStackedWidget,
    QSpinBox, QVBoxLayout, QWidget,
)

from lingfeng.platform.i18n import EN, tr


EDITOR_DESCRIPTIONS = {
    '音源与音色…': '为旋律、和弦与节奏轨选择音源，试听乐器与鼓组音色。',
    'MIDI 键盘输入…': '选择 MIDI 键盘和目标轨道，暂停时逐步录入，播放时实时录入。',
    '音符与力度…': '调整新建人声、乐器与和弦的默认力度，以及和弦右键菜单中的常用力度。',
    '和弦性质…': '选择快速创建和弦时可用的性质，调整它们在右键菜单中的顺序。',
    '和弦识别音域…': '设置扫描和弦块 MIDI 时使用的低音及和弦音域。',
    '右键菜单…': '调整右键命令组的顺序，选择哪些组显示为子菜单。',
}


def title(text):
    return text.split('\t', 1)[0].replace('&&', '\0').replace('&', '').replace('\0', '&')


def child_menus(menu):
    # Keep Qt's menu ownership intact. Looking up a submenu from a transient
    # QAction wrapper can invalidate its children in PySide6.
    children = menu.findChildren(QMenu, options=Qt.FindChildOption.FindDirectChildrenOnly)
    return {child.menuAction(): child for child in children}


def number_row(parent, label, spin):
    row = QWidget(parent)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(QLabel(label))
    spin.setAccessibleName(label)
    spin.setKeyboardTracking(False)
    layout.addWidget(spin)
    return row


def wheel_speed_control(window, parent):
    from lingfeng.ui.piano_roll import WHEEL_SCROLL_MIN, WHEEL_SCROLL_MAX
    speed = QDoubleSpinBox()
    speed.setRange(WHEEL_SCROLL_MIN, WHEEL_SCROLL_MAX)
    speed.setSingleStep(0.25)
    speed.setValue(window.roll_wheel_speed)
    speed.valueChanged.connect(window.set_roll_wheel_speed)
    return number_row(parent, tr('卷帘滚轮速度'), speed)


class NavigatorHeightSpin(QSpinBox):
    def __init__(self, window):
        from lingfeng.ui.piano_roll import NAVIGATOR_MIN_HEIGHT, NAVIGATOR_MAX_HEIGHT
        super().__init__()
        self.navigator = window.navigator
        self.setRange(NAVIGATOR_MIN_HEIGHT, NAVIGATOR_MAX_HEIGHT)
        self.sync(window.navigator_height is None)
        window.navigator_auto_height_action.toggled.connect(self.sync)
        self.valueChanged.connect(window.set_navigator_height)

    def sync(self, automatic):
        with QSignalBlocker(self):
            self.setValue(self.navigator.preferred_height())
        self.setEnabled(not automatic)


def navigator_height_control(window, parent):
    return number_row(parent, tr('导航器高度（像素）'), NavigatorHeightSpin(window))


def edit_subpage(parent, dialog, apply=None):
    settings = parent.window()
    if isinstance(settings, SettingsDialog):
        settings.edit(dialog, apply)
    elif dialog.exec() == QDialog.DialogCode.Accepted and apply is not None:
        apply()


class SettingRow(QWidget):
    def __init__(self, actions, section, *, choice=False, description=''):
        super().__init__()
        self.actions = actions
        self.section = section
        self.choice = choice
        self.editor_description = description
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        factory = getattr(actions[0], 'settings_control_factory', None)
        self.custom_control = factory is not None
        if factory is not None:
            self.control = factory(self)
        elif choice:
            self.control = QComboBox()
            self.control.setAccessibleName(section[-1])
            for action in actions:
                self.control.addItem(title(action.text()))
            self.control.activated.connect(self.choose)
        else:
            action = actions[0]
            self.control = QCheckBox() if action.isCheckable() else QPushButton()
            if isinstance(self.control, QPushButton):
                self.control.setAutoDefault(False)
            self.control.clicked.connect(action.trigger)
        layout.addWidget(self.control, 0, Qt.AlignmentFlag.AlignLeft)
        self.description = QLabel()
        self.description.setWordWrap(True)
        self.description.setObjectName('settingsDescription')
        layout.addWidget(self.description)
        for action in actions:
            action.changed.connect(self.sync)
        self.sync()

    def choose(self, index):
        if index >= 0:
            self.actions[index].trigger()

    def sync(self):
        if self.custom_control:
            action = self.actions[0]
            self.control.setEnabled(action.isEnabled())
        elif self.choice:
            selected = -1
            for i, action in enumerate(self.actions):
                self.control.setItemText(i, title(action.text()))
                self.control.model().item(i).setEnabled(action.isEnabled())
                if action.isChecked():
                    selected = i
            with QSignalBlocker(self.control):
                self.control.setCurrentIndex(selected)
            self.control.setEnabled(any(action.isEnabled() for action in self.actions))
            action = self.actions[max(0, selected)]
        else:
            action = self.actions[0]
            self.control.setText(title(action.text()))
            self.control.setEnabled(action.isEnabled())
            if action.isCheckable():
                with QSignalBlocker(self.control):
                    self.control.setChecked(action.isChecked())
        hint = self.editor_description or action.toolTip()
        self.control.setToolTip(hint)
        show_hint = bool(hint and hint.rstrip('….') != title(action.text()).rstrip('….'))
        self.description.setText(hint if show_hint else '')
        self.description.setVisible(show_hint)


class SettingsDialog(QDialog):
    def __init__(self, owner, settings_menu, *, category=None):
        super().__init__(owner)
        self.setWindowTitle(tr('设置'))
        self.resize(880, 640)
        self.setMinimumSize(580, 420)
        self.setStyleSheet('''
            QListWidget::item { padding: 7px 8px; }
            QLabel#settingsTitle { font-size: 20px; font-weight: 600; }
            QLabel#settingsSection { font-size: 14px; font-weight: 600; }
        ''')
        root = QVBoxLayout(self)
        self.views = QStackedWidget()
        root.addWidget(self.views)
        overview = QWidget()
        self.views.addWidget(overview)
        root = QVBoxLayout(overview)
        root.setContentsMargins(0, 0, 0, 0)
        self.editor = None
        self.close_result = None
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr('搜索设置…'))
        self.search.setAccessibleName(self.search.placeholderText())
        self.search.setClearButtonEnabled(True)
        root.addWidget(self.search)
        body = QHBoxLayout()
        root.addLayout(body, 1)
        self.list = QListWidget()
        self.list.setMinimumWidth(160)
        self.list.setMaximumWidth(250)
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setAccessibleName(tr('设置分类'))
        body.addWidget(self.list, 1)
        self.stack = QStackedWidget()
        body.addWidget(self.stack, 3)
        self.pages = []
        # Match both interface languages, including titles with more than one translation.
        self.aliases = {}
        for zh, en in EN.items():
            names = f'{zh} {en}'.casefold()
            for name in (zh, en):
                self.aliases.setdefault(name, []).append(names)
        categories = child_menus(settings_menu)
        for action in settings_menu.actions():
            if action in categories:
                self.add_page(categories[action])
        empty = QLabel(tr('没有匹配的设置。'))
        empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.add_scroll_page(empty)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(tr('关闭'))
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.list.currentRowChanged.connect(self.show_category)
        self.search.textChanged.connect(self.filter_settings)
        self.filter_settings('')
        if category:
            self.select_category(category)

    @property
    def scroll(self):
        return self.stack.currentWidget()

    def edit(self, dialog, apply):
        """Show a transactional preferences editor in the same window."""
        previous = self.editor
        previous_page = self.views.currentWidget()
        self.editor = dialog
        page = QWidget()
        layout = QVBoxLayout(page)
        section = previous.windowTitle() if previous is not None else self.list.currentItem().text()
        heading = QLabel(f'{section} › {dialog.windowTitle()}')
        heading.setObjectName('settingsTitle')
        layout.addWidget(heading)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        layout.addWidget(scroll)
        dialog.setParent(scroll.viewport(), Qt.WindowType.Widget)
        scroll.setWidget(dialog)
        self.views.addWidget(page)
        self.views.setCurrentWidget(page)
        dialog.show()
        dialog.setFocus()

        def finished(result):
            self.editor = previous
            self.views.setCurrentWidget(previous_page)
            self.views.removeWidget(page)
            page.deleteLater()
            if result == QDialog.DialogCode.Accepted and apply is not None:
                apply()
            if self.close_result is not None:
                self.done(self.close_result)

        dialog.finished.connect(finished)

    def keyPressEvent(self, event):
        if self.editor is not None and event.key() == Qt.Key.Key_Escape:
            self.editor.reject()
            return
        super().keyPressEvent(event)

    def done(self, result):
        if self.editor is not None:
            self.close_result = result
            self.editor.reject()
            return
        super().done(result)

    def add_scroll_page(self, page):
        page.setObjectName('settingsPage')
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        self.stack.addWidget(scroll)

    def add_page(self, menu):
        name = title(menu.title())
        self.list.addItem(name)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        heading = QLabel(name)
        heading.setObjectName('settingsTitle')
        heading.setWordWrap(True)
        layout.addWidget(heading)
        rows = []
        headings = {}
        descriptions = {tr(key): tr(hint) for key, hint in EDITOR_DESCRIPTIONS.items()}

        def add_actions(current, path):
            used_groups = set()
            children = child_menus(current)
            for action in current.actions():
                if action.isSeparator() or not action.isVisible():
                    continue
                child = children.get(action)
                if child is not None:
                    add_actions(child, (*path, title(child.title())))
                    continue
                group = action.actionGroup()
                choice = group is not None and group.isExclusive()
                if choice and group in used_groups:
                    continue
                if choice:
                    used_groups.add(group)
                if len(path) > 1 and path not in headings:
                    label = QLabel(' › '.join(path[1:]))
                    label.setObjectName('settingsSection')
                    label.setWordWrap(True)
                    headings[path] = label
                    layout.addWidget(label)
                actions = ([a for a in current.actions() if a.actionGroup() is group and a.isVisible()]
                           if choice else [action])
                description = descriptions.get(title(action.text()), '')
                row = SettingRow(actions, path, choice=choice, description=description)
                keys = [*path, description, *(s for a in actions for s in (title(a.text()), a.toolTip()))]
                terms = ' '.join(s for key in keys for s in self.aliases.get(key, [key.casefold()]))
                rows.append((row, terms))
                layout.addWidget(row)

        add_actions(menu, (name,))
        layout.addStretch()
        self.pages.append((rows, headings))
        self.add_scroll_page(page)

    def select_category(self, category):
        for i in range(self.list.count()):
            if self.list.item(i).text() in (category, tr(category)):
                if self.list.item(i).isHidden():
                    self.search.clear()
                self.list.setCurrentRow(i)
                return

    def show_category(self, index):
        target = index if index >= 0 else len(self.pages)
        self.stack.setCurrentIndex(target)
        self.scroll.verticalScrollBar().setValue(0)

    def filter_settings(self, query):
        terms = query.casefold().split()
        visible = []
        for i, (rows, headings) in enumerate(self.pages):
            sections = set()
            for row, keywords in rows:
                match = all(term in keywords for term in terms)
                row.setVisible(match)
                if match:
                    sections.add(row.section)
            for path, label in headings.items():
                label.setVisible(path in sections)
            self.list.item(i).setHidden(not sections)
            if sections:
                visible.append(i)
        if self.list.currentRow() not in visible:
            index = visible[0] if visible else -1
            self.list.setCurrentRow(index)
            self.show_category(index)
        self.scroll.verticalScrollBar().setValue(0)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            for rows, _ in getattr(self, 'pages', ()):
                for row, _ in rows:
                    row.sync()
