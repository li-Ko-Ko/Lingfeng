"""Velocity editing for all repetitions of a drum pattern on the shared time axis."""
from dataclasses import replace

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QFont, QPainter, QPen
from PySide6.QtWidgets import QInputDialog, QWidget

from lingfeng.platform.i18n import tr, tr_en
from lingfeng.ui.theme import color


class DrumVelocityLane(QWidget):
    def __init__(self,roll):
        super().__init__(roll)
        self.roll=roll
        self.grid=roll.grid
        self.drag_keys=set();self.preview_value=None
        self.setFixedHeight(66)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip(tr_en('拖动力度柱调整 1–127；同一时刻多个音符时，先在网格选中要修改的音符。'))
        self.grid.viewChanged.connect(self.update)
        self.grid.selectionChanged.connect(self.update)

    def stems(self):
        for key,hit in self.grid.visible_hits():
            x=self.grid.project_x(hit.start)+4
            if self.grid.gutter_width<=x<self.grid.viewport().width():yield x,key,hit

    def velocity_y(self,value):
        return self.height()-4-value/127*(self.height()-10)

    def paintEvent(self,event):
        p=QPainter(self);p.fillRect(self.rect(),color('#F9FBFD'));p.setFont(QFont('Segoe UI',8))
        p.setPen(color('#8191A4'));p.drawText(8,18,tr_en('力度'));p.drawText(8,36,'1–127')
        p.setClipRect(self.grid.gutter_width,0,self.grid.viewport().width()-self.grid.gutter_width,self.height())
        # A selected kick stays visible even underneath a snare on the same tick.
        for x,key,hit in sorted(self.stems(),key=lambda stem:(stem[1] in self.grid.selected,-stem[2].velocity)):
            selected=key in self.grid.selected
            value=self.preview_value if key in self.drag_keys and self.preview_value is not None else hit.velocity
            p.setPen(QPen(color('#247D6E' if selected else '#9AB4CB'),5 if selected else 3))
            p.drawLine(QPointF(x,self.height()-4),QPointF(x,self.velocity_y(value)))
        self.roll.paint_playhead(p,self)
        p.end()

    def choose(self,pos):
        if pos.x()<self.grid.gutter_width:return set()
        near=[(abs(x-pos.x()),key,hit) for x,key,hit in self.stems() if abs(x-pos.x())<10]
        if not near:return set()
        _,key,_=min(near,key=lambda item:(item[0],item[1] not in self.grid.selected,
                        item[1]!=self.roll.selection,abs(self.velocity_y(item[2].velocity)-pos.y())))
        if key not in self.grid.selected:self.grid.selected={key}
        self.roll.select_cell(key);self.grid.update_selection()
        return set(self.grid.selected)

    def mousePressEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton:return
        self.setFocus()
        self.drag_keys=self.choose(event.position())
        self.mouseMoveEvent(event)

    def mouseMoveEvent(self,event):
        if not self.drag_keys:return
        self.preview_value=max(1,min(127,round((self.height()-4-event.position().y())/(self.height()-10)*127)))
        self.update();self.grid.viewport().update()

    def mouseReleaseEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton or not self.drag_keys:return
        self.mouseMoveEvent(event)
        keys,value=self.drag_keys,self.preview_value
        self.cancel()
        self.apply(keys,value)

    def apply(self,keys,value):
        edits=[replace(self.grid.hits[key],velocity=value) for key in sorted(keys) if key in self.grid.hits]
        self.roll.change_hits(set(),edits)

    def contextMenuEvent(self,event):
        keys=self.choose(event.pos())
        if not keys:return
        value,ok=QInputDialog.getInt(self,tr('修改力度'),tr('MIDI 力度（1–127）'),
                                     self.roll.velocity.value(),1,127)
        if ok:self.apply(keys,value)

    def cancel(self):
        self.drag_keys=set();self.preview_value=None
        self.update();self.grid.viewport().update()

    def hideEvent(self,event):
        self.cancel()
        super().hideEvent(event)

    def keyPressEvent(self,event):
        if event.key()==Qt.Key.Key_Escape:self.cancel()
        elif event.key() in (Qt.Key.Key_Left,Qt.Key.Key_Right,Qt.Key.Key_Up,Qt.Key.Key_Down):
            self.grid.keyPressEvent(event)
        else:super().keyPressEvent(event)

    def wheelEvent(self,event):
        self.grid.wheelEvent(event)
