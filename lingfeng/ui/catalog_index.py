"""Searchable name and tag index shared by the music catalogs."""
from PySide6.QtCore import Qt, QSignalBlocker, Signal
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMenu, QToolButton, QVBoxLayout, QWidget)

from lingfeng.platform.i18n import tr
from lingfeng.music.catalog_tags import unique_tags


class _TagMenu(QMenu):
    """Let the user check several tags in one visit to the menu."""
    def mouseReleaseEvent(self, event):
        action = self.actionAt(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and action and action.isCheckable():
            action.trigger()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        action = self.activeAction()
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter) and action and action.isCheckable():
            action.trigger()
            event.accept()
            return
        super().keyPressEvent(event)


class TagFilter(QToolButton):
    changed = Signal()
    leaf_limit = 12

    def __init__(self, parent=None, *, translate=tr):
        super().__init__(parent)
        self.translate = translate
        self.actions_by_tag = {}
        self.chosen = set()
        self.setAccessibleName(translate('标签索引'))
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.set_available([])

    def set_available(self, labels, *, groups=None):
        previous = self.menu()
        menu = _TagMenu(self)
        self.setMenu(menu)
        if previous is not None:previous.deleteLater()
        menu.addAction(self.translate('同时匹配勾选的标签')).setEnabled(False)
        self.clear_action = menu.addAction(self.translate('清除标签筛选'), self.clear_selection)
        menu.addSeparator()
        self.actions_by_tag = {}
        self.group_menus = []
        labels = sorted(unique_tags(labels), key=str.casefold)
        if len(labels) <= self.leaf_limit:
            self.add_tag_actions(menu,labels)
        else:
            families = {label.casefold():family for label,family in (groups or {}).items()}
            grouped = {}
            for label in labels:
                family = families.get(label.casefold(),'自定义标签')
                grouped.setdefault(family,[]).append(label)
            for family in sorted(grouped,key=lambda f:(f=='自定义标签',self.translate(f).casefold())):
                self.add_group(menu,self.translate(family),grouped[family])
        self.chosen.intersection_update(self.actions_by_tag)
        self.update_caption()

    def add_group(self, parent, title, labels):
        submenu = _TagMenu(parent)
        parent.addMenu(submenu)
        self.group_menus.append((submenu,title,{label.casefold() for label in labels}))
        if len(labels) <= self.leaf_limit:
            self.add_tag_actions(submenu,labels)
            return
        # Keep every branch short, including libraries with many user-supplied tags.
        pages = min(self.leaf_limit,(len(labels)+self.leaf_limit-1)//self.leaf_limit)
        for page in range(pages):
            part = labels[page*len(labels)//pages:(page+1)*len(labels)//pages]
            self.add_group(submenu,f'{part[0]} … {part[-1]}',part)

    def add_tag_actions(self, menu, labels):
        for label in labels:
            key = label.casefold()
            action = menu.addAction(label.replace('&','&&'))
            action.setData(label)
            action.setCheckable(True)
            action.setChecked(key in self.chosen)
            action.toggled.connect(lambda checked, k=key: self.toggle_tag(k, checked))
            self.actions_by_tag[key] = action

    def toggle_tag(self, key, checked):
        if checked:self.chosen.add(key)
        else:self.chosen.discard(key)
        self.update_caption()
        self.changed.emit()

    def clear_selection(self):
        for key in tuple(self.chosen):
            action = self.actions_by_tag[key]
            with QSignalBlocker(action):
                action.setChecked(False)
        self.chosen.clear()
        self.update_caption()
        self.changed.emit()

    def matches(self, labels):
        return self.chosen.issubset(label.casefold() for label in labels)

    def update_caption(self):
        for menu, title, keys in self.group_menus:
            count = len(self.chosen.intersection(keys))
            title = title.replace('&','&&')
            menu.setTitle(f'{title} ({count})' if count else title)
        labels = [action.data() for key, action in self.actions_by_tag.items() if key in self.chosen]
        tip = self.translate('同时匹配勾选的标签')
        if labels:
            first = labels[0] if len(labels[0]) <= 22 else labels[0][:21]+'…'
            first = first.replace('&','&&')
            self.setText(first if len(labels)==1 else f'{first} +{len(labels)-1}')
            tip += '\n'+' · '.join(labels)
        else:
            self.setText(self.translate('筛选标签…'))
        self.setToolTip(tip)
        self.setAccessibleDescription(tip)
        self.clear_action.setEnabled(bool(labels))


class MeterSourceFilter(QWidget):
    changed = Signal()

    def __init__(self, parent=None, *, translate=tr):
        super().__init__(parent)
        self.translate = translate
        self.meter = QComboBox()
        self.source = QComboBox()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        for selector, label in ((self.meter,'拍号'), (self.source,'预设来源')):
            selector.setAccessibleName(translate(label))
            layout.addWidget(selector)
            selector.currentIndexChanged.connect(self.changed)

    def set_options(self, meters, sources):
        for selector, title, values in (
            (self.meter,'全部拍号',[(f'{n}/{d}', f'{n}/{d}') for n,d in sorted(set(meters),key=lambda m:(m[1],m[0]))]),
            (self.source,'全部来源',[(self.translate(s), s) for s in sorted(set(sources))]),
        ):
            previous = selector.currentData()
            with QSignalBlocker(selector):
                selector.clear()
                selector.addItem(self.translate(title),None)
                for label, value in values:selector.addItem(label,value)
                selector.setCurrentIndex(max(0,selector.findData(previous)))

    def matches(self, meters, source):
        meter = self.meter.currentData()
        return (self.source.currentData() in (None,source)
                and (not meter or not meters or meter in meters))

    def clear_selection(self):
        self.meter.setCurrentIndex(0)
        self.source.setCurrentIndex(0)


def reference_links(title, links, translate=tr):
    text=' · '.join(f'<a href="{url}">{name}</a>' for name,url in links)
    label=QLabel(translate(title)+'　'+text)
    label.setOpenExternalLinks(True)
    label.setWordWrap(True)
    return label


class CatalogIndex(QWidget):
    selected = Signal(object)

    def __init__(self, parent=None, *, translate=tr, meter_source=False):
        super().__init__(parent)
        self.translate=translate
        self.list=QListWidget()
        self.rows=[]
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        self.filters=MeterSourceFilter(translate=translate) if meter_source else None
        if self.filters:
            layout.addWidget(self.filters)
            self.filters.changed.connect(self._filter)
        else:
            self.search=QLineEdit()
            self.search.setPlaceholderText(translate('搜索名称或标签'))
            self.search.setClearButtonEnabled(True)
            self.tags=TagFilter(translate=translate)
            layout.addWidget(self.search)
            layout.addWidget(self.tags)
            self.search.textChanged.connect(self._filter)
            self.tags.changed.connect(self._filter)
        layout.addWidget(self.list)
        self.list.currentRowChanged.connect(lambda _:self.selected.emit(self.current_id()))

    def current_id(self):
        item=self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def set_patterns(self, rows, selected_id=None):
        previous=self.current_id()
        self.filters.set_options((m for _,_,meters,_ in rows for m in meters),
                                 {src for _,_,_,src in rows} | {'用户自定义'})
        self.rows=[(key,name,tuple(f'{n}/{d}' for n,d in meters),source)
                   for key,name,meters,source in rows]
        if any(row[0]==selected_id and not self._matches(row) for row in self.rows):
            with QSignalBlocker(self.filters):self.filters.clear_selection()
        self._populate(selected_id if selected_id is not None else previous)

    def set_entries(self, rows, selected_id=None, *, tag_groups=None):
        previous=self.current_id()
        self.rows=[]
        for key,name,tags,*extra in rows:
            aliases=() if not extra else extra[0]
            if isinstance(aliases,str):aliases=(aliases,)
            self.rows.append((key,name,tuple(tags),' '.join((name,*tags,*aliases)).casefold()))
        self.tags.set_available((t for _,_,labels,_ in self.rows for t in labels),groups=tag_groups)
        if selected_id is not None and any(r[0]==selected_id and not self._matches(r) for r in self.rows):
            with QSignalBlocker(self.tags),QSignalBlocker(self.search):
                self.tags.clear_selection()
                self.search.clear()
        self._populate(selected_id if selected_id is not None else previous)

    def _matches(self,row):
        if self.filters:return self.filters.matches(row[2],row[3])
        return self.tags.matches(row[2]) and all(w in row[3] for w in self.search.text().casefold().split())

    def _filter(self,*args):
        self._populate(self.current_id())

    def _populate(self,preferred):
        index=0
        with QSignalBlocker(self.list):
            self.list.clear()
            for row in self.rows:
                if not self._matches(row):continue
                key,name,tags,_=row
                if key==preferred:index=self.list.count()
                item=QListWidgetItem(name)
                item.setData(Qt.ItemDataRole.UserRole,key)
                item.setToolTip(' · '.join(tags))
                self.list.addItem(item)
            self.list.setCurrentRow(index if self.list.count() else -1)
        self.selected.emit(self.current_id())
