"""Arrangement and project ruler above the rhythm editor's note grid."""
from time import monotonic
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import QVBoxLayout, QWidget

from lingfeng.platform.i18n import tr
from lingfeng.ui.drum_lane import DrumLane
from lingfeng.ui.piano_roll import KEY_W
from lingfeng.ui.theme import color
from lingfeng.ui.timeline import RULER_TIME_H
from lingfeng.ui.workspace import Timeline


class DrumProjectRuler(Timeline):
    def __init__(self, arrangement):
        super().__init__(arrangement.editor,arrangement.roll.owner,history_source='drum_roll')
        self.arrangement = arrangement
        self.gesture.navigation_view = arrangement.grid
        self.pan = None

    def paint_playhead(self,painter):
        self.arrangement.roll.paint_playhead(painter,self)

    def offset(self):
        # Long source cycles can scroll past the end of the project.
        return round(self.arrangement.x_at(0) - self.roll.x_at(0))

    def inside_project(self, x):
        return x >= KEY_W and self.x_at(0) <= x < self.x_at(self.roll.project.end)

    def mousePressEvent(self, event):
        if event.button()==Qt.MouseButton.MiddleButton:
            self.pan=event.position().x(),self.arrangement.grid.horizontalScrollBar().value()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if self.inside_project(event.position().x()):
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.pan is not None:
            x,scroll=self.pan
            self.arrangement.grid.pan_to(round(scroll+x-event.position().x()))
            return
        if self.gesture.state or self.inside_project(event.position().x()):
            super().mouseMoveEvent(event)
        else:
            self.unsetCursor()
            self.setToolTip('')

    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MouseButton.MiddleButton and self.pan is not None:
            self.mouseMoveEvent(event)
            self.pan=None
            self.unsetCursor()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self,event):
        self.arrangement.wheelEvent(event)

    def hideEvent(self,event):
        self.pan=None
        super().hideEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self.inside_project(event.position().x()):
            super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        if (self.inside_project(event.pos().x()) and event.pos().y() < self.roll.bar_ruler_height
                and not self.gesture.state and monotonic()-self.context_handled>=.5):
            self.gesture.menu = self.measure_menu(event.pos()-QPoint(self.offset(),0))
            self.gesture.menu.popup(event.globalPos())


class DrumTimelineLabels(QWidget):
    def __init__(self, arrangement):
        super().__init__(arrangement)
        self.arrangement = arrangement
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        lane_height = self.arrangement.lane.height()
        bar_height = self.arrangement.editor.bar_ruler_height
        ruler_height = self.arrangement.ruler.height()
        painter = QPainter(self)
        painter.fillRect(0, 0, self.width(), bar_height, color('#F8FAFC'))
        painter.fillRect(0, bar_height, self.width(), ruler_height-bar_height, color('#EDF2F7'))
        painter.fillRect(0, ruler_height, self.width(), lane_height, color('#FAFBFD'))
        painter.setPen(color('#34465E'))
        painter.drawText(QRect(8, ruler_height, self.width()-10, lane_height),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, tr('节奏'))
        painter.setFont(QFont('Microsoft YaHei', 8))
        painter.setPen(color('#78879B'))
        painter.drawText(8, 17, tr('小节'))
        painter.drawText(8, bar_height + 19, tr('时间尺'))
        painter.setPen(color('#9BACBF'))
        painter.drawLine(0, bar_height, self.width(), bar_height)


class DrumEditorLane(DrumLane):
    def paint_playhead(self,painter):
        self.lane.roll.paint_playhead(painter,self)


class DrumEditorTimeline(QWidget):
    def __init__(self, roll):
        super().__init__(roll)
        self.roll = roll
        self.grid = roll.grid
        self.editor = roll.owner.main_roll
        self.layout_rows = QVBoxLayout(self)
        self.layout_rows.setContentsMargins(self.gutter_offset, 0, 0, 0)
        self.layout_rows.setSpacing(0)
        self.lane = DrumEditorLane(self, roll.owner, history_source='drum_roll', preview_transport=roll.transport, grid_control=roll.step)
        self.lane.navigation_view = self.grid
        self.lane.setFixedHeight(43)
        self.ruler = DrumProjectRuler(self)
        self.layout_rows.addWidget(self.ruler)
        self.layout_rows.addWidget(self.lane)
        self.labels = DrumTimelineLabels(self)
        self.lane.blockActivated.connect(roll.load_block)
        self.grid.viewChanged.connect(self.update_playhead)
        self.shown_block = None

    @property
    def gutter_offset(self):
        return max(0, self.grid.gutter_width - KEY_W)

    def x_at(self, tick):
        return self.grid.project_x(tick) - self.gutter_offset

    def tick_at(self, x):
        tick = self.grid.project_tick(x + self.gutter_offset)
        return max(0, min(self.editor.project.end - 1, tick))

    def wheelEvent(self, event):
        self.grid.time_wheel(event, self.grid.mapFromGlobal(event.globalPosition()).x())

    def sync_camera(self):
        self.grid.sync_camera()

    def set_lane_visible(self,visible):
        self.lane.setVisible(visible)
        self.update_playhead()

    def update_playhead(self):
        if self.layout_rows.contentsMargins().left() != self.gutter_offset:
            self.layout_rows.setContentsMargins(self.gutter_offset, 0, 0, 0)
        ruler_height = self.editor.bar_ruler_height + RULER_TIME_H
        if self.ruler.height() != ruler_height:
            self.ruler.setFixedHeight(ruler_height)
            self.labels.update()
        height=self.ruler.height()+(0 if self.lane.isHidden() else self.lane.height())
        self.labels.setGeometry(0, 0, self.gutter_offset + KEY_W, height)
        self.setFixedHeight(height)
        self.redraw_cursor()

    def redraw_cursor(self):
        self.ruler.update()
        self.lane.update()
        self.grid.viewport().update()
        velocity=self.roll.velocity_lane
        if velocity.isVisible():velocity.update()

    def refresh(self):
        if self.roll.block_id != self.shown_block:
            self.shown_block = self.roll.block_id
            if self.shown_block is not None:
                self.lane.selected = {self.shown_block}
                self.lane.anchor = self.shown_block
                self.roll.owner.drum_lane.update()
        self.update_playhead()
