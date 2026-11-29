"""The editable rhythm row in a melody or harmony piano roll."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter

from lingfeng.platform.i18n import tr
from lingfeng.ui.drum_lane import DrumLane
from lingfeng.ui.piano_roll import KEY_W
from lingfeng.ui.theme import color


class RollDrumLane(DrumLane):
    def __init__(self,roll,owner):
        super().__init__(roll.lane,owner,history_source=roll)
        self.roll=roll
        self.setParent(roll.viewport() if roll.role=='harmony' else roll)

    def mousePressEvent(self,event):
        if event.button() in (Qt.MouseButton.LeftButton,Qt.MouseButton.RightButton):
            self.roll.activate_track('drums')
            self.roll.edit_target='drums'
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self,event):
        self.roll.activate_track('drums')
        self.roll.edit_target='drums'
        super().mouseDoubleClickEvent(event)

    def paintEvent(self,event):
        super().paintEvent(event)
        painter=QPainter(self)
        painter.fillRect(0,0,KEY_W,self.height(),color('#EDF2F7'))
        painter.setPen(color('#405268'))
        painter.drawText(0,0,KEY_W,self.height(),Qt.AlignmentFlag.AlignCenter,tr('节奏轨'))
