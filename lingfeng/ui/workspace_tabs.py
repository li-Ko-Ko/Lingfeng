"""Shared tab outline for the composition and score editors."""
from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import QTabBar, QTabWidget

from lingfeng.ui.theme import (
    PANEL_BORDERS, PANEL_HOVER, PANEL_MUTED, PANEL_RAISED, PANEL_SURFACES, PANEL_TEXT, is_dark,
)


class WorkspaceTabBar(QTabBar):
    shoulder=10

    def __init__(self,parent=None,*,stacked=False):
        super().__init__(parent)
        self.stacked=stacked
        if stacked:
            self.setShape(QTabBar.Shape.RoundedWest)
            self.setUsesScrollButtons(False)
        self.setExpanding(stacked)
        self.setDrawBase(False)
        self.setElideMode(Qt.TextElideMode.ElideRight)
        self.setMouseTracking(True)

    def tabSizeHint(self,index):
        trailing=self.shoulder if index==self.count()-1 else 0
        if self.stacked:
            width=self.fontMetrics().horizontalAdvance(self.tabText(index))+12
            if self.minimumWidth()==self.maximumWidth():width=self.minimumWidth()
            return QSize(width,self.fontMetrics().height()+7)
        return QSize(self.fontMetrics().horizontalAdvance(self.tabText(index))+28+trailing,34)

    def minimumTabSizeHint(self,index):
        if self.stacked:return self.tabSizeHint(index)
        return super().minimumTabSizeHint(index)

    def paint_rail_outside(self,painter,width):
        """Continue the rail beyond the tab bar in its parent widget."""
        rect=self.geometry()
        ink=QColor(PANEL_BORDERS[is_dark()])
        painter.fillRect(0,rect.bottom(),rect.left(),1,ink)
        painter.fillRect(rect.right()+1,rect.bottom(),max(0,width-rect.right()-1),1,ink)

    def paintEvent(self,event):
        dark=is_dark()
        painter=QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.stacked:painter.fillRect(self.rect(),QColor(PANEL_SURFACES[dark]))
        outline=QPen(QColor(PANEL_BORDERS[dark]))
        active=self.currentIndex()
        hovered=self.tabAt(self.mapFromGlobal(QCursor.pos())) if self.underMouse() else -1
        visible=[index for index in range(self.count()) if self.isTabVisible(index)]
        for index in visible:
            if index!=active:
                fill=PANEL_HOVER[dark] if index==hovered else PANEL_SURFACES[dark]
                self.draw_tab(painter,index,fill,PANEL_MUTED[dark],outline,False)

        # The selected tab's open bottom and shoulders cover the rail and its neighbors.
        painter.setPen(outline)
        if self.stacked:
            painter.drawLine(QPointF(self.width()-.5,0),QPointF(self.width()-.5,self.height()))
        else:
            painter.drawLine(QPointF(0,self.height()-.5),QPointF(self.width(),self.height()-.5))
        if active in visible:
            self.draw_tab(painter,active,PANEL_RAISED[dark],PANEL_TEXT[dark],outline,True)

    def draw_tab(self,painter,index,fill,text,outline,selected):
        rect=self.tabRect(index)
        if self.stacked:rect=rect.intersected(self.rect())
        length,depth=(self.height(),self.width()) if self.stacked else (self.width(),self.height())
        shoulder=self.shoulder
        if not self.stacked and index==self.count()-1:
            rect.adjust(0,0,-shoulder,0)
        start,stop=(rect.top(),rect.bottom()) if self.stacked else (rect.left(),rect.right())
        left=max(.5,start+.5-(2 if selected else 0))
        right=min(length-.5,stop+.5+(2 if selected else 0))
        if right<=left:return
        top=(rect.left() if self.stacked else rect.top())+.5
        bottom=depth-.5
        radius=min(8 if self.stacked else 5,(right-left)/2)
        left_flare=min(shoulder,left-.5) if selected else 0
        right_flare=min(shoulder,length-.5-right) if selected else 0
        path=QPainterPath(QPointF(left-left_flare,bottom))
        path.quadTo(left,bottom,left,bottom-left_flare)
        path.lineTo(left,top+radius)
        path.quadTo(left,top,left+radius,top)
        path.lineTo(right-radius,top)
        path.quadTo(right,top,right,top+radius)
        path.lineTo(right,bottom-right_flare)
        path.quadTo(right,bottom,right+right_flare,bottom)
        face=QPainterPath(path)
        face.lineTo(right+right_flare,depth+1)
        face.lineTo(left-left_flare,depth+1)
        face.closeSubpath()
        if self.stacked:
            transpose=QTransform(0,1,1,0,0,0)
            path=transpose.map(path);face=transpose.map(face)
        painter.fillPath(face,QColor(fill))
        painter.setPen(outline)
        painter.drawPath(path)
        painter.setPen(QColor(text))
        inset=3 if self.stacked else 12
        label=rect.adjusted(inset,0,-inset,0)
        caption=painter.fontMetrics().elidedText(self.tabText(index),self.elideMode(),label.width())
        painter.drawText(label,Qt.AlignmentFlag.AlignCenter,caption)

    def mouseMoveEvent(self,event):
        super().mouseMoveEvent(event)
        self.update()

    def leaveEvent(self,event):
        super().leaveEvent(event)
        self.update()


class WorkspaceTabs(QTabWidget):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setProperty('joinedTabs',True)
        self.setTabBar(WorkspaceTabBar(self))
        self.currentChanged.connect(lambda _:self.update())

    def paintEvent(self,event):
        super().paintEvent(event)
        if self.count():
            painter=QPainter(self)
            self.tabBar().paint_rail_outside(painter,self.width())
