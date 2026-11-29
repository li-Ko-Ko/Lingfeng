"""Display a rhythm preset picker as a menu of style families."""
from PySide6.QtCore import QAbstractListModel, QModelIndex, QPoint, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QComboBox, QMenu


class PatternList(QAbstractListModel):
    """Selectable patterns and nonselectable family headers for the block editor."""
    def __init__(self,parent):
        super().__init__(parent)
        self.rows=[]

    def set_rows(self,rows):
        if rows==self.rows:return
        self.beginResetModel()
        self.rows=rows
        self.endResetModel()

    def rowCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self,index,role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():return None
        label,key,heading=self.rows[index.row()]
        if role==Qt.ItemDataRole.DisplayRole:return label
        if role==Qt.ItemDataRole.UserRole:return key
        if heading and role==Qt.ItemDataRole.FontRole:
            font=QFont(self.parent().font());font.setBold(True)
            return font
        return None

    def flags(self,index):
        if not index.isValid() or self.rows[index.row()][2]:return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsSelectable


class GroupedPatternCombo(QComboBox):
    def menu_rows(self):
        return enumerate(self.model().rows)

    def showPopup(self):
        menu = QMenu(self)
        self.pattern_menu = menu
        parent = menu
        for index,(label,key,heading) in self.menu_rows():
            if heading:
                parent = menu.addMenu(label)
            else:
                action = parent.addAction(label,lambda checked=False,k=key:self.pick(k))
                action.setData(key)
                action.setCheckable(True)
                action.setChecked(index==self.currentIndex())
        menu.groups = menu.findChildren(QMenu)
        for group in [menu,*menu.groups]:group.action_refs=group.actions()
        menu.aboutToHide.connect(self.hidePopup)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.mapToGlobal(QPoint(0,self.height())))

    def pick(self,key):
        for index,(_,current,heading) in self.menu_rows():
            if not heading and current==key:
                self.setCurrentIndex(index)
                self.activated.emit(index)
                return


class GroupedKitCombo(GroupedPatternCombo):
    """Keep MIDI items in their existing order for shortcuts, group the popup by kit family."""
    def __init__(self, translate, pitch_for_key=int):
        super().__init__()
        self.translate = translate
        self.pitch_for_key = pitch_for_key

    def menu_rows(self):
        groups = {
            '大鼓、小鼓与拍手': range(35, 41),
            '嗵鼓': (41, 43, 45, 47, 48, 50),
            '踩镲与吊镲': (42, 44, 46, 49, 51, 52, 53, 55, 57, 59),
            '手鼓与天巴鼓': range(60, 67),
            '铃与辅助打击乐': (54, 56, 58, *range(67, 82)),
        }
        for label, pitches in groups.items():
            indices = [i for i in range(self.count()) if self.itemData(i) is not None
                       and self.pitch_for_key(self.itemData(i)) in pitches]
            if indices:
                yield -1, (self.translate(label), None, True)
            for i in indices:
                yield i, (self.itemText(i), self.itemData(i), False)
