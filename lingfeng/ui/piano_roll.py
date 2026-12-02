from __future__ import annotations
from lingfeng.platform.i18n import tr
import copy
import math
import time
from lingfeng.music.beat_groups import beat_label, beat_line_ticks, meter_label, ruler_spans
from bisect import bisect_left, bisect_right
from PySide6.QtCore import Qt, QRectF, QPointF, QPoint, QLineF, Signal, QTimer, QEvent
from PySide6.QtGui import QPainter, QPen, QColor, QFont, QFontMetrics, QKeySequence,QPainterPath,QAction,QActionGroup,QWheelEvent,QPixmap
from PySide6.QtWidgets import QAbstractScrollArea, QWidget, QMenu, QApplication,QFrame,QInputDialog,QSplitter,QScrollBar
from lingfeng.ui.theme import color as paint_color, roll_color, label_color, colored_category
from lingfeng.platform.chord_preferences import display_context
import lingfeng.ui.theme as theme
from lingfeng.ui.painting import cached_layer, roll_view_key, time_view_key
from lingfeng.music.model import PPQ, MODES, COLORS, BACKGROUND_COLORS, NOTE_COLORS, Note, PATTERNS, degree_text, spelling, pitch_name, merge_ranges
from lingfeng.music.note_operations import can_join, can_split, resize_chord
from lingfeng.music.chord_operations import roman_label, chord_details, contextual_chord_name
from lingfeng.ui.timeline import TimelineGesture, RULER_TIME_H
from lingfeng.ui.block_click import BlockClickAudition
from lingfeng.ui.rhythm_guides import paint_rhythm_guides
from lingfeng.ui.keybindings import menu_shortcut
from lingfeng.ui.navigation import watch_scrollbar

KEY_W, RULER_H = 66, 72
CHORD_LANE_DEFAULT_HEIGHT = 62
CHORD_LANE_MAX_HEIGHT = 160
CHORD_CARD_MARGIN = 5
CHORD_CARD_PADDING = 3
CHORD_VELOCITY_HEIGHT = 58
CHORD_TITLE_HEIGHT = 23
CHORD_SUBTITLE_HEIGHT = 18
NAVIGATOR_MIN_HEIGHT = 28
NAVIGATOR_MAX_HEIGHT = 180
NAVIGATOR_DEFAULT_COLORS = {'vocal':'#438F7E', 'instrument':'#8565A9', 'chords':'#426BAA'}
WHEEL_SCROLL_DEFAULT = 2.0
WHEEL_SCROLL_MIN = 0.5
WHEEL_SCROLL_MAX = 8.0


def chord_title_font():
    return QFont('Segoe UI',12,QFont.Weight.DemiBold)


def minimum_chord_lane_height():
    return QFontMetrics(chord_title_font()).height()+2*(CHORD_CARD_MARGIN+CHORD_CARD_PADDING)


class RollNoteIndex:
    """Search one pitch row at a time without copying the underlying notes."""
    def __init__(self,notes):
        self.notes=notes
        self.count=len(notes)
        self.by_id={}
        self.rows={}
        for note in notes:
            self.by_id[note.id]=note
            self.rows.setdefault(note.pitch,[]).append(note)
        for row in self.rows.values():row.sort(key=lambda note:note.start)

    def between(self,left,right,pitches):
        for pitch in pitches:
            row=self.rows.get(pitch,())
            a=bisect_left(row,left,key=lambda note:note.end)
            b=bisect_right(row,right,lo=a,key=lambda note:note.start)
            yield from row[a:b]


def paint_drag_ghost(painter,rect):
    """Original geometry remains a quiet reference while the target is previewed."""
    painter.save();ink=paint_color('#247D6E');fill=QColor(ink);fill.setAlpha(35)
    painter.setPen(QPen(ink,1.2,Qt.PenStyle.DashLine));painter.setBrush(fill)
    painter.drawRoundedRect(rect,3,3);painter.restore()


class ChordLaneHeightGrip(QWidget):
    def __init__(self, lane):
        super().__init__(lane)
        self.lane=lane
        self.drag=None
        self.setObjectName('chordLaneHeightGrip')
        self.setFixedSize(KEY_W,10)
        self.setCursor(Qt.CursorShape.SizeVerCursor)
        self.setAccessibleName(tr('上下拖动调整和弦轨高度'))

    def mousePressEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton:return super().mousePressEvent(event)
        self.drag=(event.globalPosition().y(),self.lane.chord_height,self.lane.height_drag_direction())
        event.accept()

    def mouseMoveEvent(self,event):
        if self.drag is None:return super().mouseMoveEvent(event)
        origin,height,direction=self.drag
        self.lane.set_chord_height(height+round((event.globalPosition().y()-origin)*direction))
        event.accept()

    def mouseReleaseEvent(self,event):
        if self.drag is None or event.button()!=Qt.MouseButton.LeftButton:return super().mouseReleaseEvent(event)
        _,original,_=self.drag
        self.mouseMoveEvent(event)
        self.drag=None
        if self.lane.chord_height!=original:
            self.lane.chordHeightChanged.emit(self.lane.chord_height)
        event.accept()

    def hideEvent(self,event):
        self.drag=None
        super().hideEvent(event)


class ChordLane(QWidget):
    velocityVisibilityChanged=Signal(bool)
    chordHeightChanged=Signal(int)
    def selection_event(self,ids):
        self.highlight_ids=set(ids);self.editor.chord_event_lane=self
        try:self.editor.chordSelection.emit(set(ids))
        finally:self.editor.chord_event_lane=None

    def hover_event(self,cid):
        if self.highlight_hover==cid:return
        self.highlight_hover=cid;self.editor.chord_event_lane=self
        try:self.editor.chordHover.emit(cid)
        finally:self.editor.chord_event_lane=None

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.structure=editor.role=='harmony'
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.drag=None;self.preview=None;self.previews={};self.drag_originals=[];self.collapse_click=None;self.gesture_moved=False
        self.drag_ids=set();self.drop_tick=None;self.preview_delta=0;self.marquee_anchor=None
        self.edge_timer=QTimer(self);self.edge_timer.setInterval(30);self.edge_timer.timeout.connect(self.scroll_drag_edge)
        self.hold_timer=QTimer(self);self.hold_timer.setSingleShot(True);self.hold_timer.setInterval(280);self.hold_timer.timeout.connect(self.begin_resize)
        self.click_audition=BlockClickAudition(self,self.audition_click)
        self.last_pos=None;self.press_time=0;self.marquee=None;self.press_pos=None;self.selection_before=set();self.toggle_off=False
        self.highlight_ids=set();self.highlight_hover=''
        self.pan_state=None;self.right_press=False;self.context_handled=0
        self.aux_ruler_scale=1;self.paint_offset=None
        self.chord_height=CHORD_LANE_DEFAULT_HEIGHT
        self.height_splitter=None
        self.height_handles=[]
        self.height_handle_cursors={}
        self.height_drag_neighbor=None
        self.velocity_visible=False;self.velocity_lane=ChordVelocityLane(self);self.velocity_lane.hide()
        self.height_grip=ChordLaneHeightGrip(self)
        self.velocity_action=QAction(tr('和弦轨力度窗格'),self);self.velocity_action.setCheckable(True)
        self.velocity_action.toggled.connect(self.set_velocity_visible)

    def total_height(self):return self.chord_height+(CHORD_VELOCITY_HEIGHT if self.velocity_visible else 0)

    def card_height(self):return self.height()-(CHORD_VELOCITY_HEIGHT if self.velocity_visible else 0)

    def show_card_details(self):
        title=max(CHORD_TITLE_HEIGHT,QFontMetrics(chord_title_font()).height())
        return self.card_height()>=2*(CHORD_CARD_MARGIN+CHORD_CARD_PADDING)+title+1+CHORD_SUBTITLE_HEIGHT

    def splitter_neighbor(self):
        if self.height_drag_neighbor is not None:return self.height_drag_neighbor
        splitter=self.parentWidget()
        if not isinstance(splitter,QSplitter) or not self.isVisible():return None
        index=splitter.indexOf(self)
        for i in (*range(index-1,-1,-1),*range(index+1,splitter.count())):
            peer=splitter.widget(i)
            if peer.isVisible():return splitter,index,i
        return None

    def height_drag_direction(self):
        neighbor=self.splitter_neighbor()
        if neighbor:return 1 if neighbor[2]>neighbor[1] else -1
        return 1 if self is self.editor.lane and self.editor.role=='harmony' else -1

    def set_chord_height(self,height):
        minimum=minimum_chord_lane_height()
        limit=CHORD_LANE_MAX_HEIGHT
        neighbor=self.splitter_neighbor()
        if neighbor:
            splitter,index,adjacent=neighbor
            sizes=splitter.sizes();peer=splitter.widget(adjacent)
            spare=max(0,sizes[adjacent]-max(peer.minimumHeight(),peer.minimumSizeHint().height()))
            limit=min(limit,self.chord_height+spare)
        elif self.isVisible() and self is self.editor.lane:
            limit=min(limit,self.chord_height+max(0,self.editor.height()-self.editor.minimumHeight()))
        height=max(minimum,min(limit,int(height)))
        if height==self.chord_height:return
        change=height-self.chord_height
        self.chord_height=height
        self.update_height()
        if neighbor:
            sizes[index]+=change;sizes[adjacent]-=change
            splitter.setSizes(sizes)

    def update_height(self):
        if self is self.editor.lane:
            anchor=self.editor.vertical_anchor()
            self.editor.update_panel_layout()
            self.editor.set_vertical_anchor(anchor)
            self.editor.repaint_view()
        else:self.setFixedHeight(self.total_height())
        self.layout_velocity();self.update()

    def set_velocity_visible(self,visible):
        self.velocity_visible=bool(visible);self.velocity_lane.setVisible(self.velocity_visible)
        blocked=self.velocity_action.blockSignals(True);self.velocity_action.setChecked(bool(visible));self.velocity_action.blockSignals(blocked)
        self.update_height();self.velocityVisibilityChanged.emit(bool(visible))

    def layout_velocity(self):
        self.velocity_lane.setGeometry(0,self.card_height(),self.width(),CHORD_VELOCITY_HEIGHT)

    def layout_height_grip(self):
        bottom=self.height_drag_direction()>0
        self.height_grip.move(0,max(0,self.height()-self.height_grip.height()) if bottom else 0)

    def resizeEvent(self,event):
        super().resizeEvent(event);self.layout_velocity();self.watch_height_handles()

    def showEvent(self,event):
        super().showEvent(event);self.watch_height_handles()
        QTimer.singleShot(0,self,self.watch_height_handles)

    def watch_height_handles(self):
        """Only the left end of a chord divider is a height adjustment area."""
        splitter=self.parentWidget()
        if not (isinstance(splitter,QSplitter) and splitter.orientation()==Qt.Orientation.Vertical and self.isVisible()):splitter=None
        if splitter is not self.height_splitter:
            if self.height_splitter is not None:self.height_splitter.removeEventFilter(self)
            if splitter is not None:splitter.installEventFilter(self)
            self.height_splitter=splitter
        self.layout_height_grip()
        handles=[]
        if splitter is not None:
            # Hidden siblings may be revealed without resizing this fixed-height
            # lane. Watch potential dividers and resolve visible adjacency live.
            handles=[splitter.handle(i) for i in range(1,splitter.count())]
        for handle in self.height_handles:
            if handle not in handles:
                handle.removeEventFilter(self);handle.setCursor(self.height_handle_cursors.pop(handle))
        for handle in handles:
            if handle not in self.height_handles:
                self.height_handle_cursors[handle]=handle.cursor()
                handle.setMouseTracking(True);handle.installEventFilter(self)
            if self.splitter_handle_neighbor(handle):handle.setCursor(Qt.CursorShape.ArrowCursor)
        self.height_handles=handles

    def splitter_handle_neighbor(self,handle):
        splitter=self.parentWidget()
        if not isinstance(splitter,QSplitter) or not self.isVisible():return None
        index=splitter.indexOf(self)
        handle_index=next((i for i in range(1,splitter.count()) if splitter.handle(i) is handle),None)
        if handle_index==index:
            adjacent=next((i for i in range(index-1,-1,-1) if splitter.widget(i).isVisible()),None)
        elif handle_index is not None and handle_index>index and not any(splitter.widget(i).isVisible() for i in range(index+1,handle_index)):
            adjacent=handle_index
        else:return None
        return (splitter,index,adjacent) if adjacent is not None else None

    def eventFilter(self,watched,event):
        if watched is self.height_splitter and event.type()==QEvent.Type.LayoutRequest:
            self.layout_height_grip()
        if watched in self.height_handles:
            kind=event.type()
            if kind not in (QEvent.Type.Enter,QEvent.Type.MouseMove,QEvent.Type.MouseButtonPress,
                            QEvent.Type.MouseButtonRelease,QEvent.Type.MouseButtonDblClick):
                return super().eventFilter(watched,event)
            neighbor=self.splitter_handle_neighbor(watched)
            if neighbor is None:
                watched.setCursor(self.height_handle_cursors[watched])
                return super().eventFilter(watched,event)
            grip=self.height_grip
            if kind in (QEvent.Type.Enter,QEvent.Type.MouseMove):
                watched.setCursor(Qt.CursorShape.SizeVerCursor if grip.drag is not None or event.position().x()<KEY_W else Qt.CursorShape.ArrowCursor)
            if kind==QEvent.Type.MouseButtonPress and event.button()==Qt.MouseButton.LeftButton:
                if event.position().x()<KEY_W:
                    self.height_drag_neighbor=neighbor
                    grip.mousePressEvent(event)
                event.accept();return True
            if kind==QEvent.Type.MouseMove:
                if grip.drag is not None:grip.mouseMoveEvent(event)
                event.accept();return True
            if kind==QEvent.Type.MouseButtonRelease and event.button()==Qt.MouseButton.LeftButton:
                if grip.drag is not None:grip.mouseReleaseEvent(event)
                self.height_drag_neighbor=None
                event.accept();return True
            if kind==QEvent.Type.MouseButtonDblClick and event.button()==Qt.MouseButton.LeftButton:
                event.accept();return True
        return super().eventFilter(watched,event)

    def offset(self):
        if self.paint_offset is not None:return self.paint_offset
        if getattr(self.editor,'main_timeline_state',False) or self.window()!=self.editor.window():return 0
        return self.editor.viewport().mapToGlobal(QPoint(0,0)).x()-self.mapToGlobal(QPoint(0,0)).x()

    def x_at(self,tick):return self.editor.x_at(tick)+self.offset()
    def tick_at(self,x):return self.editor.tick_at(x-self.offset())

    def preview_chord(self,chord):
        return self.previews.get(chord.id,self.preview if self.preview and self.preview.id==chord.id else chord)

    def card_rect(self,chord):
        width=chord.duration/PPQ*self.editor.zoom
        inset=min(2,width/4)
        return QRectF(self.x_at(chord.start)+inset,CHORD_CARD_MARGIN,width-2*inset,
                      max(1,self.card_height()-2*CHORD_CARD_MARGIN))

    def chord_hit(self,pos):
        # Hit-test the visible top card, following the reverse paint order.
        if pos.x()<KEY_W:return None
        return next(((r,c) for r,c in reversed(getattr(self,'boxes',[])) if r.contains(pos)),None)

    def paintEvent(self,event):
        p=QPainter(self);e=self.editor
        self.paint_offset=self.offset()
        try:
            preview=(self.preview.id,self.preview.start,self.preview.end) if self.preview else None
            key=(time_view_key(e),self.paint_offset,preview,str(self.marquee),frozenset(e.selected_chords),e.hovered_chord,e.selected_chord,self.velocity_visible,self.aux_ruler_scale)
            cached_layer(self,p,key,self.paint_content)
            p.setClipRect(KEY_W,0,self.width()-KEY_W,self.height());p.setRenderHint(QPainter.RenderHint.Antialiasing)
            if e.anchor_tick is not None:
                p.setPen(QPen(paint_color('#426BAA'),1.2,Qt.PenStyle.DashLine));p.drawLine(QPointF(self.x_at(e.anchor_tick),0),QPointF(self.x_at(e.anchor_tick),self.height()))
            x=self.x_at(e.visual_tick());p.setPen(QPen(paint_color('#D15F49'),2));p.drawLine(QPointF(x,0),QPointF(x,self.height()))
        finally:self.paint_offset=None

    def paint_content(self,p):
        from lingfeng.ui.theme import roll_pitch_name as pitch_name, roll_degree_text as degree_text
        e=self.editor;project=e.project;p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(),paint_color('#FAFBFD'))
        p.setFont(QFont('Microsoft YaHei',9));p.setPen(paint_color('#66768B'))
        p.drawText(QRectF(9,self.height_grip.height(),KEY_W-9,min(24,self.card_height()-self.height_grip.height())),
                   Qt.AlignmentFlag.AlignVCenter,tr('和弦'))
        p.setClipRect(KEY_W,0,self.width()-KEY_W,self.card_height())
        left=(KEY_W-self.x_at(0))/e.zoom*PPQ;right=(self.width()-self.x_at(0))/e.zoom*PPQ
        starts=project.starts;first=max(0,bisect_right(starts,left)-1);last=min(len(starts)-1,bisect_right(starts,right))
        for start in starts[first:last]:
            x=self.x_at(start)
            if -200<x<self.width()+200:
                p.setPen(QPen(paint_color('#E3E8EE'),1));p.drawLine(int(x),0,int(x),self.height())
        self.paint_aux_ruler(p)
        self.boxes=[]
        display=[]
        for original in project.chords:
            chord=self.preview_chord(original)
            if chord.end>=left and chord.start<=right:display.append((original,chord))
        # Stationary cards first; originals and incoming edits form the overlay.
        # Timeline order must not hide a left chord's preview beneath its neighbor.
        for original,chord in display:
            if chord is original:self.paint_card(p,original,chord)
        for old in self.drag_originals if self.preview else ():
            current=self.preview_chord(old)
            if (old.start,old.end)!=(current.start,current.end):
                p.save();p.setClipRect(QRectF(self.x_at(old.start),0,old.duration/PPQ*e.zoom,self.card_height()),Qt.ClipOperation.IntersectClip)
                paint_drag_ghost(p,self.card_rect(old));p.restore()
        for original,chord in display:
            if chord is not original:self.paint_card(p,original,chord)
        if self.marquee:
            p.setPen(QPen(paint_color('#247D6E'),1,Qt.PenStyle.DashLine));p.setBrush(QColor(88,158,154,50));p.drawRect(self.marquee)

    def paint_card(self,p,original,chord):
        e=self.editor;project=e.project
        x=self.x_at(chord.start);w=chord.duration/PPQ*e.zoom
        if x+w<KEY_W or x>self.width():return
        r=self.card_rect(chord);self.boxes.append((r,chord))
        p.save();p.setClipRect(QRectF(x,0,w,self.card_height()),Qt.ClipOperation.IntersectClip)
        # Reserve a clean gutter even at bar/ruler divisions. Rounded corners
        # and two-pixel highlights must not stack with the neighboring border.
        p.save();p.setRenderHint(QPainter.RenderHint.Antialiasing,False)
        p.fillRect(QRectF(x,3,w,self.card_height()-6),paint_color('#FAFBFD'));p.restore()
        radius=min(6,r.width()/2)
        # The destination covers lower cards' labels; only the original is a ghost.
        marked=original.marked
        p.setPen(QPen(paint_color('#C39245' if marked else '#C7D9D7'),min(1,r.width()),Qt.PenStyle.DashLine if marked else Qt.PenStyle.SolidLine))
        p.setBrush(paint_color('#FFF5E4' if marked else '#EDF5F2'));p.drawRoundedRect(r,radius,radius)
        p.save();p.setClipRect(r.adjusted(5,3,-4,-3),Qt.ClipOperation.IntersectClip)
        p.setPen(paint_color('#275D54'));p.setFont(chord_title_font())
        visible=r.intersected(QRectF(KEY_W,0,self.width()-KEY_W,self.height()))
        details=self.show_card_details()
        title=visible.adjusted(7,CHORD_CARD_PADDING,-5,-CHORD_CARD_PADDING)
        if details:title.setHeight(max(CHORD_TITLE_HEIGHT,p.fontMetrics().height()))
        info=original
        if details and marked and visible.width()>=100:
            p.setFont(QFont('Microsoft YaHei',8));p.setPen(paint_color('#8C5D24'))
            badge_width=min(p.fontMetrics().horizontalAdvance(tr('手动标记'))+8,visible.width()-55)
            badge=QRectF(visible.right()-badge_width-5,visible.top()+5,badge_width,18)
            p.drawText(badge,Qt.AlignmentFlag.AlignCenter,p.fontMetrics().elidedText(tr('手动标记'),Qt.TextElideMode.ElideRight,int(badge.width())))
            title.setRight(badge.left()-4)
            p.setFont(chord_title_font());p.setPen(paint_color('#275D54'))
        p.drawText(title,Qt.AlignmentFlag.AlignVCenter,p.fontMetrics().elidedText(roman_label(project,info,roll=True),Qt.TextElideMode.ElideRight,max(0,int(title.width()))))
        if details:
            p.setFont(QFont('Microsoft YaHei',8));p.setPen(paint_color('#65827D'))
            subtitle=QRectF(title.left(),title.bottom()+1,visible.right()-5-title.left(),CHORD_SUBTITLE_HEIGHT)
            detail=tr('无和弦') if info.empty else contextual_chord_name(project,info)
            if marked and visible.width()<100:detail=tr('手动标记')+' · '+detail
            p.drawText(subtitle,Qt.AlignmentFlag.AlignVCenter,p.fontMetrics().elidedText(detail,Qt.TextElideMode.ElideRight,max(0,int(subtitle.width()))))
        p.restore()
        if chord.id in e.selected_chords or chord.id==e.hovered_chord or chord.id==e.selected_chord:
            p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(QPen(paint_color('#247D6E'),min(2,r.width())));p.drawRoundedRect(r,radius,radius)
        if chord is not original:
            self.paint_aux_ruler(p,r)
            p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(QPen(paint_color('#247D6E'),min(2,r.width())));p.drawRoundedRect(r,radius,radius)
        p.restore()

    def ruler_ticks(self):
        """Visual beat divisions, independent of the editor's snap grid."""
        if not self.aux_ruler_scale:return
        project=self.editor.project;left=self.tick_at(KEY_W);right=self.tick_at(self.width())
        for bar in range(project.measure_at(left),project.measure_at(right)+1):
            a,b=project.starts[bar:bar+2]
            spans=ruler_spans(project,bar,a)
            scale=self.aux_ruler_scale
            ticks=(a,) if scale=='bar' else (
                t for i,(s,e) in enumerate(spans) if i % max(1,int(scale)) == 0
                for t in range(s,min(b,e),max(1,round((e-s)*min(1,scale)))))
            heads={s for s,_ in spans}
            for tick in ticks:
                if tick>right:break
                x=self.x_at(tick)
                if x<KEY_W:continue
                yield x,14 if tick==a else 9 if tick in heads else 5,beat_label(bar,spans,tick)

    def paint_aux_ruler(self,p,overlay=None):
        if not self.aux_ruler_scale:return
        p.save();p.setClipRect(overlay or QRectF(KEY_W,0,self.width()-KEY_W,self.card_height()),Qt.ClipOperation.IntersectClip)
        top,bottom=(overlay.top(),overlay.bottom()) if overlay else (0,self.card_height()-1)
        ink=paint_color('#247D6E' if overlay else '#8191A4');ink.setAlpha(180 if overlay else 140)
        p.setPen(QPen(ink,1));p.setFont(QFont('Segoe UI',8));next_label=KEY_W
        show_labels=not overlay and self.show_card_details()
        for x,length,label in self.ruler_ticks():
            length=min(length,(bottom-top)/3)
            p.drawLine(QPointF(x,top),QPointF(x,top+length));p.drawLine(QPointF(x,bottom-length),QPointF(x,bottom))
            if show_labels and x>=next_label:
                p.drawText(QPointF(x+4,(top+bottom)/2+4),label);next_label=x+p.fontMetrics().horizontalAdvance(label)+16
        p.restore()

    def wheelEvent(self,event):
        self.editor.time_wheel(event,event.position().x()-self.offset())

    def audition_click(self,cid,held):
        if cid in self.editor.selected_chords:
            self.editor.chordAudition.emit(cid)
            if held:self.editor.chordAuditionHeld.emit(cid)
            self.editor.chordAuditionReleased.emit()

    def mousePressEvent(self,event):
        self.click_audition.cancel()
        if event.button()==Qt.MouseButton.MiddleButton:
            self.pan_state=(QPointF(event.position()),self.editor.horizontalScrollBar().value());self.setCursor(Qt.CursorShape.ClosedHandCursor);return
        if self is self.editor.lane and event.button() in (Qt.MouseButton.LeftButton,Qt.MouseButton.RightButton):
            self.editor.activate_track('chords')
        if event.button()==Qt.MouseButton.RightButton and event.position().x()>=KEY_W:
            self.setFocus();self.right_press=True;self.gesture_moved=False;self.press_pos=QPointF(event.position());self.last_pos=QPointF(event.position())
            self.editor.edit_target='chords';self.editor.elementSelection.emit('chords')
            self.marquee_anchor=(self.tick_at(event.position().x()),event.position().y());self.selection_before=set(self.editor.selected_chords) if event.modifiers()&(Qt.KeyboardModifier.ControlModifier|Qt.KeyboardModifier.ShiftModifier) else set();return
        if event.button()!=Qt.MouseButton.LeftButton or event.position().x()<KEY_W:return
        self.edge_timer.stop();self.marquee_anchor=None;self.collapse_click=None;self.gesture_moved=False;self.previews={};self.drag_originals=[];self.drag=None;self.preview=None
        self.setFocus();self.editor.edit_target='chords';self.editor.elementSelection.emit('chords')
        self.press_pos=QPointF(event.position());self.selection_before=set(self.editor.selected_chords)
        hit=self.chord_hit(event.position())
        self.toggle_off=False
        if hit:
            r,c=hit;e=self.editor
            edge=min(8,r.width()/3)
            mode='left' if event.position().x()<r.left()+edge else 'end' if event.position().x()>r.right()-edge else 'move'
            if mode=='move':self.click_audition.press(c.id,event.position())
            if event.modifiers()&Qt.KeyboardModifier.ShiftModifier and e.chord_anchor:
                ordered=sorted(e.project.chords,key=lambda x:x.start);indices={c.id:i for i,c in enumerate(ordered)}
                if e.chord_anchor in indices:
                    a,b=sorted((indices[e.chord_anchor],indices[c.id]));ids={item.id for item in ordered[a:b+1]}
                    if event.modifiers()&Qt.KeyboardModifier.ControlModifier:ids|=e.selected_chords
                    e.selected_chords=ids;self.selection_event(ids);self.update();return
            self.toggle_off=c.id in e.selected_chords and len(e.selected_chords)==1 and not event.modifiers()
            e.chord_anchor=c.id
            control=bool(event.modifiers()&Qt.KeyboardModifier.ControlModifier)
            ids=set(e.selected_chords) if control or c.id in e.selected_chords else set()
            if not event.modifiers() and c.id in ids and len(ids)>1:self.collapse_click=c.id
            if control and c.id in ids:ids.remove(c.id)
            else:ids.add(c.id)
            e.selected_chords=ids;e.selected_chord=c.id if c.id in ids else '';self.selection_event(ids);e.chordSelected.emit(e.selected_chord)
            if control:self.update();return
            self.press_time=time.monotonic()
            self.last_pos=QPointF(event.position());self.drag=(mode,copy.deepcopy(c),self.tick_at(event.position().x()))
            self.drag_ids=set(ids);self.drop_tick=None;self.preview_delta=0
            self.drag_originals=copy.deepcopy([chord for chord in e.project.chords if chord.id in ids])
            if mode!='move':self.drag=('pending',self.drag);self.hold_timer.start()
            self.update()
        else:
            if not event.modifiers()&(Qt.KeyboardModifier.ControlModifier|Qt.KeyboardModifier.ShiftModifier):self.selection_before=set()
            self.last_pos=QPointF(event.position());self.marquee_anchor=(self.tick_at(event.position().x()),event.position().y())
            self.marquee=QRectF(self.press_pos,self.press_pos);self.selection_event(self.selection_before)

    def select_marquee(self,pos):
        if self.marquee_anchor is None:return
        tick,y=self.marquee_anchor
        self.marquee=QRectF(QPointF(self.x_at(tick),y),QPointF(max(KEY_W,min(self.width(),pos.x())),pos.y())).normalized()
        self.marquee.setHeight(max(1,self.marquee.height()))
        e=self.editor
        left=self.tick_at(self.marquee.left()-3);right=self.tick_at(self.marquee.right())
        ids=self.selection_before|{c.id for c in e.project.chords
                                   if c.start<=right and c.end>=left and self.marquee.intersects(self.card_rect(c))}
        if ids!=self.highlight_ids or ids!=e.selected_chords:
            e.selected_chords=ids;self.selection_event(ids)
        self.update()

    def begin_resize(self):
        if self.drag and self.drag[0]=='pending':
            self.drag=self.drag[1];self.setCursor(Qt.CursorShape.SizeHorCursor)
            if self.last_pos is not None and self.press_pos is not None and abs(self.last_pos.x()-self.press_pos.x())>=4:
                self.gesture_moved=True;self.move_to(self.last_pos)

    def mouseMoveEvent(self,event):
        self.click_audition.move(event.position())
        if self.pan_state:
            pos,scroll=self.pan_state;self.editor.pan_to(round(scroll+pos.x()-event.position().x()));return
        self.last_pos=QPointF(event.position())
        if self.right_press:
            if (event.position()-self.press_pos).manhattanLength()>=4:self.gesture_moved=True
            if self.gesture_moved:
                self.select_marquee(event.position());self.setCursor(Qt.CursorShape.CrossCursor)
                if not self.edge_timer.isActive():self.edge_timer.start()
            return
        if self.marquee is not None:
            self.select_marquee(event.position())
            if (event.position()-self.press_pos).manhattanLength()>4 and not self.edge_timer.isActive():self.edge_timer.start()
            return
        if not self.drag:
            hit=self.chord_hit(event.position())
            cid=hit[1].id if hit else ''
            self.hover_event(cid)
            compact=not getattr(self.editor,'score_mode',False)
            tooltip_key=(id(self.editor.project),self.editor.music_revision,cid,compact)
            if tooltip_key!=getattr(self,'tooltip_key',None):
                self.tooltip_key=tooltip_key
                self.setToolTip(chord_details(self.editor.project,hit[1],compact=compact,roll=True) if hit else '')
            self.setCursor(Qt.CursorShape.SizeHorCursor if hit and min(event.position().x()-hit[0].left(),hit[0].right()-event.position().x())<min(8,hit[0].width()/3) else Qt.CursorShape.OpenHandCursor if hit else Qt.CursorShape.ArrowCursor)
            return
        mode=self.drag[1][0] if self.drag[0]=='pending' else self.drag[0]
        distance=abs(event.position().x()-self.press_pos.x()) if self.press_pos is not None and mode in ('left','end') else (event.position()-self.press_pos).manhattanLength() if self.press_pos is not None else 0
        resizing=self.gesture_moved and mode in ('left','end')
        if resizing or self.press_pos is None or distance>QApplication.startDragDistance():
            self.gesture_moved=True
            self.toggle_off=False;self.move_to(event.position())
            if not self.edge_timer.isActive():self.edge_timer.start()

    def move_to(self,pos):
        if not self.drag or self.drag[0]=='pending':return
        mode,old,tick=self.drag;c=copy.deepcopy(old);e=self.editor
        if mode=='move':
            from lingfeng.music.chord_operations import can_move_horizontal
            selected=[c for c in e.project.chords if c.id in self.drag_ids]
            if not can_move_horizontal(e.project,selected):
                self.preview=None;self.previews={};e.refresh();self.update();return
            raw=int((pos.x()-self.offset()-KEY_W+e.horizontalScrollBar().value())/e.zoom*PPQ)
            self.preview_delta=e.snapped(raw-tick);self.drop_tick=raw;c.start=old.start+self.preview_delta
            from lingfeng.music.meter import signature
            valid=not 0<=raw<e.project.end or signature(e.project,raw)==signature(e.project,old.start)
            self.setCursor(Qt.CursorShape.ClosedHandCursor if valid else Qt.CursorShape.ForbiddenCursor)
        else:
            edge=old.start if mode=='left' else old.end
            target=edge+self.tick_at(pos.x())-tick
            snapped=e.snap_time(target)
            start=max(0,min(old.end-e.grid,snapped)) if mode=='left' else old.start
            end=min(e.project.end,max(old.start+e.grid,snapped)) if mode=='end' else old.end
            from lingfeng.music.meter import resize_bounds
            start,end=resize_bounds(e.project,old,start,end)
            # An imported edge can lie between grid lines. Keep it as a snap target.
            candidate=start if mode=='left' else end
            if abs(target-candidate)<abs(target-edge):
                c.start=start;c.duration=end-start
        self.preview=c;self.previews={c.id:c}
        if mode=='move':
            self.previews={}
            for old_chord in self.drag_originals:
                target=copy.deepcopy(old_chord);target.start+=self.preview_delta;self.previews[target.id]=target
        e.refresh();self.update()

    def scroll_drag_edge(self):
        selecting=self.marquee is not None
        if not (selecting or self.drag and self.drag[0]!='pending') or self.last_pos is None or not QApplication.mouseButtons()&(Qt.MouseButton.LeftButton|Qt.MouseButton.RightButton) or not self.isVisible():self.edge_timer.stop();return
        x=self.last_pos.x();left=KEY_W+self.offset();right=self.width();delta=0
        if x<left+24:delta=-max(1,min(12,round((left+24-x)/2)))
        elif x>right-24:delta=max(1,min(12,round((x-right+24)/2)))
        bar=self.editor.horizontalScrollBar();before=bar.value()
        if delta:bar.setValue(before+delta);self.editor.navigationRequested.emit()
        if bar.value()!=before:
            if selecting:self.select_marquee(self.last_pos)
            else:self.move_to(self.last_pos)

    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MouseButton.MiddleButton:
            if self.pan_state:
                pos,scroll=self.pan_state;self.editor.pan_to(round(scroll+pos.x()-event.position().x()))
            self.pan_state=None;self.unsetCursor();return
        if event.button()==Qt.MouseButton.RightButton and self.right_press:
            moved=self.gesture_moved;self.right_press=False;self.edge_timer.stop();self.marquee=None;self.marquee_anchor=None;self.press_pos=None;self.unsetCursor();self.editor.refresh();self.update()
            self.context_handled=time.monotonic();self.active_menu=self.context_menu(event.position().toPoint(),preserve=moved);self.active_menu.popup(event.globalPosition().toPoint());return
        if event.button()!=Qt.MouseButton.LeftButton:return
        self.edge_timer.stop()
        if self.drag and self.drag[0]=='pending' and time.monotonic()-self.press_time>=self.hold_timer.interval()/1000:
            self.last_pos=QPointF(event.position());self.begin_resize()
        self.hold_timer.stop()
        if self.drag and self.drag[0] in ('left','end') and self.gesture_moved:
            self.move_to(event.position())
        if self.preview and self.drag:
            c=self.preview;old=self.drag[1]
            if self.drag[0]=='move' and self.preview_delta:
                self.editor.chordCommand.emit('drag_move',(set(self.drag_ids),self.preview_delta,self.drop_tick))
            elif (c.start,c.duration)!=(old.start,old.duration):
                # Generate/crop MIDI only on release, never while painting a preview.
                c=resize_chord(old,c.start,c.end,project=self.editor.project)
                (self.editor.chordStructureChanged if self.structure else self.editor.chordMoved).emit(c)
        if self.collapse_click and not self.gesture_moved:
            cid=self.collapse_click;self.editor.selected_chords={cid};self.editor.selected_chord=cid;self.selection_event({cid});self.editor.chordSelected.emit(cid)
        elif self.toggle_off and not self.gesture_moved:
            self.editor.selected_chord='';self.editor.selected_chords=set();self.selection_event(set());self.editor.chordSelected.emit('')
        self.click_audition.release(event.position(),self.editor.selected_chords)
        self.drag=None;self.preview=None;self.previews={};self.drag_originals=[];self.collapse_click=None;self.marquee=None;self.marquee_anchor=None;self.press_pos=None;self.toggle_off=False;self.unsetCursor();self.editor.refresh();self.update()

    def mouseDoubleClickEvent(self,event):
        self.click_audition.cancel()
        if event.button()!=Qt.MouseButton.LeftButton:return
        self.hold_timer.stop()
        self.drag=None;self.preview=None;self.previews={};self.drag_originals=[];self.collapse_click=None
        if event.position().x()<KEY_W:return
        tick=self.tick_at(event.position().x())
        chord=self.editor.project.chord_at(tick)
        if chord:self.editor.chordRequested.emit(chord.id,tick)

    def context_menu(self,pos,preserve=False):
        self.click_audition.cancel()
        from lingfeng.music.model import SHARP, QUALITIES
        from lingfeng.music.chord_operations import (can_merge_chords, can_move_diatonic, can_apply_pattern,
                                                    can_edit_chord_symbol, can_edit_chord_root, quality_items)
        e=self.editor;raw_tick=self.tick_at(pos.x());tick=max(0,min(e.project.end-1,e.snap_time(raw_tick)))
        clicked_chord=e.project.chord_at(raw_tick)
        chord=clicked_chord or e.project.chord_at(tick)
        e.edit_target='chords';e.elementSelection.emit('chords')
        ids=set(e.selected_chords)
        if not preserve and chord and chord.id not in ids:ids={chord.id}
        self.selection_event(ids)
        selected=sorted((c for c in e.project.chords if c.id in ids),key=lambda c:c.start)
        chord=chord or (selected[0] if selected else None)
        single=len(selected)==1
        can_change_roots=bool(selected) and all(can_edit_chord_root(c,e.project) for c in selected)
        known=single and can_edit_chord_symbol(selected[0],e.project)
        editable_bass=single and can_change_roots
        menu=QMenu(self);menu.setToolTipsVisible(True)
        def action(label,callback,enabled=True,key=None):
            a=menu.addAction(tr(label),callback);a.setEnabled(enabled)
            if key:menu_shortcut(a,e,key)
            return a
        self.insertion_menu(menu,tr('插入空白和弦'),tick)
        self.insertion_menu(menu,tr('在定位线处插入空白和弦'),e.position_tick())
        paste_here=('在此和弦开头覆盖粘贴',clicked_chord.start) if clicked_chord else ('在此粘贴和弦',tick)
        for label,target in [paste_here,('在定位线处粘贴和弦',e.position_tick())]:
            allowed=getattr(e,'chord_clipboard',None)
            action(label,lambda checked=False,t=target:e.chordCommand.emit('paste',t),bool(allowed and allowed.can_paste(e.project,target)),key='paste_selection' if label=='在定位线处粘贴和弦' else None)
        menu.addSeparator()
        action('复制所选和弦',lambda:e.chordCommand.emit('copy',ids),bool(selected),key='copy_selection')
        action('剪切所选和弦',lambda:e.chordCommand.emit('cut',ids),bool(selected),key='cut_selection')
        position=e.position_tick();at=e.project.chord_at(position)
        action('在定位线处分割和弦',lambda:e.chordCommand.emit('split_at',position),bool(at and at.start<position<at.end))
        action('二等分和弦',lambda:e.chordCommand.emit('split',ids),can_split(selected),key='split')
        action('合并相邻和弦',lambda:e.chordCommand.emit('merge',ids),can_merge_chords(selected,e.project),key='merge')
        menu.addSeparator()
        action('从此和弦开始应用和弦进行…',lambda:e.chordCommand.emit('progression',selected[0].id),single)
        action('管理和弦',lambda:e.chordCommand.emit('catalog_chords',ids),single)
        action('管理和弦节奏型',lambda:e.chordCommand.emit('catalog_rhythms',ids),single)
        named=bool(selected) and all(c.display_symbol is not None and (c.notes!=[] or c.instrument_analysis is not None) for c in selected)
        action('按顺序保存为和弦进行…',lambda:e.chordCommand.emit('capture_progression',ids),any(not c.empty for c in selected))
        action('检索和弦进行…',lambda:e.chordCommand.emit('search_progressions',ids),named)
        menu.addSeparator();moves=menu.addMenu(tr('和弦移动'));menu.move_menu=moves
        from lingfeng.music.chord_operations import can_move_horizontal
        for label,direction in [('向左移动一个格点',-1),('向右移动一个格点',1)]:
            a,b=e.bucket(max(0,min(e.project.end-1,selected[0].start if selected else tick)))
            act=moves.addAction(tr(label),lambda checked=False,d=direction,step=b-a:e.chordCommand.emit('move:'+str(d*step),ids));act.setEnabled(can_move_horizontal(e.project,selected))
            menu_shortcut(act,e,'left' if direction<0 else 'right')
        moves.addSeparator()
        for label,steps in [('根音升高半音（恢复原位）',1),('根音降低半音（恢复原位）',-1)]:
            act=moves.addAction(tr(label),lambda checked=False,v=steps:e.chordCommand.emit(f'root_step:{v}',ids));act.setEnabled(can_change_roots)
            menu_shortcut(act,e,'up' if steps>0 else 'down')
        moves.addSeparator()
        for label,steps in [('调内上移一级',1),('调内下移一级',-1)]:
            act=moves.addAction(tr(label),lambda checked=False,v=steps:e.chordCommand.emit(f'diatonic:{v}',ids));act.setEnabled(can_change_roots and can_move_diatonic(e.project,selected,steps));act.setToolTip(tr('调整和弦性质以保持调内，并恢复原位低音。保留实际音符的节奏。'))
            menu_shortcut(act,e,'scale_up' if steps>0 else 'scale_down')
        moves.addSeparator()
        for label,delta in [('升高半音',1),('降低半音',-1),('升高八度',12),('降低八度',-12)]:
            act=moves.addAction(tr(label),lambda checked=False,d=delta:e.chordCommand.emit(f'transpose:{d}',ids));act.setEnabled(bool(selected));act.setToolTip(tr('移调实际 MIDI 音符，保留起止位置和力度。'))
        moves.setEnabled(bool(selected))
        menu.addSeparator()
        action('编辑和弦…',lambda:e.chordRequested.emit(chord.id,tick),single,key='edit_chord')
        action('设置和弦标记…',lambda:e.chordCommand.emit('mark',selected[0].id),single)
        disabled=menu.addAction(tr('禁用和弦识别'));disabled.setEnabled(bool(selected))
        menu.recognition_action=disabled;disabled.setCheckable(True)
        disabled.setChecked(bool(selected) and all(c.recognition_disabled for c in selected))
        disabled.triggered.connect(lambda checked:e.chordCommand.emit('recognition:'+str(int(checked)),ids))
        disabled.setToolTip(tr('暂停和弦识别并保留实际 MIDI。取消后移除手工标记，重新识别和弦。'))
        sources=menu.addMenu(tr('和弦识别来源'));menu.recognition_source_menu=sources
        sources.setEnabled(bool(selected));sources.setToolTipsVisible(True)
        group=QActionGroup(sources)
        for label,code,value in (('跟随全局设置','default',None),('和弦卷帘与旋律 2','1',True),('仅和弦卷帘','0',False)):
            a=sources.addAction(tr(label),lambda checked=False,key=code:e.chordCommand.emit('recognition_source:'+key,ids))
            a.setData(code);a.setCheckable(True);group.addAction(a)
            a.setChecked(bool(selected) and all(c.include_instrument_in_recognition is value for c in selected))
            a.setToolTip(tr('所选和弦禁用识别时，恢复识别后应用此设置。'))
        if single:
            from lingfeng.music.recognition import candidate_label, chord_candidates, current_chord_candidate
            target=selected[0];candidates=chord_candidates(target,e.project)
            current=current_chord_candidate(e.project,target)
            if any(candidate!=current for candidate in candidates):
                names=menu.addMenu(tr('其他识别名称'));menu.recognition_names_menu=names
                name_group=QActionGroup(names)
                for candidate in candidates:
                    label=candidate_label(e.project,target,candidate)
                    choice=names.addAction(label,lambda checked=False,c=candidate,cid=target.id:
                                           e.chordCommand.emit('recognition_name',(cid,c)))
                    choice.setCheckable(True);name_group.addAction(choice);choice.setData(candidate)
                    choice.setChecked(candidate==current)
                    choice.setEnabled(candidate!=current)
        action('在和弦卷帘中编辑',lambda:e.harmonyRequested.emit(chord.id),single)
        action('试听和弦',lambda:e.chordCommand.emit('audition',ids),bool(selected))
        from lingfeng.ui.velocity_menu import populate_velocity_menu
        velocity=menu.addMenu(tr('修改力度'));menu.velocity_menu=velocity;velocity.setEnabled(bool(selected))
        velocities={n.velocity for c in selected for n in c.render_notes()}|{c.velocity for c in selected}
        populate_velocity_menu(velocity,'harmony',lambda value:e.chordCommand.emit('velocity:'+str(value),ids),default_first=False,current=velocities)
        roots=menu.addMenu(tr('和弦根音'));menu.root_menu=roots;roots.setEnabled(editable_bass)
        context=display_context(e.project.context_at(chord.start if chord else tick));tonic=context.tonic
        for label,pc in theme.pitch_class_choices(tonic,context.mode):
            a=roots.addAction(label,lambda checked=False,v=pc:e.chordCommand.emit('root:'+str(v),ids));a.setData(pc);a.setEnabled(editable_bass);a.setCheckable(True);a.setChecked(bool(single and chord and chord.root%12==pc))
        quick=menu.addMenu(tr('和弦性质'));menu.quality_menu=quick;quick.setEnabled(known)
        if known and not editable_bass:
            quick.addSection(tr('更改性质将按当前根音重新生成标准原位和弦，替换块内 MIDI。'))
        from lingfeng.platform.chord_preferences import quick_qualities
        labels=dict(quality_items())
        for quality in quick_qualities():
            label=labels[quality]
            a=quick.addAction(label,lambda checked=False,q=quality:e.chordCommand.emit('quality:'+q,ids));a.setData(quality);a.setEnabled(known);a.setCheckable(True);a.setChecked(bool(single and chord and chord.quality==quality))
        if quick.actions():quick.addSeparator()
        quick.addAction(tr('从完整和弦列表选择…'),lambda:e.chordCommand.emit('quality_picker',ids)).setEnabled(known)
        bass=menu.addMenu(tr('替换低音'));menu.bass_menu=bass;bass.setEnabled(editable_bass)
        for label,pc in theme.pitch_class_choices(tonic,context.mode):
            a=bass.addAction(label,lambda checked=False,v=pc:e.chordCommand.emit('bass:'+str(v),ids));a.setData(pc);a.setEnabled(editable_bass)
        inversion=menu.addMenu(tr('和弦转位'));menu.inversion_menu=inversion;inversion.setEnabled(editable_bass)
        tones=QUALITIES[chord.quality if chord else '']
        for index,title in enumerate(('原位','第一转位','第二转位','第三转位','第四转位')):
            available=editable_bass and index<len(tones)
            label=tr(title)+(' · '+SHARP[(chord.root+tones[index])%12] if available else '')
            a=inversion.addAction(label,lambda checked=False,i=index:e.chordCommand.emit('inversion:'+str(i),ids));a.setEnabled(available)
        patterns=menu.addMenu(tr('节奏型'));menu.pattern_menu=patterns;patterns.setEnabled(bool(selected));patterns.setToolTipsVisible(True)
        from lingfeng.music.rhythm import supports
        for code,label in PATTERNS.items():
            a=patterns.addAction(tr(label),lambda checked=False,c=code:e.chordCommand.emit('pattern:'+c,ids));a.setEnabled(can_apply_pattern(e.project,selected,code))
            if not a.isEnabled():a.setToolTip(tr('更改节奏型要求所选和弦均可识别、拍号相同，且支持该节奏型。'))
            if chord and not supports(code,e.project,chord.start):a.setToolTip(tr('该节奏型不支持和弦起点的拍号。'))
        menu.addSeparator();action('删除所选和弦',lambda:e.chordCommand.emit('delete',ids),bool(selected),key='delete')
        menu.addSeparator();menu.addAction(self.velocity_action)
        menu.action_refs=menu.actions()
        for sub in (moves,roots,quick,inversion,patterns,sources):sub.action_refs=sub.actions()
        from lingfeng.ui.menu_layout import arrange_chord_menu
        arrange_chord_menu(menu)
        return menu

    def insertion_menu(self,menu,title,tick):
        sub=menu.addMenu(title)
        options=[('自动','auto')]+[(f'{n} 拍',f'beats:{n}') for n in (1,2,3)]+[(f'{n} 小节',f'bars:{n}') for n in (1,2,3,4)]
        for label,length in options:
            action=sub.addAction(tr(label),lambda checked=False,l=length:self.editor.chordCommand.emit('insert',(tick,l)))
        sub.setEnabled(0<=tick<self.editor.project.end)
        return sub

    def contextMenuEvent(self,event):
        if self.right_press or time.monotonic()-self.context_handled<.5:return
        if event.pos().x()<KEY_W:return
        self.setFocus()
        self.context_menu(event.pos()).exec(event.globalPos())

    def keyPressEvent(self,event):
        e=self.editor;e.edit_target='chords'
        if event.key()==Qt.Key.Key_Escape:
            self.click_audition.cancel()
            self.edge_timer.stop();self.hold_timer.stop();self.drag=None;self.preview=None;self.previews={};self.drag_originals=[];self.collapse_click=None;self.marquee=None;self.marquee_anchor=None;self.selection_event(set());e.refresh();self.update();return
        from lingfeng.ui.keybindings import binding_owner
        if binding_owner(self) is not None:return super().keyPressEvent(event)
        if event.key() in (Qt.Key.Key_Delete,Qt.Key.Key_Backspace):e.chordCommand.emit('delete',set(e.selected_chords));return
        if event.matches(QKeySequence.StandardKey.SelectAll):self.selection_event({c.id for c in e.project.chords});return
        super().keyPressEvent(event)

    def leaveEvent(self,event):
        self.hover_event('');super().leaveEvent(event)

    def hideEvent(self,event):
        self.pan_state=None;self.right_press=False
        self.watch_height_handles();self.height_grip.drag=None;self.height_drag_neighbor=None
        self.edge_timer.stop();self.hold_timer.stop();self.click_audition.cancel()
        self.drag=None;self.preview=None;self.previews={};self.drag_originals=[];self.collapse_click=None
        self.marquee=None;self.marquee_anchor=None;self.press_pos=None;self.toggle_off=False;self.unsetCursor()
        super().hideEvent(event)


class ChordVelocityLane(QWidget):
    """One velocity per chord; explicit note dynamics are changed only on commit."""
    def __init__(self,lane):
        super().__init__(lane);self.lane=lane;self.drag_ids=set();self.value=None
        self.setToolTip(tr('拖动和弦力度柱，统一设置该和弦内所有音符的力度；多选时同时设置所选和弦。'))

    def paintEvent(self,event):
        p=QPainter(self);p.fillRect(self.rect(),paint_color('#F9FBFD'));p.setFont(QFont('Segoe UI',8));p.setPen(paint_color('#8191A4'))
        p.drawText(8,18,tr('力度'));p.drawText(8,36,'1–127');p.setClipRect(KEY_W,0,self.width()-KEY_W,self.height())
        for chord in self.lane.editor.project.chords:
            x=max(KEY_W+4,self.lane.x_at(chord.start)+4)
            if self.lane.x_at(chord.end)<KEY_W or x>self.width():continue
            value=self.value if chord.id in self.drag_ids else chord.velocity
            p.setPen(QPen(paint_color('#247D6E') if chord.id in self.lane.editor.selected_chords else paint_color('#9AB4CB'),5))
            p.drawLine(QPointF(x,self.height()-4),QPointF(x,self.height()-4-value/127*(self.height()-10)))

    def mousePressEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton or event.position().x()<KEY_W:return
        e=self.lane.editor;chord=e.project.chord_at(self.lane.tick_at(event.position().x()))
        if chord:
            self.lane.setFocus();e.edit_target='chords';e.elementSelection.emit('chords')
            self.drag_ids=set(e.selected_chords) if chord.id in e.selected_chords else {chord.id}
            self.lane.selection_event(self.drag_ids);self.mouseMoveEvent(event)

    def mouseMoveEvent(self,event):
        if self.drag_ids:
            self.value=max(1,min(127,round((self.height()-4-event.position().y())/(self.height()-10)*127)));self.update()

    def mouseReleaseEvent(self,event):
        if self.drag_ids and self.value is not None:
            self.lane.editor.chordCommand.emit('velocity:'+str(self.value),set(self.drag_ids))
        self.drag_ids=set();self.value=None;self.update()

    def wheelEvent(self,event):self.lane.wheelEvent(event)

    def contextMenuEvent(self,event):
        if event.pos().x()<KEY_W:return
        e=self.lane.editor;chord=e.project.chord_at(self.lane.tick_at(event.pos().x()))
        if chord is None:return
        ids=set(e.selected_chords) if chord.id in e.selected_chords else {chord.id}
        e.edit_target='chords';e.elementSelection.emit('chords');self.lane.selection_event(ids)
        from lingfeng.ui.velocity_menu import input_velocity
        input_velocity(self,'harmony',lambda value:e.chordCommand.emit('velocity:'+str(value),ids))


class VelocityLane(QWidget):
    """Shared time scale; choose a note first to edit voices at the same tick."""
    def __init__(self,editor):
        super().__init__(editor);self.editor=editor;self.drag_note=None
        self.setToolTip(tr('拖动力度柱调整 1–127；同一时刻多个音符时，先在网格选中要修改的音符。'))

    def paintEvent(self,event):
        e=self.editor;p=QPainter(self);p.fillRect(self.rect(),paint_color('#F9FBFD'))
        p.setFont(QFont('Segoe UI',8));p.setPen(paint_color('#8191A4'));p.drawText(8,18,tr('力度'));p.drawText(8,36,'1–127')
        p.setClipRect(KEY_W,0,self.width()-KEY_W,self.height())
        for n in e.notes:
            x=e.x_at(n.start)+4
            if not KEY_W<=x<=self.width():continue
            value=self.drag_note.velocity if self.drag_note and self.drag_note.id==n.id else n.velocity
            p.setPen(QPen(paint_color('#247D6E') if n.id==e.selected_note else paint_color('#9AB4CB'),5 if n.id==e.selected_note else 3))
            p.drawLine(QPointF(x,self.height()-4),QPointF(x,self.height()-4-value/127*(self.height()-10)))

    def mousePressEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton or event.position().x()<KEY_W:return
        e=self.editor;near=[n for n in e.notes if abs(e.x_at(n.start)+4-event.position().x())<10]
        if near:
            n=next((n for n in near if n.id==e.selected_note),near[-1]);self.drag_note=copy.deepcopy(n)
            e.selected_note=n.id;e.selected_ids={n.id};e.noteSelected.emit(n.id);self.mouseMoveEvent(event)

    def mouseMoveEvent(self,event):
        if self.drag_note:
            self.drag_note.velocity=max(1,min(127,round((self.height()-4-event.position().y())/(self.height()-10)*127)))
            self.update()

    def mouseReleaseEvent(self,event):
        if self.drag_note:
            note=self.drag_note;self.drag_note=None;self.editor.noteMoved.emit(note);self.editor.refresh()

    def contextMenuEvent(self,event):
        if event.pos().x()<KEY_W:return
        e=self.editor;near=[n for n in e.notes if abs(e.x_at(n.start)+4-event.pos().x())<10]
        if near:
            note=next((n for n in near if n.id in e.selected_ids),near[-1])
            if note.id not in e.selected_ids:e.selected_ids=e.expand_note_selection({note.id});e.selected_note=note.id
        if not e.selected_notes():return
        e.edit_target='notes';e.elementSelection.emit('notes');e.refresh()
        from lingfeng.ui.velocity_menu import input_velocity
        input_velocity(self,e.velocity_role,lambda value:e.commandRequested.emit('velocity:'+str(value),e.position_tick()))


class NavigatorHeightGrip(QWidget):
    def __init__(self,navigator):
        super().__init__(navigator)
        self.navigator=navigator;self.drag=None
        self.setCursor(Qt.CursorShape.SizeVerCursor)
        self.setAccessibleName(tr('上下拖动调整导航器高度'))

    def mousePressEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton:return super().mousePressEvent(event)
        self.drag=(event.globalPosition().y(),self.navigator.height(),self.navigator.navigator_height)
        event.accept()

    def mouseMoveEvent(self,event):
        if self.drag is None:return super().mouseMoveEvent(event)
        origin,height,_=self.drag
        target=max(NAVIGATOR_MIN_HEIGHT,min(NAVIGATOR_MAX_HEIGHT,height+round(event.globalPosition().y()-origin)))
        if target!=self.navigator.height():self.navigator.set_navigator_height(target)
        event.accept()

    def mouseReleaseEvent(self,event):
        if self.drag is None or event.button()!=Qt.MouseButton.LeftButton:return super().mouseReleaseEvent(event)
        _,height,previous=self.drag
        self.mouseMoveEvent(event);self.drag=None
        if self.navigator.height()!=height:self.navigator.navigatorHeightChanged.emit(self.navigator.height())
        else:self.navigator.set_navigator_height(previous)
        event.accept()

    def hideEvent(self,event):
        self.drag=None;super().hideEvent(event)


def navigator_colors(values):
    colors = NAVIGATOR_DEFAULT_COLORS.copy()
    if isinstance(values, dict):
        for track in colors:
            value = values.get(track)
            if isinstance(value, str) and QColor.isValidColorName(value):
                colors[track] = QColor(value).name().upper()
    return colors


class TimelineNavigator(QWidget):
    navigatorHeightChanged=Signal(int)
    TRACK_NAMES=('vocal','chords','instrument')
    def __init__(self,editor):
        super().__init__(editor);self.editor=editor
        self.visible_tracks=('vocal','instrument');self.navigator_height=None
        self.navigator_layout='pitch';self.track_colors=NAVIGATOR_DEFAULT_COLORS.copy()
        self._tracks_key=None;self._tracks=();self._updating_height=False
        self.height_grip=NavigatorHeightGrip(self)
        self.setFixedHeight(self.preferred_height())
        self.setToolTip(tr('导航器：点击或拖动浏览，取消跟随但不移动播放游标；Ctrl / Shift + 滚轮缩放。'))

    def set_visible_tracks(self,tracks):
        self.visible_tracks=tuple(name for name in self.TRACK_NAMES if name in tracks)
        self.update_height();self.update()

    def set_appearance(self, layout, colors):
        self.navigator_layout = 'stacked' if layout == 'stacked' else 'pitch'
        self.track_colors = navigator_colors(colors)
        self.update()

    def set_navigator_height(self,height):
        self.navigator_height=None if height is None else max(NAVIGATOR_MIN_HEIGHT,min(NAVIGATOR_MAX_HEIGHT,int(height)))
        self.update_height();self.update()

    def active_tracks(self):
        e=self.editor;project=e.project
        key=(id(project),e.music_revision,self.visible_tracks)
        if key!=self._tracks_key:
            tracks=[]
            for index,name in enumerate(self.TRACK_NAMES):
                if name not in self.visible_tracks:continue
                if index==1:
                    notes=e.overview_harmony
                    if notes is None:notes=e.notes if e.role=='harmony' else project.harmony_notes()
                else:notes=project.notes if index==0 else project.instrument_notes
                if notes:tracks.append((index,notes))
            self._tracks=tuple(tracks);self._tracks_key=key
        return self._tracks

    def preferred_height(self):
        if self.navigator_height is not None:return self.navigator_height
        ids={index for index,_ in self.active_tracks()}
        # Keep the overview tall enough to read both tracks in either layout.
        units=len(ids)-(.25 if {0,2}<=ids else 0)
        return max(NAVIGATOR_MIN_HEIGHT,round(6+24*units))

    def update_height(self):
        if self._updating_height:return
        self._updating_height=True
        try:
            height=self.preferred_height()
            if height==self.height():return
            e=self.editor
            if self is getattr(e,'navigator',None):
                anchor=e.vertical_anchor();self.setFixedHeight(height)
                e.update_panel_layout();e.set_vertical_anchor(anchor);e.repaint_view()
            else:self.setFixedHeight(height)
        finally:self._updating_height=False

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.height_grip.setGeometry(0,max(0,self.height()-10),KEY_W,10)
        self.height_grip.raise_()

    def track_bands(self):
        tracks=dict(self.active_tracks());melodies=[index for index in (0,2) if index in tracks]
        overlap=(1 if self.navigator_layout=='pitch' else .25) if len(melodies)==2 else 0
        count=len(tracks)-overlap
        band=max(1,(self.height()-6)/max(1,count));result={};top=3
        for index in melodies:
            result[index]=(top,band);top+=band*(1-overlap)
        if 1 in tracks:result[1]=(self.height()-3-band,band)
        return result

    def segments(self):
        project=self.editor.project;width=max(1,self.width()-KEY_W)
        tracks=dict(self.active_tracks());bands=self.track_bands()
        scale=width/project.end
        melody_pitches=[n.pitch for index,notes in tracks.items() if index!=1 for n in notes]
        melody_range=(min(melody_pitches,default=48),max(melody_pitches,default=72))
        harmony_range=(min((n.pitch for n in tracks.get(1,())),default=48),max((n.pitch for n in tracks.get(1,())),default=72))
        result=[]
        for index in (2,1,0):
            if index not in tracks:continue
            notes=tracks[index];top,band=bands[index]
            low,high=harmony_range if index==1 else melody_range
            for n in notes:
                position=(high-n.pitch)/(high-low) if high>low else .5
                x=KEY_W+n.start*scale;y=top+2+position*max(0,band-4)
                result.append((index,x,y,x+max(1,n.duration*scale)))
        return result

    def paintEvent(self,event):
        e=self.editor;p=QPainter(self);width=max(1,self.width()-KEY_W)
        # Overview music is independent of the camera. Only the viewport box
        # and transport cursors move while browsing the piano roll.
        cached_layer(self,p,(id(e.project),e.music_revision,self.visible_tracks,self.navigator_layout,
                             tuple(self.track_colors.values())),self.paint_content)
        p.setClipRect(KEY_W,0,width,self.height());p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint_camera(p)
        if e.anchor_tick is not None:
            x=KEY_W+e.anchor_tick/e.project.end*width;p.setPen(QPen(paint_color('#426BAA'),1.2,Qt.PenStyle.DashLine));p.drawLine(QPointF(x,0),QPointF(x,self.height()))
        x=KEY_W+e.cursor_tick/e.project.end*width;p.setPen(QPen(paint_color('#D15F49'),2));p.drawLine(QPointF(x,0),QPointF(x,self.height()))

    def paint_content(self,p):
        e=self.editor;p.fillRect(self.rect(),paint_color('#EDF2F7'));width=max(1,self.width()-KEY_W)
        p.setFont(QFont('Microsoft YaHei',7))
        bands=self.track_bands()
        colors=[paint_color(self.track_colors[name]) if self.track_colors[name]==NAVIGATOR_DEFAULT_COLORS[name]
                else QColor(self.track_colors[name]) for name in self.TRACK_NAMES]
        shared_melody=self.navigator_layout=='pitch' and 0 in bands and 2 in bands
        for index,(top,band) in bands.items():
            if shared_melody and index in (0,2):
                # The two legends retain separate rows alongside a common pitch axis.
                band/=2
                if index==2:top+=band
            p.setPen(colors[index])
            p.drawText(QRectF(8,top,KEY_W-12,band),Qt.AlignmentFlag.AlignVCenter,tr(('人声','和弦','乐器')[index]))
        p.setClipRect(KEY_W,0,width,self.height())
        lines={index:[] for index in bands}
        for index,x,y,end in self.segments():
            lines[index].append(QLineF(x,y,end,y))
        for index in (2,1,0):
            if index in lines and not (shared_melody and index==2):
                p.setPen(QPen(colors[index],2 if index==0 else 1.6))
                p.drawLines(lines[index])
        if shared_melody:
            # Recolor only the instrument pixels covered by vocal strokes.
            # Painting a solid mask also handles repeated notes on either track.
            ratio=p.device().devicePixelRatioF()
            layer=QPixmap(round(self.width()*ratio),round(self.height()*ratio))
            layer.setDevicePixelRatio(ratio);layer.fill(Qt.GlobalColor.transparent)
            ink=QPainter(layer)
            try:
                ink.setPen(QPen(colors[2],2));ink.drawLines(lines[2])
                ink.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
                a,b=colors[0].getRgb(),colors[2].getRgb()
                mixed=QColor(*[(x+y+1)//2 for x,y in zip(a[:3],b[:3])])
                ink.setPen(QPen(mixed,2));ink.drawLines(lines[0])
            finally:ink.end()
            p.drawPixmap(QPointF(0,0),layer)
        # Section markers are boundaries in the overview, leaving the musical
        # labels in the ruler and jump menu where they have room to be read.
        p.setPen(QPen(paint_color('#7E8D9F'),1,Qt.PenStyle.DashLine));p.setBrush(paint_color('#7E8D9F'))
        duration=e.project.end
        for tick,measure in zip(e.project.starts,e.project.measures):
            if not measure.section_points():continue
            x=KEY_W+tick/duration*width
            p.drawLine(QPointF(x,2),QPointF(x,self.height()-2))
            cap=QPainterPath();cap.moveTo(x-3,1);cap.lineTo(x+3,1);cap.lineTo(x,5);cap.closeSubpath();p.drawPath(cap)

    def paint_camera(self,p):
        e=self.editor;width=max(1,self.width()-KEY_W)
        left=e.horizontalScrollBar().value()/e.zoom*PPQ
        visible=(e.viewport().width()-KEY_W)/e.zoom*PPQ
        rect=QRectF(KEY_W+left/e.project.end*width,2,min(visible,e.project.end-left)/e.project.end*width,self.height()-4)
        p.save();p.setRenderHint(QPainter.RenderHint.Antialiasing,False)
        p.setPen(QPen(paint_color('#44786E'),1));p.setBrush(QColor(88,158,154,35));p.drawRect(rect);p.restore()

    def browse_to(self,x):
        e=self.editor;tick=max(0,(x-KEY_W)/max(1,self.width()-KEY_W)*e.project.end)
        e.horizontalScrollBar().setValue(int(tick/PPQ*e.zoom-(e.viewport().width()-KEY_W)/2));e.repaint_view();e.navigationRequested.emit()

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and event.position().x()>=KEY_W:self.browse_to(event.position().x())

    def mouseMoveEvent(self,event):
        if event.buttons()&Qt.MouseButton.LeftButton and event.position().x()>=KEY_W:self.browse_to(event.position().x())

    def wheelEvent(self,event):self.editor.wheelEvent(event)


class PitchScrollBar(QScrollBar):
    def __init__(self,parent):
        super().__init__(Qt.Orientation.Vertical,parent)
        self.wheel_speed=WHEEL_SCROLL_DEFAULT

    def wheelEvent(self,event):
        scaled=QWheelEvent(
            event.position(),event.globalPosition(),event.pixelDelta()*self.wheel_speed,
            event.angleDelta()*self.wheel_speed,event.buttons(),event.modifiers(),
            event.phase(),event.inverted(),event.source(),event.pointingDevice(),
        )
        scaled.setTimestamp(event.timestamp())
        super().wheelEvent(scaled)
        event.setAccepted(scaled.isAccepted())


class PianoRoll(QAbstractScrollArea):
    MIN_ZOOM=32
    MAX_ZOOM=2048  # Pixels per quarter note: a 64th remains editable at 128 px.
    notesSelectionChanged=Signal()
    elementSelection=Signal(str)
    noteAdded=Signal(object)
    noteMoved=Signal(object)
    noteSelected=Signal(str)
    noteProperties=Signal(str)
    noteDeleted=Signal(str)
    chordRequested=Signal(str,int)
    deleteChord=Signal(str)
    selectionChanged=Signal(object)
    loopRangeChanged=Signal(object)
    playheadChanged=Signal(int)
    audition=Signal(object)
    auditionReleased=Signal()
    chordAuditionReleased=Signal()
    chordAuditionHeld=Signal(str)
    chordSelected=Signal(str)
    chordMoved=Signal(object)
    chordStructureChanged=Signal(object)
    harmonyRequested=Signal(str)
    notesBatch=Signal(object,object)
    viewChanged=Signal()
    timeViewChanged=Signal()
    navigationRequested=Signal()
    markerPropagationRequested=Signal(int,str)
    markerRequested=Signal(int)
    measureActivated=Signal(int)
    sectionRequested=Signal(object,str)
    measureSelectionRequested=Signal(list,str)
    insertMeasureRequested=Signal(int)
    deleteMeasuresRequested=Signal(object)
    playRequested=Signal(int)
    contextRequested=Signal(object)
    markerEditRequested=Signal(object,str)
    commandRequested=Signal(str,int)
    notesResized=Signal(object)
    chordCommand=Signal(str,object)
    chordSelection=Signal(object)
    chordHover=Signal(str)
    chordAudition=Signal(str)

    def __init__(self,project,parent=None,role='melody'):
        super().__init__(parent)
        self.setVerticalScrollBar(PitchScrollBar(self))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.paint_revision=0;self.time_revision=0;self.music_revision=0;self.cache_renders=0
        self._note_indexes={};self.overview_harmony=None
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.project=project;self.zoom=78;self.row_height=20
        self.melody_track=0
        self.role=role;self.tool='smart';self.edit_target='notes';self.selected_chord='';self.selected_ids=set();self.selected_chords=set();self.hovered_chord='';self.chord_anchor='';self.external_ruler=False;self.shared_pitches=None
        self.previews={};self.gesture_notes=[];self.marquee=None;self.has_note_clipboard=False;self.last_created=None;self.shift_pressed=False
        self.notes=project.notes if role=='melody' else project.harmony_notes()
        self.grid=240;self.grid_bars=0;self.duration=-1;self.duration_bars=0;self.previous_duration=None;self.previous_note_id='';self.granularity='grid';self.timeline_anchor=None;self.timeline_drag_state=None;self.last_note_selection=frozenset()
        self.loop_range=None;self.loop_anchor=None;self.timeline_gesture=TimelineGesture(self.viewport(),lambda:self)
        self.pan_state=None;self.right_press=False;self.context_handled=0;self.gap_click=False;self.camera_batch=False
        self.marquee_hold=QTimer(self);self.marquee_hold.setSingleShot(True);self.marquee_hold.setInterval(250);self.marquee_hold.timeout.connect(self.begin_marquee)
        self.selection=[[0,3840]];self.selected_note='';self.play_tick=None;self.anchor_tick=None
        self.drag=None;self.preview=None;self.hit_notes=[];self.compact=False;self.pitch_range=None;self.manual_pitch_range=(48,72);self.cursor_tick=0
        self.panels={'velocity':False,'chords':True,'drums':False,'ruler':True,'navigator':True}
        self.drum_lane=None
        self.active_track='chords'
        self.pitches=list(range(108,20,-1))
        self.low,self.high=21,108
        self.setViewportMargins(0,0,0,170)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.lane=ChordLane(self)
        if role=='harmony':self.lane.setParent(self.viewport())
        self.velocity_lane=VelocityLane(self);self.navigator=TimelineNavigator(self)
        self.horizontalScrollBar().valueChanged.connect(self.time_view_changed)
        watch_scrollbar(self.horizontalScrollBar(),self.navigationRequested.emit)
        watch_scrollbar(self.verticalScrollBar(),self.navigationRequested.emit)
        self.verticalScrollBar().valueChanged.connect(self.repaint_view)
        self.setMinimumHeight(250)
        self.press_pos=None;self.last_pos=None;self.gesture_moved=False;self.last_delete=None
        self.edge_timer=QTimer(self);self.edge_timer.setInterval(30);self.edge_timer.timeout.connect(self.scroll_drag_edge)
        self.delete_click=False;self.structure_gesture=False;self.structure_boxes=[]
        self.update_ranges()
        self.set_panel('velocity',False)

    def set_project(self,p):
        self.project=p
        self.notes=p.melody_notes(self.melody_track) if self.role=='melody' else p.harmony_notes()
        self._note_indexes.clear();self.music_revision+=1;self.overview_harmony=None
        if self.selected_ids:self.selected_ids.intersection_update(n.id for n in self.notes)
        chord_ids={c.id for c in p.chords}
        self.selected_chords.intersection_update(chord_ids|getattr(self,'transient_chord_ids',set()))
        if self.selected_chord not in chord_ids:self.selected_chord=''
        end=p.end
        if self.selection:
            self.selection=[[max(0,min(a,end-1)),min(b,end)] for a,b in self.selection if a<end]
            if not self.selection:self.selection=[[0,p.measures[0].ticks]]
        self.update_ranges();self.refresh_timeline()

    def update_ranges(self):
        # Allow trailing viewing space, so zooming near the end does not move the anchor.
        self.horizontalScrollBar().setRange(0,max(0,int(self.project.end/PPQ*self.zoom)))
        self.horizontalScrollBar().setPageStep(self.viewport().width())
        if self.pitch_range is not None:
            low,high=self.pitch_range;self.pitches=list(range(high,low-1,-1))
        elif self.compact:
            used=self.shared_pitches
            if used is None:
                used={n.pitch for n in self.notes}
                if self.role=='melody':used.update(n.pitch for n in self.project.melody_notes(1-self.melody_track))
            self.pitches=sorted(used or {min(108,self.project.context_at(0).tonic+12)},reverse=True)
        else:self.pitches=list(range(108,20,-1))
        self.low,self.high=min(self.pitches),max(self.pitches)
        self.pitch_rows={pitch:index for index,pitch in enumerate(self.pitches)}
        self.verticalScrollBar().setRange(0,max(0,len(self.pitches)*self.row_height-self.viewport().height()+self.ruler_height))
        self.verticalScrollBar().setPageStep(max(1,self.viewport().height()-self.ruler_height))

    @property
    def bar_ruler_height(self):return RULER_H-RULER_TIME_H if self.panels['ruler'] else 22

    @property
    def timeline_height(self):return 0 if self.external_ruler else self.bar_ruler_height+RULER_TIME_H

    @property
    def ruler_height(self):
        if self.role!='harmony':return self.timeline_height
        return self.timeline_height+sum(h for key,_,h in self.arrangement_rows() if self.panels[key])

    def arrangement_rows(self):
        rows=[('chords',self.lane,self.lane.total_height())]
        if self.drum_lane is not None:rows.append(('drums',self.drum_lane,self.lane.chord_height))
        return rows

    def attach_drum_lane(self,owner):
        if self.drum_lane is not None:return
        from lingfeng.ui.roll_arrangement import RollDrumLane
        self.drum_lane=RollDrumLane(self,owner)
        self.arrangement_owner=owner
        self.update_panel_layout()

    def activate_track(self,key):
        if key==self.active_track:return
        self.active_track=key
        owner=getattr(self,'arrangement_owner',None)
        if owner and getattr(owner,'workspace_ready',False):owner.refresh_track_highlights()

    def visual_tick(self):
        clock=getattr(self,'playback_clock',None)
        return clock() if clock is not None and self.play_tick is not None else self.cursor_tick

    def position_tick(self):
        return int(self.anchor_tick if self.anchor_tick is not None else self.cursor_tick)

    @property
    def velocity_role(self):
        return 'instrument' if self.role=='melody' and self.melody_track==1 else self.role

    def creation_velocity(self,tick):
        """Use the current chord's dynamics for newly drawn harmony notes."""
        from lingfeng.platform.chord_preferences import default_velocity
        chord=self.project.chord_at(tick) if self.role=='harmony' else None
        return chord.velocity if chord is not None and chord.notes!=[] else default_velocity(self.velocity_role)

    def set_compact(self,value):
        self.compact=bool(value);self.pitch_range=None;self.update_ranges();self.center_pitch(60);self.refresh();self.viewChanged.emit()

    def set_pitch_range(self,low,high):
        """Filter visible keys without rewriting music or the note selection."""
        if type(low) is not int or type(high) is not int or not 21<=low<=high<=108:
            raise ValueError(tr('音高范围必须在 A0–C8 内，且最低音不能高于最高音。'))
        self.pitch_range=(low,high);self.manual_pitch_range=self.pitch_range;self.compact=False
        self.update_ranges();self.center_pitch((low+high)/2);self.refresh();self.viewChanged.emit()

    def set_row_height(self,value):
        # Preserve the exact row position at the center of the note area,
        # excluding the ruler and chord structure header.
        anchor=self.vertical_anchor()
        self.row_height=value;self.update_ranges()
        self.set_vertical_anchor(anchor)
        self.has_centered_view=True;self.center_generation=getattr(self,'center_generation',0)+1
        self.refresh();self.viewChanged.emit()

    def vertical_view_key(self):
        return (self.verticalScrollBar().value(),self.row_height,self.viewport().height(),self.ruler_height,tuple(self.pitches))

    def vertical_anchor(self):
        if getattr(self,'pitch_anchor_key',None)==self.vertical_view_key():return self.pitch_anchor
        return (self.verticalScrollBar().value()+max(0,self.viewport().height()-self.ruler_height)/2)/self.row_height

    def set_vertical_anchor(self,anchor):
        middle=max(0,self.viewport().height()-self.ruler_height)/2;value=round(anchor*self.row_height-middle)
        self.verticalScrollBar().setValue(value)
        # Retain subpixel precision across successive size changes. If a range
        # boundary clamps scrolling, use the center that is actually visible.
        self.pitch_anchor=anchor if self.verticalScrollBar().value()==value else (self.verticalScrollBar().value()+middle)/self.row_height
        self.pitch_anchor_key=self.vertical_view_key()

    def set_panel(self,key,visible):
        self.panels[key]=visible
        if key in ('chords','drums') and (self.active_track is None or not self.panels[self.active_track]):
            self.activate_track(next((k for k in ('chords','drums') if self.panels[k]),None))
        if key=='navigator' and visible:self.navigator.update_height()
        self.update_panel_layout();self.refresh()

    def update_panel_layout(self):
        navigator_height=self.navigator.preferred_height() if self.panels['navigator'] else 0
        height=58*bool(self.panels['velocity'])+navigator_height
        if self.role!='harmony':height+=sum(size for key,_,size in self.arrangement_rows() if self.panels[key])
        self.setMinimumHeight(self.ruler_height+height+62)
        self.setViewportMargins(0,0,0,height)
        self.layout_panels();self.update_ranges()

    def layout_panels(self):
        y=self.viewport().geometry().bottom()+1;w=self.viewport().width()
        navigator_height=self.navigator.preferred_height() if self.panels['navigator'] else 0
        top=self.timeline_height
        for key,widget,height in [('velocity',self.velocity_lane,58),*self.arrangement_rows(),('navigator',self.navigator,navigator_height)]:
            widget.setVisible(self.panels[key])
            if key in ('chords','drums') and self.role=='harmony':
                if self.panels[key]:
                    widget.setGeometry(0,top,w,height);widget.raise_();top+=height
                continue
            if self.panels[key]:widget.setGeometry(self.viewport().geometry().left(),y,w,height);y+=height

    def center_pitch(self,pitch=60):
        self.has_centered_view=True;self.center_generation=getattr(self,'center_generation',0)+1
        index=min(range(len(self.pitches)),key=lambda i:abs(self.pitches[i]-pitch))
        self.set_vertical_anchor(index+.5)

    def refresh(self,*args):
        """Refresh after a caller edits project objects in place."""
        self._note_indexes.clear();self.music_revision+=1;self.overview_harmony=None
        self.refresh_timeline()

    def refresh_timeline(self):
        if self.panels['navigator']:self.navigator.update_height()
        self.time_revision+=1
        self.refresh_notes()
        self.repaint_view()

    def refresh_notes(self,*,notify=True):
        """Invalidate note pixels and velocity marks, leaving shared music layers intact."""
        self.paint_revision+=1
        self.refresh_note_selection(notify=notify)

    def refresh_note_selection(self,*,notify=True):
        selection=frozenset(self.selected_ids)
        if selection!=self.last_note_selection:
            self.last_note_selection=selection
            if notify:self.notesSelectionChanged.emit()
        self.viewport().update();self.velocity_lane.update()

    def note_index(self,notes=None):
        notes=self.notes if notes is None else notes
        index=self._note_indexes.get(id(notes))
        if index is None or index.count!=len(notes):
            index=RollNoteIndex(notes);self._note_indexes[id(notes)]=index
        return index

    def repaint_view(self,*args):
        """Repaint a camera change without rebuilding musical selection state."""
        if self.camera_batch:return
        self.viewport().update();self.lane.update();self.lane.velocity_lane.update();self.velocity_lane.update();self.navigator.update()
        if self.drum_lane is not None and self.panels['drums']:self.drum_lane.update()

    def time_view_changed(self,*args):
        if self.camera_batch:return
        self.repaint_view();self.timeViewChanged.emit()

    def pan_to(self,horizontal,vertical=None):
        """Apply both pan axes together and synchronize the time view once."""
        h=self.horizontalScrollBar();v=self.verticalScrollBar();before=(h.value(),v.value())
        self.camera_batch=True
        try:
            h.setValue(horizontal)
            if vertical is not None:v.setValue(vertical)
        finally:self.camera_batch=False
        if before!=(h.value(),v.value()):
            self.repaint_view()
            if h.value()!=before[0]:self.timeViewChanged.emit()
        self.navigationRequested.emit()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.layout_panels()
        self.update_ranges()

    def x_at(self,tick):
        return KEY_W+tick/PPQ*self.zoom-self.horizontalScrollBar().value()

    def zoom_at(self,factor,x=None):
        """Keep the time under x fixed; clamp at the beginning when zooming out."""
        width=max(0,self.viewport().width()-KEY_W)
        local=width/2 if x is None else max(0,min(width,x-KEY_W))
        bar=self.horizontalScrollBar();beat=(bar.value()+local)/self.zoom
        zoom=max(self.MIN_ZOOM,min(self.MAX_ZOOM,self.zoom*factor))
        if zoom==self.zoom:return
        # Linked views must only observe the final zoom and scroll together.
        blocked=bar.blockSignals(True)
        try:
            self.zoom=zoom;self.update_ranges();bar.setValue(round(beat*zoom-local))
        finally:bar.blockSignals(blocked)
        self.refresh();self.viewChanged.emit();self.timeViewChanged.emit()

    def tick_at(self,x):
        return max(0,min(self.project.end-1,int((x-KEY_W+self.horizontalScrollBar().value())/self.zoom*PPQ)))

    def y_at(self,pitch):
        index=self.pitch_rows.get(pitch)
        if index is None:index=min(range(len(self.pitches)),key=lambda i:abs(self.pitches[i]-pitch))
        return self.ruler_height+index*self.row_height-self.verticalScrollBar().value()

    def pitch_at(self,y):
        index=int((y-self.ruler_height+self.verticalScrollBar().value())//self.row_height)
        return self.pitches[max(0,min(len(self.pitches)-1,index))]

    def snapped(self,tick):
        return int(round(tick/self.grid))*self.grid

    def ensure_tick(self,tick):
        x=self.x_at(tick)
        if x>self.viewport().width()-80:self.horizontalScrollBar().setValue(int(tick/PPQ*self.zoom-self.viewport().width()/3))
        elif x<KEY_W:self.horizontalScrollBar().setValue(int(tick/PPQ*self.zoom))

    def tick_visible(self,tick):
        return KEY_W<=self.x_at(tick)<self.viewport().width()

    def ensure_selection_visible(self,dx=0,dy=0):
        """Keep one selected note visible, without centering the entire selection."""
        notes=self.selected_notes()
        self.ensure_events_visible(notes,dx,dy)

    def ensure_events_visible(self,notes,dx=0,dy=0):
        """Follow the trailing extremity, including selected elements off screen."""
        if not notes:return
        top=self.ruler_height;bottom=self.viewport().height()
        if dy and bottom-top>=self.row_height:
            rows=[self.y_at(n.pitch) for n in notes]
            if not any(top<=y and y+self.row_height<=bottom for y in rows):
                delta=min(rows)+self.row_height-bottom if dy<0 else max(rows)-top
                if (dy<0 and delta>0) or (dy>0 and delta<0):
                    bar=self.verticalScrollBar();bar.setValue(bar.value()+math.ceil(delta))
        if dx:
            left=KEY_W;right=self.viewport().width();candidates=[]
            for note in notes:
                a,b=note.start,note.end
                beat=PPQ*4/self.project.measures[self.project.measure_at(a)].denominator
                required=min((b-a)/PPQ*self.zoom,beat/PPQ*self.zoom,max(1,right-left))
                x1=self.x_at(a);x2=self.x_at(b)
                if min(x2,right)-max(x1,left)>=required-1:return
                candidates.append((x1,x2,required))
            if not candidates:return
            a,b,required=min(candidates,key=lambda c:c[0]) if dx>0 else max(candidates,key=lambda c:c[1])
            delta=a+required-right if dx>0 else b-required-left
            if (dx>0 and delta>0) or (dx<0 and delta<0):
                bar=self.horizontalScrollBar();bar.setValue(bar.value()+math.ceil(delta));self.navigationRequested.emit()

    def scroll_drag_edge(self):
        if not self.drag or self.drag[0] not in ('move','left','resize','draw','marquee') or not self.gesture_moved or self.press_pos is None or not self.isVisible() or not QApplication.mouseButtons()&(Qt.MouseButton.LeftButton|Qt.MouseButton.RightButton):
            self.edge_timer.stop();return
        pos=self.last_pos
        def speed(value,low,high,limit):
            zone=min(28,max(1,(high-low)/4))
            if value<low+zone:return -max(1,round(limit*min(1,(low+zone-value)/zone)))
            if value>high-zone:return max(1,round(limit*min(1,(value-high+zone)/zone)))
            return 0
        dx=speed(pos.x(),KEY_W,self.viewport().width(),12)
        dy=speed(pos.y(),self.ruler_height,self.viewport().height(),8) if self.drag[0] in ('move','draw','marquee') and not (self.drag[0]=='draw' and self.shift_pressed) else 0
        h=self.horizontalScrollBar();v=self.verticalScrollBar();before=(h.value(),v.value())
        h.setValue(h.value()+dx);v.setValue(v.value()+dy)
        if before!=(h.value(),v.value()):self.navigationRequested.emit()
        if before!=(h.value(),v.value()):self.move_gesture(pos)

    def hideEvent(self,event):
        self.pan_state=None;self.right_press=False;self.gap_click=False;self.timeline_gesture.cancel();self.marquee_hold.stop()
        self.edge_timer.stop()
        if self.drag or self.structure_gesture:
            self.auditionReleased.emit()
            self.drag=None;self.preview=None;self.previews={};self.marquee=None;self.press_pos=None;self.collapse_notes=None;self.delete_click=False
            self.structure_gesture=False;self.lane.hold_timer.stop();self.lane.edge_timer.stop()
            self.lane.drag=None;self.lane.preview=None;self.lane.previews={};self.lane.drag_originals=[];self.lane.collapse_click=None
            self.viewport().unsetCursor();self.refresh()
        super().hideEvent(event)

    def note_degree_label(self,pitch,start,end):
        from lingfeng.ui.theme import roll_degree_text as degree_text
        from lingfeng.platform.chord_preferences import relative_major_enabled
        values=[];previous=None
        for context in self.project.contexts:
            if context.start>=end or context.end<=start:continue
            context=display_context(context)
            key=(context.tonic,context.mode)
            if key!=previous:
                label=degree_text(pitch,context.tonic,context.mode)
                if not values or values[-1]!=label or not relative_major_enabled():
                    values.append(label)
                previous=key
        if not values:
            context=display_context(self.project.context_at(start));values=[degree_text(pitch,context.tonic,context.mode)]
        return values[0]+(' ('+', '.join(values[1:])+')' if len(values)>1 else '')

    def paintEvent(self,event):
        p=QPainter(self.viewport())
        preview=(self.lane.preview.start,self.lane.preview.end) if self.lane.preview else None
        cached_layer(self,p,(roll_view_key(self),preview),self.paint_content,self.viewport())
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h=self.viewport().width(),self.viewport().height()
        p.setClipRect(KEY_W,self.ruler_height,w-KEY_W,h-self.ruler_height)
        if self.selected_ids or self.selected_note:
            p.setPen(QPen(paint_color('#1D2D44'),2));p.setBrush(Qt.BrushStyle.NoBrush)
            for rect,note in self.hit_notes:
                if note.id==self.selected_note or note.id in self.selected_ids:
                    self.paint_note_outline(p,rect)
        if self.marquee:
            p.setPen(QPen(paint_color('#247D6E'),1,Qt.PenStyle.DashLine));p.setBrush(QColor(88,158,154,40))
            p.drawRect(self.marquee)
        if self.play_tick is not None:
            p.setPen(QPen(paint_color('#E9FFF8'),2));p.setBrush(Qt.BrushStyle.NoBrush)
            for rect,note in self.hit_notes:
                if note.start<=self.play_tick<note.end:
                    self.paint_note_outline(p,rect,inset=1)
        p.setClipRect(KEY_W,0,w-KEY_W,h)
        if self.anchor_tick is not None:
            x=self.x_at(self.anchor_tick);p.setPen(QPen(paint_color('#426BAA'),1.2,Qt.PenStyle.DashLine));p.drawLine(QPointF(x,0),QPointF(x,h))
        x=self.x_at(self.visual_tick());p.setPen(QPen(paint_color('#D15F49'),2));p.drawLine(QPointF(x,0),QPointF(x,h))

    def category(self,pitch,tick,pitch_sets=None,*,layer='background'):
        tracks=(0,)
        if self.role=='harmony' and layer=='background':
            tracks=theme.HARMONY_BACKGROUND_TRACKS[theme.ROLL_COLORING['harmony']['background_source']]
        category=self.project.category(pitch,tick,self.role,pitch_sets,melody_tracks=tracks)
        if self.role=='melody' and not getattr(self,'show_chord_highlight',True):
            category={'both':'scale','chord':'other'}.get(category,category)
        return colored_category(category,self.role)

    @staticmethod
    def paint_note_outline(painter,rect,inset=0):
        painter.save();painter.setClipRect(rect.adjusted(-1,-2,1,2),Qt.ClipOperation.IntersectClip)
        painter.drawRoundedRect(rect.adjusted(inset,inset,-inset,-inset),3,3)
        painter.restore()

    def paint_content(self,p):
        from lingfeng.ui.theme import roll_pitch_name as pitch_name, roll_degree_text as degree_text
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h=self.viewport().width(),self.viewport().height()
        p.fillRect(self.viewport().rect(),paint_color('#FFFFFF'))
        left=self.tick_at(KEY_W);right=self.tick_at(w)
        edge_left=self.tick_at(KEY_W-4);edge_right=self.tick_at(w+4)
        visible_pitches=[pitch for pitch in self.pitches if self.ruler_height-self.row_height<=self.y_at(pitch)<=h]
        pitch_sets={}
        boundaries=sorted({left,min(self.project.end,right+PPQ),*[c.start for c in self.project.contexts if left<c.start<=right],*[c.end for c in self.project.contexts if left<c.end<=right],*[c.start for c in self.project.chords if left<c.start<=right],*[c.end for c in self.project.chords if left<c.end<=right]})
        note_cuts=sorted({*[c.start for c in self.project.chords],*[c.end for c in self.project.chords],*[c.start for c in self.project.contexts]})
        note_cuts=note_cuts[max(0,bisect_right(note_cuts,left)-1):bisect_right(note_cuts,right)+1]
        p.setClipRect(KEY_W,self.ruler_height,w-KEY_W,h-self.ruler_height)
        for pitch in visible_pitches:
            y=self.y_at(pitch)
            for a,b in zip(boundaries,boundaries[1:]):
                color=roll_color(self.category(pitch,a,pitch_sets))
                p.fillRect(QRectF(self.x_at(a),y,(b-a)/PPQ*self.zoom,self.row_height),color)
            p.setPen(QPen(paint_color('#E8EDF2'),.6));p.drawLine(QPointF(KEY_W,y+self.row_height),QPointF(w,y+self.row_height))
        for tick in self.visible_grid_points(left-self.grid,right+self.grid):
            if not left-self.grid<=tick<=right+self.grid:continue
            x=self.x_at(tick);p.setPen(QPen(paint_color('#EEF1F5'),.5));p.drawLine(QPointF(x,self.ruler_height),QPointF(x,h))
        starts=self.project.starts
        for bar in range(self.project.measure_at(left),self.project.measure_at(right)+1):
            p.setPen(QPen(paint_color('#DAE2EB'),.9))
            for tick in beat_line_ticks(self.project,bar,starts[bar]):
                x=self.x_at(tick);p.drawLine(QPointF(x,self.ruler_height),QPointF(x,h))
        for start in self.project.starts:
            if edge_left<=start<=edge_right:
                x=self.x_at(start);p.setPen(QPen(paint_color('#9BACBF'),1.3));p.drawLine(QPointF(x,self.ruler_height),QPointF(x,h))
        # Region guides belong behind notes, just like beat and bar lines.
        if self.role=='harmony':
            for original in self.project.chords:
                c=self.lane.preview_chord(original)
                for tick in (c.start,c.end):
                    if edge_left<=tick<=edge_right:
                        x=self.x_at(tick);p.setPen(QPen(paint_color('#7BA79C'),1,Qt.PenStyle.DashLine));p.drawLine(QPointF(x,self.ruler_height),QPointF(x,h))
        for a,b in self.selection:
            p.fillRect(QRectF(self.x_at(a),self.ruler_height,(b-a)/PPQ*self.zoom,h-self.ruler_height),QColor(103,135,177,18))
        if self.role=='melody' and getattr(self,'show_chord_highlight',True) and theme.ROLL_COLORING['melody']['match']:
            highlights=getattr(self,'chord_highlights',self.selected_chords|({self.hovered_chord} if self.hovered_chord else set()))
            for chord in self.project.chords:
                if chord.id not in highlights or chord.start>edge_right or chord.end<edge_left:continue
                # Highlight chord pitch classes, including their octave equivalents.
                # The temporal boundary stays subtle; it is not a full-height wash.
                pcs=chord.highlight_pcs if chord.marked or chord.instrument_analysis is not None else chord.pcs
                for pitch in visible_pitches:
                    if pitch%12 not in pcs:continue
                    rect=QRectF(self.x_at(chord.start),self.y_at(pitch),chord.duration/PPQ*self.zoom,self.row_height)
                    p.fillRect(rect,QColor(30,180,135,100));p.setPen(QPen(paint_color('#247D6E'),1.6));p.setBrush(Qt.BrushStyle.NoBrush);p.drawRect(rect.adjusted(1,1,-1,-1))
        if getattr(self,'show_rhythm_highlight',True):
            paint_rhythm_guides(p,self,edge_left,edge_right,self.x_at,self.ruler_height,h)
        if self.role=='melody':
            p.setPen(QPen(paint_color('#647DA7'),1.2,Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            other=self.note_index(self.project.melody_notes(1-self.melody_track))
            for ghost in other.between(left,right,visible_pitches):
                if ghost.start>=right or ghost.end<=left:continue
                y=self.y_at(ghost.pitch)
                if y+self.row_height<=self.ruler_height or y>=h:continue
                rect=QRectF(self.x_at(ghost.start)+1,y+1,max(1,ghost.duration/PPQ*self.zoom-2),self.row_height-2)
                p.drawRoundedRect(rect,3,3)
        self.hit_notes=[]
        for old in self.gesture_notes if self.previews else ():
            current=self.previews.get(old.id)
            if current and (old.start,old.duration,old.pitch)!=(current.start,current.duration,current.pitch):
                paint_drag_ghost(p,QRectF(self.x_at(old.start)+1,self.y_at(old.pitch)+2,max(3,old.duration/PPQ*self.zoom-2),self.row_height-4))
        display=[]
        originals=self.notes if self.previews or self.preview else self.note_index().between(left,right+PPQ,visible_pitches)
        for original in originals:
            if self.drag and original.id in getattr(self,'gesture_deleted',set()):continue
            note=self.previews.get(original.id,self.preview if self.preview and original.id==self.preview.id else original)
            if note.start>right+PPQ or note.end<left or not self.low<=note.pitch<=self.high:continue
            display.append((original,note))
        if self.drag and self.drag[0]=='draw' and self.preview:display.append((self.preview,self.preview))
        # Render incoming edits on top of the old notes they will overwrite.
        display.sort(key=lambda pair:pair[0].id in self.previews or pair[1] is self.preview)
        for original,note in display:
            if note.start>right+PPQ or note.end<left or not self.low<=note.pitch<=self.high:continue
            y=self.y_at(note.pitch);rect=QRectF(self.x_at(note.start)+1,y+2,max(3,note.duration/PPQ*self.zoom-2),self.row_height-4)
            if rect.bottom()<self.ruler_height or rect.top()>h:continue
            self.hit_notes.append((rect,original))
            # Reuse real cuts, including the nearest offscreen endpoints, so
            # clipping retains the original subpixel fill geometry. Degree
            # labels below still use the complete source interval.
            cuts=sorted({note.start,note.end,*[tick for tick in note_cuts if note.start<tick<note.end]})
            path=QPainterPath();path.addRoundedRect(rect,3,3)
            p.save();p.setClipRect(rect,Qt.ClipOperation.IntersectClip);p.setClipPath(path,Qt.ClipOperation.IntersectClip)
            if original.id in self.previews:p.setOpacity(.78)
            # A single rounded silhouette; internal color changes have no gaps or corners.
            for a,b in zip(cuts,cuts[1:]):
                color=roll_color(self.category(note.pitch,a,pitch_sets,layer='note'),'note')
                p.fillRect(QRectF(self.x_at(a),rect.top(),max(0,(b-a)/PPQ*self.zoom),rect.height()),color)
            p.restore()
        if theme.SHOW_NOTE_DEGREES:
            p.setFont(QFont('Segoe UI',9,QFont.Weight.DemiBold))
            for _,note in sorted(display,key=lambda pair:(pair[1].pitch,pair[1].start)):
                end=note.end;y=self.y_at(note.pitch)
                if end<left or note.start>right or y+self.row_height<self.ruler_height or y>h:continue
                label=self.note_degree_label(note.pitch,note.start,end)
                x=max(KEY_W,self.x_at(note.start)+1)+5
                rect=QRectF(x,y+2,max(0,min(w,self.x_at(end)-1)-x-3),self.row_height-4)
                p.setPen(label_color(roll_color(self.category(note.pitch,max(note.start,left),pitch_sets,layer='note'),'note')))
                p.drawText(rect,Qt.AlignmentFlag.AlignVCenter,label)
        # Keyboard is fixed while the time axis scrolls.
        p.setClipping(False);p.fillRect(QRectF(0,self.ruler_height,KEY_W,h-self.ruler_height),paint_color('#FCFDFE'))
        for pitch in self.pitches:
            y=self.y_at(pitch)
            if y<self.ruler_height-self.row_height or y>h:continue
            black=pitch%12 in (1,3,6,8,10)
            p.fillRect(QRectF(0,y,KEY_W-1,self.row_height),paint_color('#EDF1F6') if black else paint_color('#FFFFFF'))
            p.setPen(paint_color('#92A0B0') if black else paint_color('#4A5A6F'));p.setFont(QFont('Segoe UI',8))
            p.drawText(QRectF(8,y,KEY_W-12,self.row_height),Qt.AlignmentFlag.AlignVCenter,pitch_name(pitch))
            p.setPen(paint_color('#E4E9EF'));p.drawLine(QPointF(0,y+self.row_height),QPointF(KEY_W,y+self.row_height))
        if not self.external_ruler:self.paint_ruler(p,w,self.timeline_height,self.x_at)
        if self.external_ruler and self.ruler_height:
            p.fillRect(QRectF(0,0,KEY_W,self.ruler_height),paint_color('#F8FAFC'))
        self.structure_boxes=[]

    def grid_points(self):
        from lingfeng.music.timing import grid_points
        return grid_points(self.project,self.grid,self.grid_bars)

    def visible_grid_points(self,left,right,step=None,bars=None):
        """Generate only ruler/grid divisions intersecting the current viewport."""
        starts=self.project.starts;end=starts[-1]
        if right<0 or left>end:return
        if bars is None:bars=self.grid_bars
        if bars:
            first=max(0,(bisect_right(starts,left)-1)//bars*bars)
            for index in range(first,len(starts),bars):
                tick=starts[index]
                if tick>right:break
                if tick>=left:yield tick
            if (len(starts)-1)%bars and left<=end<=right:yield end
            return
        step=max(1,self.grid if step is None else step)
        first=max(0,bisect_right(starts,left)-1)
        for index in range(first,len(starts)-1):
            a,b=starts[index:index+2]
            if a>right:break
            tick=a+max(0,math.ceil((left-a)/step))*step
            while tick<b and tick<=right:
                yield tick;tick+=step
        if left<=end<=right:yield end

    def snap_time(self,tick):
        from lingfeng.music.timing import snap_time
        return snap_time(self.project,tick,self.grid,self.grid_bars)

    def bucket(self,tick):
        from lingfeng.music.timing import grid_bucket
        return grid_bucket(self.project,tick,self.grid,self.grid_bars)

    def note_duration(self,tick):
        if self.duration==0:a,b=self.bucket(tick);return b-a
        if self.duration==-1:
            note=next((n for n in self.notes if n.id==self.previous_note_id),None)
            if note:self.remember_duration(note)
            if self.previous_duration:return self.previous_duration
            a,b=self.bucket(tick);return b-a
        if self.duration_bars:
            i=self.project.measure_at(tick);j=min(len(self.project.measures),i+self.duration_bars)
            return self.project.starts[j]-self.project.starts[i]
        return self.duration

    def remember_duration(self,note):
        """Track the last edited event, including later edits and linked fragments."""
        note=next((n for n in self.notes if n.id==note.id),None)
        if note is None:return
        self.previous_note_id=note.id
        linked=self.linked_notes(note.id)
        self.previous_duration=max(n.end for n in linked)-min(n.start for n in linked) if linked else note.duration

    def timeline_begin(self,tick,modifiers,*,click=False):
        from lingfeng.music.timing import selected_measures
        bar=self.project.measure_at(tick);ctrl=bool(modifiers&Qt.KeyboardModifier.ControlModifier);shift=bool(modifiers&Qt.KeyboardModifier.ShiftModifier)
        old=set(selected_measures(self.project,self.selection)) if ctrl else set()
        anchor=self.timeline_anchor if shift and self.timeline_anchor is not None else bar
        selected=set(range(min(anchor,bar),max(anchor,bar)+1));chosen=(old^selected) if ctrl and not shift else old|selected
        starts=self.project.starts
        if click and modifiers==Qt.KeyboardModifier.NoModifier and self.selection==[starts[bar:bar+2]]:
            chosen.clear()
        self.selection=[starts[i:i+2] for i in sorted(chosen)]
        self.timeline_drag_state=(True,anchor,old,ctrl and not shift)
        if not shift:self.timeline_anchor=bar
        self.selection=merge_ranges(self.selection);self.selectionChanged.emit(self.selection);self.refresh_timeline()

    def timeline_move(self,tick):
        if self.timeline_drag_state is None:return
        whole,anchor,old,toggle=self.timeline_drag_state
        if whole:
            bar=self.project.measure_at(tick);selected=set(range(min(anchor,bar),max(anchor,bar)+1));chosen=old^selected if toggle else old|selected
            self.selection=[self.project.starts[i:i+2] for i in sorted(chosen)]
        else:
            a,b=self.bucket(tick);self.selection=[[min(anchor,a),max(self.bucket(anchor)[1],b)]]
        self.selection=merge_ranges(self.selection);self.selectionChanged.emit(self.selection);self.refresh_timeline()

    def paint_ruler(self,p,w,h,x_at):
        from lingfeng.ui.theme import roll_key_label
        p.save();p.fillRect(QRectF(0,0,w,h),paint_color('#F8FAFC'));p.setClipRect(KEY_W,0,w-KEY_W,h)
        upper=self.bar_ruler_height
        for a,b in self.selection:p.fillRect(QRectF(x_at(a),0,x_at(b)-x_at(a),upper),paint_color('#E5EDF6'))
        p.fillRect(QRectF(KEY_W,upper,w-KEY_W,h-upper),paint_color('#EDF2F7'))
        if self.loop_range:
            a,b=self.loop_range;rect=QRectF(x_at(a),upper+1,x_at(b)-x_at(a),h-upper-2)
            p.fillRect(rect,paint_color('#BBDDD3'));p.setPen(QPen(paint_color('#247D6E'),1.8))
            for tick in (a,b):p.drawLine(QPointF(x_at(tick),upper+1),QPointF(x_at(tick),h-1))
        starts=self.project.starts
        left=(KEY_W-x_at(0))/self.zoom*PPQ;end=(w-x_at(0))/self.zoom*PPQ
        for tick in self.visible_grid_points(left,end):
            x=x_at(tick)
            if KEY_W<=x<=w:p.setPen(QPen(paint_color('#9BACBF'),.7));p.drawLine(QPointF(x,h-10),QPointF(x,h))
        first=max(0,bisect_right(starts,left)-1);last=min(len(starts)-1,bisect_right(starts,end))
        p.setPen(paint_color('#C4D0DF'))
        for tick in starts[first:last]:
            x=x_at(tick);p.drawLine(QPointF(x,0),QPointF(x,h))
        for i in range(first,last):
            a,b=starts[i:i+2]
            x=x_at(a);right=x_at(b)
            if right<KEY_W or x>w:continue
            spans=ruler_spans(self.project,i,a)
            p.setPen(QPen(paint_color('#8191A4'),1.1))
            for tick in beat_line_ticks(self.project,i,a):
                gx=x_at(tick);p.drawLine(QPointF(gx,h-15),QPointF(gx,h))
            label_x=max(KEY_W,x)
            measure=self.project.measures[i]
            partial=measure.ticks<measure.nominal_ticks
            p.save();p.setClipRect(QRectF(x+1,0,max(0,right-x-2),h),Qt.ClipOperation.IntersectClip)
            p.setFont(QFont('Segoe UI',9,QFont.Weight.DemiBold));p.setPen(paint_color('#34465E'));p.drawText(QPointF(label_x+6,16),str(i+1))
            section=measure.section_label()
            if section and x>=KEY_W:
                section_x=x+6+p.fontMetrics().horizontalAdvance(str(i+1))+10
                p.setFont(QFont('Segoe UI',8,QFont.Weight.DemiBold));p.setPen(paint_color('#247D6E'))
                room=max(0,int(min(w,right)-section_x-4))
                p.drawText(QPointF(section_x,16),p.fontMetrics().elidedText(section,Qt.TextElideMode.ElideRight,room))
            if self.panels['ruler'] and self.project.marker_visible(i):
                context=self.project.context_at(a)
                limit=min(w,right-1,x_at(context.end))
                meter=meter_label(measure)
                p.setFont(QFont('Segoe UI',8));p.setPen(paint_color('#34465E'))
                if p.fontMetrics().horizontalAdvance(meter)>limit-label_x-1:
                    p.setFont(QFont('Segoe UI',7))
                meter_width=p.fontMetrics().horizontalAdvance(meter)
                meter_x=max(label_x+1,min(label_x+6,limit-meter_width))
                room=max(0,int(limit-meter_x))
                p.drawText(QPointF(meter_x,34),p.fontMetrics().elidedText(meter,Qt.TextElideMode.ElideRight,room))
                key_x=meter_x+meter_width+12
                if key_x<limit:
                    p.setFont(QFont('Segoe UI',8))
                    p.drawText(QPointF(key_x,34),p.fontMetrics().elidedText(roll_key_label(context),Qt.TextElideMode.ElideRight,int(limit-key_x)))
            # At fine zoom, label visible grid positions as bar.beat + fraction.
            if not self.grid_bars:
                inset=1 if partial else 4
                next_label=label_x+inset
                p.setFont(QFont('Segoe UI',8));p.setPen(paint_color('#66768B'))
                ticks={s for s,_ in spans}
                if self.grid/PPQ*self.zoom>=48:ticks.update(range(a,b,max(1,self.grid)))
                for tick in sorted(ticks):
                    gx=x_at(tick)+inset
                    if gx<next_label or gx>=min(w,right):continue
                    label=beat_label(i,spans,tick)
                    width=p.fontMetrics().horizontalAdvance(label)
                    if gx+width>min(w,right)-inset:continue
                    p.drawText(QPointF(gx,upper+14),label);next_label=gx+width+12
            p.restore()
        if self.panels['ruler']:
            for c in self.project.contexts:
                if c.start in starts:continue
                x=x_at(c.start)
                bar_end=starts[self.project.measure_at(c.start)+1]
                limit=min(w,x_at(min(c.end,bar_end))-1)
                if x>w or limit<=KEY_W:continue
                p.setPen(paint_color('#927241'));p.drawLine(QPointF(x,20),QPointF(x,h))
                p.setFont(QFont('Segoe UI',8))
                p.save();p.setClipRect(QRectF(x,0,max(0,limit-x),upper),Qt.ClipOperation.IntersectClip)
                room=max(0,int(limit-x-3))
                p.drawText(QPointF(x+3,34),p.fontMetrics().elidedText(roll_key_label(c),Qt.TextElideMode.ElideRight,room))
                p.restore()
        p.restore();p.fillRect(QRectF(0,0,KEY_W,h),paint_color('#F8FAFC'));p.setFont(QFont('Microsoft YaHei',8));p.setPen(paint_color('#78879B'));p.drawText(6,17,tr('小节'));p.drawText(6,upper+19,tr('时间尺'))
        p.setPen(QPen(paint_color('#9BACBF'),1));p.drawLine(QPointF(0,upper),QPointF(w,upper))

    def note_hit(self,pos):
        if not KEY_W<=pos.x()<self.viewport().width() or not self.ruler_height<=pos.y()<self.viewport().height():return None
        row=int((pos.y()-self.ruler_height+self.verticalScrollBar().value())//self.row_height)
        if not 0<=row<len(self.pitches):return None
        pitch=self.pitches[row]
        clip=QRectF(KEY_W,self.ruler_height,self.viewport().width()-KEY_W,self.viewport().height()-self.ruler_height)
        notes=self.note_index().between(self.tick_at(pos.x()-4),self.tick_at(pos.x()+1),(pitch,))
        for note in reversed(list(notes)):
            rect=QRectF(self.x_at(note.start)+1,self.y_at(pitch)+2,max(3,note.duration/PPQ*self.zoom-2),self.row_height-4).intersected(clip)
            if rect.contains(pos):return rect,note
        return None

    def linked_notes(self,nid):
        note=self.note_index().by_id.get(nid)
        return [note] if note is not None else []

    def expand_note_selection(self,ids):
        return self.note_index().by_id.keys() & ids

    def cell_interior(self,pos):
        if not (KEY_W<pos.x()<self.viewport().width() and self.ruler_height<pos.y()<self.viewport().height()):return False
        raw_tick=(pos.x()-KEY_W+self.horizontalScrollBar().value())/self.zoom*PPQ
        if not 0<=raw_tick<self.project.end:return False
        row=(pos.y()-self.ruler_height+self.verticalScrollBar().value())/self.row_height
        if not 0<=row<len(self.pitches):return False
        a,b=self.bucket(raw_tick);cell_width=(b-a)/PPQ*self.zoom
        dx=(raw_tick-a)/PPQ*self.zoom;dy=(row%1)*self.row_height
        return not self.grid_gap(pos) and min(dy,self.row_height-dy)>2

    def place_cursor(self,pos):
        if pos.x()<KEY_W:return
        if not self.bar_ruler_height<=pos.y()<self.timeline_height and (not self.grid_gap(pos) or self.note_hit(pos)):return
        last=self.grid_points()[-2]
        self.cursor_tick=max(0,min(last,self.snap_time(self.tick_at(pos.x()))))
        self.playheadChanged.emit(self.cursor_tick);self.refresh()

    def grid_gap(self,pos):
        if not (KEY_W<pos.x()<self.viewport().width() and self.ruler_height<=pos.y()<self.viewport().height()):return False
        raw=(pos.x()-KEY_W+self.horizontalScrollBar().value())/self.zoom*PPQ
        if not 0<=raw<self.project.end:return False
        a,b=self.bucket(raw);width=(b-a)/PPQ*self.zoom
        line=min((a,b),key=lambda t:abs(pos.x()-self.x_at(t)))
        base=min(2.5,width*.12)
        pitch=self.pitch_at(pos.y())
        row=[n for n in self.notes if n.pitch==pitch]
        crossing=any(n.start<line<n.end for n in row)
        left=any(n.start<line and n.end>=line for n in row)
        right=any(n.start<=line and n.end>line for n in row)
        empty_side=not (right if raw>=line else left)
        # Keep at least 76% of a narrow cell for note entry. Expand only into
        # genuinely empty space, never over a note body or a two-sided seam.
        limit=base if crossing or left and right or not empty_side else min(8,width*.12,max(base,(width-16)/2))
        return abs(pos.x()-self.x_at(line))<=limit

    def selected_notes(self):
        if not self.selected_ids:return []
        return [n for n in self.notes if n.id in self.selected_ids]

    def begin_marquee(self):
        if self.tool=='smart' and self.drag and self.drag[0]=='marquee' and self.press_pos is not None:
            self.gesture_moved=True;self.move_gesture(self.last_pos)

    def mousePressEvent(self,event):
        self.marquee_hold.stop()
        pos=event.position()
        if event.button()==Qt.MouseButton.MiddleButton:
            self.pan_state=(QPointF(pos),self.horizontalScrollBar().value(),self.verticalScrollBar().value());self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor);return
        if pos.y()<self.timeline_height:
            self.timeline_gesture.press(event);return
        if event.button() not in (Qt.MouseButton.LeftButton,Qt.MouseButton.RightButton):return
        self.edit_target='notes'
        self.edge_timer.stop()
        self.setFocus();pos=event.position();self.press_pos=QPointF(pos);self.last_pos=QPointF(pos);self.gesture_moved=False
        self.preview=None;self.previews={};self.drag=None;self.marquee=None;self.collapse_notes=None
        self.delete_click=False;self.structure_gesture=False;self.gap_click=False;self.right_press=event.button()==Qt.MouseButton.RightButton
        modifiers=event.modifiers();self.shift_pressed=bool(modifiers&Qt.KeyboardModifier.ShiftModifier)
        structure=next(((r,c) for r,c in self.structure_boxes if r.contains(pos)),None)
        if structure:
            self.lane.boxes=list(self.structure_boxes);self.lane.mousePressEvent(event)
            self.structure_gesture=True;self.right_press=False;self.refresh();return
        if self.right_press:
            if pos.x()<KEY_W or pos.y()<self.ruler_height:self.right_press=False;return
            if self.tool=='draw':return
            old=set(self.selected_ids) if modifiers&(Qt.KeyboardModifier.ControlModifier|Qt.KeyboardModifier.ShiftModifier) else set()
            anchor=QPointF((pos.x()-KEY_W+self.horizontalScrollBar().value())/self.zoom*PPQ,(pos.y()-self.ruler_height+self.verticalScrollBar().value())/self.row_height)
            self.drag=('marquee',anchor,old);return
        self.elementSelection.emit('notes')
        if pos.x()<KEY_W:
            if pos.y()>=self.ruler_height:
                pitch=self.pitch_at(pos.y());ids={n.id for n in self.notes if n.pitch==pitch}
                if modifiers&Qt.KeyboardModifier.ControlModifier:self.selected_ids.symmetric_difference_update(ids)
                elif self.shift_pressed:self.selected_ids.update(ids)
                else:self.selected_ids=ids
                self.audition.emit([pitch]);self.refresh_note_selection()
            return
        hit=self.note_hit(pos)
        if hit:
            rect,note=hit;self.selected_note=note.id
            linked=self.linked_notes(note.id);ids={n.id for n in linked}
            if modifiers&Qt.KeyboardModifier.ControlModifier:
                self.selected_ids.symmetric_difference_update(ids)
                if note.id not in self.selected_ids:self.selected_note=''
                self.refresh_note_selection();return
            if not modifiers and note.id in self.selected_ids and self.selected_ids-ids:self.collapse_notes=ids.copy()
            if note.id not in self.selected_ids:self.selected_ids=ids
            else:self.selected_ids.update(ids)
            self.remember_duration(note);self.noteSelected.emit(note.id)
            self.gesture_notes=copy.deepcopy(self.selected_notes())
            edge=min(6,rect.width()/3)
            mode='resize' if pos.x()>=rect.right()-edge else 'left' if pos.x()<=rect.left()+edge else 'move'
            anchor=copy.deepcopy(note);anchor.start=min(n.start for n in linked);anchor.duration=max(n.end for n in linked)-anchor.start
            self.drag=(mode,anchor,self.tick_at(pos.x()),self.pitch_at(pos.y()))
            self.gesture_deleted=set()
            self.delete_click=self.tool=='draw' and not modifiers
            if not self.delete_click:self.audition.emit([note.pitch])
            self.refresh_note_selection();return
        old=set(self.selected_ids) if modifiers&Qt.KeyboardModifier.ControlModifier else set()
        self.selected_note='';self.selected_ids=old;self.refresh_note_selection()
        if pos.y()<self.ruler_height:return
        self.gap_click=self.grid_gap(pos)
        if self.tool=='smart':
            anchor=QPointF((pos.x()-KEY_W+self.horizontalScrollBar().value())/self.zoom*PPQ,(pos.y()-self.ruler_height+self.verticalScrollBar().value())/self.row_height)
            self.drag=('marquee',anchor,old);self.marquee_hold.start();return
        if self.gap_click:return
        if self.cell_interior(pos):
            start=self.bucket(self.tick_at(pos.x()))[0]
            note=Note(start,min(self.note_duration(start),self.project.end-start),self.pitch_at(pos.y()),self.creation_velocity(start))
            self.preview=note;self.drag=('draw',copy.deepcopy(note));self.audition.emit([note.pitch]);self.refresh_notes()

    def mouseMoveEvent(self,event):
        pos=event.position();self.last_pos=QPointF(pos);self.shift_pressed=bool(event.modifiers()&Qt.KeyboardModifier.ShiftModifier)
        if self.pan_state:
            point,h,v=self.pan_state;self.pan_to(round(h+point.x()-pos.x()),round(v+point.y()-pos.y()));return
        if self.timeline_gesture.state or pos.y()<self.timeline_height and not self.drag:
            self.timeline_gesture.move(event);return
        if self.structure_gesture:self.lane.mouseMoveEvent(event);return
        if self.press_pos:
            distance=abs(pos.x()-self.press_pos.x()) if self.drag and self.drag[0] in ('left','resize') else (pos-self.press_pos).manhattanLength()
            if distance>=4:self.gesture_moved=True
        if not self.drag:
            structure=next((r for r,c in self.structure_boxes if r.contains(pos)),None)
            if structure:
                self.viewport().setCursor(Qt.CursorShape.SizeHorCursor if min(pos.x()-structure.left(),structure.right()-pos.x())<8 else Qt.CursorShape.OpenHandCursor);return
            hit=self.note_hit(pos)
            if hit:
                rect,_=hit;edge=min(6,rect.width()/3)
                self.viewport().setCursor(Qt.CursorShape.SizeHorCursor if min(pos.x()-rect.left(),rect.right()-pos.x())<=edge else Qt.CursorShape.OpenHandCursor)
            else:self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
            return
        if self.gesture_moved:
            self.move_gesture(pos)
            if self.drag[0] in ('move','left','resize','draw','marquee') and not self.edge_timer.isActive():self.edge_timer.start()

    def move_gesture(self,pos):
        if not self.drag:return
        if self.drag[0]=='marquee':
            if self.tool!='smart':return
            if self.marquee is None:self.elementSelection.emit('notes')
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)
            anchor=self.drag[1]
            origin=QPointF(self.x_at(anchor.x()),self.ruler_height+anchor.y()*self.row_height-self.verticalScrollBar().value())
            edge=QPointF(max(KEY_W,min(self.viewport().width(),pos.x())),max(self.ruler_height,min(self.viewport().height(),pos.y())))
            self.marquee=QRectF(origin,edge).normalized()
            left=self.tick_at(self.marquee.left()-4);right=self.tick_at(self.marquee.right())
            pitches=[pitch for pitch in self.pitches if self.y_at(pitch)+self.row_height>=self.marquee.top() and self.y_at(pitch)<=self.marquee.bottom()]
            notes=self.note_index().between(left,right,pitches)
            self.selected_ids=self.drag[2]|{n.id for n in notes if self.marquee.intersects(QRectF(self.x_at(n.start)+1,self.y_at(n.pitch)+2,max(3,n.duration/PPQ*self.zoom-2),self.row_height-4))}
            self.refresh_note_selection();return
        if self.drag[0]=='draw':
            original=self.drag[1];tick=max(0,min(self.project.end,self.snap_time(self.tick_at(pos.x()))))
            self.preview.start=min(original.start,tick)
            self.preview.duration=max(self.grid,max(original.start+self.grid,tick)-self.preview.start)
            self.preview.duration=min(self.preview.duration,self.project.end-self.preview.start)
            self.preview.pitch=original.pitch if self.shift_pressed else self.pitch_at(pos.y())
            self.refresh_notes();return
        if self.drag[0]=='timeline':self.timeline_move(self.tick_at(pos.x()));return
        if self.drag[0]=='select':
            bucket=self.bucket(self.tick_at(pos.x()));initial=self.drag[1]
            self.selection=merge_ranges(self.drag[2]+[[min(initial[0],bucket[0]),max(initial[1],bucket[1])]])
            self.selectionChanged.emit(self.selection);self.refresh_timeline();return
        mode,original,tick,pitch=self.drag;notes=self.gesture_notes
        if not notes:return
        groups=[[n] for n in notes]
        delta=self.snap_time(original.start+self.tick_at(pos.x())-tick)-original.start
        if mode=='move':
            delta=max(-min(n.start for n in notes),min(self.project.end-max(n.end for n in notes),delta))
            change=max(21-min(n.pitch for n in notes),min(108-max(n.pitch for n in notes),self.pitch_at(pos.y())-pitch))
        elif mode=='left':delta=max(-min(n.start for n in notes),min(min(g[-1].end-g[0].start for g in groups)-self.grid,self.snap_time(self.tick_at(pos.x()))-original.start))
        else:delta=max(self.grid-min(g[-1].end-g[0].start for g in groups),min(self.project.end-max(n.end for n in notes),self.snap_time(self.tick_at(pos.x()))-original.end))
        self.previews={};self.gesture_deleted=set()
        for group in groups:
            a=group[0].start+(delta if mode=='left' else 0);b=group[-1].end+(delta if mode=='resize' else 0)
            for i,old in enumerate(group):
                note=copy.deepcopy(old)
                if mode=='move':note.start+=delta;note.pitch+=change
                else:
                    left=a if i==0 else max(a,old.start);right=b if i==len(group)-1 else min(b,old.end)
                    if left>=right:self.gesture_deleted.add(note.id);continue
                    note.start=left;note.duration=right-left
                self.previews[note.id]=note
        self.preview=self.previews.get(original.id) or next(iter(self.previews.values()),None);self.refresh_notes()

    def mouseReleaseEvent(self,event):
        self.marquee_hold.stop()
        if event.button()==Qt.MouseButton.MiddleButton:
            if self.pan_state:
                point,h,v=self.pan_state;pos=event.position();self.pan_to(round(h+point.x()-pos.x()),round(v+point.y()-pos.y()))
            self.pan_state=None;self.viewport().unsetCursor();return
        if self.timeline_gesture.state:
            if event.button()==Qt.MouseButton.RightButton:self.context_handled=time.monotonic()
            self.timeline_gesture.release(event);return
        if event.button() not in (Qt.MouseButton.LeftButton,Qt.MouseButton.RightButton):return
        self.edge_timer.stop()
        self.auditionReleased.emit()
        if self.structure_gesture:
            self.lane.mouseReleaseEvent(event);self.structure_gesture=False;self.press_pos=None;self.refresh();return
        drag=self.drag;preview=self.preview;previews=list(self.previews.values())
        self.drag=None;self.preview=None;self.previews={};self.marquee=None;self.viewport().unsetCursor()
        if self.right_press:
            self.right_press=False;self.context_handled=time.monotonic();self.press_pos=None
            self.active_menu=self.note_menu(event.position().toPoint(),preserve=self.gesture_moved);self.active_menu.popup(event.globalPosition().toPoint());return
        if self.gap_click and not self.gesture_moved:self.place_cursor(event.position())
        self.gap_click=False
        if self.delete_click and drag and not self.gesture_moved:
            self.last_delete=(QPointF(event.position()),time.monotonic());self.delete_linked(drag[1].id);self.press_pos=None;self.refresh_notes();return
        if not self.gesture_moved and getattr(self,'collapse_notes',None):
            self.selected_ids=set(self.collapse_notes);self.selected_note=next(iter(self.selected_ids),'')
        if preview and drag:
            if drag[0]=='draw':
                self.last_created=(QPointF(event.position()),time.monotonic());self.noteAdded.emit(preview);self.remember_duration(preview)
            elif self.gesture_moved:
                changed=[n for n in previews if any(n.id==old.id and (n.start,n.duration,n.pitch)!=(old.start,old.duration,old.pitch) for old in self.gesture_notes)]
                if changed or getattr(self,'gesture_deleted',None):
                    if getattr(self,'gesture_deleted',None):self.notesBatch.emit(changed,list(self.gesture_deleted))
                    elif drag[0] in ('left','resize'):self.notesResized.emit(changed)
                    elif len(changed)==1:
                        self.noteMoved.emit(changed[0]);self.audition.emit([changed[0].pitch]);self.auditionReleased.emit()
                    else:self.notesBatch.emit(changed,[])
                    if changed:self.remember_duration(changed[0])
        self.press_pos=None;self.collapse_notes=None
        if preview:self.refresh_notes()
        else:self.refresh_note_selection()

    def mouseDoubleClickEvent(self,event):
        self.marquee_hold.stop()
        if event.button()!=Qt.MouseButton.LeftButton:return
        self.edge_timer.stop()
        self.drag=None;self.preview=None;self.previews={};self.marquee=None;pos=event.position()
        if self.role=='harmony' and any(r.contains(pos) for r,_ in self.structure_boxes):
            self.lane.hold_timer.stop();self.lane.drag=None;self.structure_gesture=False
            chord=self.project.chord_at(self.tick_at(pos.x()))
            if chord:self.chordRequested.emit(chord.id,self.tick_at(pos.x()))
            return
        if self.last_delete and time.monotonic()-self.last_delete[1]<QApplication.doubleClickInterval()/1000+.1 and (pos-self.last_delete[0]).manhattanLength()<8:return
        if pos.y()<self.timeline_height and pos.x()>=KEY_W:
            self.timeline_gesture.double_click(event);return
        if self.last_created:
            point,when=self.last_created
            if time.monotonic()-when<QApplication.doubleClickInterval()/1000+.1 and (pos-point).manhattanLength()<8:return
        hit=self.note_hit(pos)
        if hit:self.delete_linked(hit[1].id)
        elif self.cell_interior(pos):
            start=self.bucket(self.tick_at(pos.x()))[0]
            note=Note(start,min(self.note_duration(start),self.project.end-start),self.pitch_at(pos.y()),self.creation_velocity(start))
            self.noteAdded.emit(note);self.remember_duration(note)
            self.audition.emit([self.pitch_at(pos.y())])

    def selection_menu(self,menu,tick):
        notes=self.selected_notes()
        from lingfeng.ui.velocity_menu import populate_velocity_menu
        velocity=menu.addMenu(tr('修改力度'));menu.velocity_menu=velocity;velocity.setEnabled(bool(notes))
        populate_velocity_menu(velocity,self.velocity_role,lambda value:self.commandRequested.emit('velocity:'+str(value),tick))
        direct=menu.addAction(tr('复制所选音符'),lambda:self.commandRequested.emit('copy:direct',tick));direct.setEnabled(bool(notes));menu_shortcut(direct,self,'copy_selection')
        cut=menu.addAction(tr('剪切所选音符'),lambda:self.commandRequested.emit('cut',tick));cut.setEnabled(bool(notes));menu_shortcut(cut,self,'cut_selection')
        copies=menu.addMenu(tr('复制变换'));menu.copy_menu=copies;copies.setEnabled(bool(notes))
        for label,kind in [('复制逆行（时间反向）','retrograde'),('复制倒影（音高翻转）','inversion'),('复制逆行倒影','retrograde_inversion')]:
            a=copies.addAction(tr(label),lambda checked=False,k=kind:self.commandRequested.emit('copy:'+k,tick))
            if kind=='direct':menu_shortcut(a,self,'copy_selection')
            a.setEnabled(bool(notes) and (kind=='direct' or all((n.pitch-self.project.context_at(n.start).tonic)%12 in MODES[self.project.context_at(n.start).mode] for n in notes)))
        menu.addSeparator()
        for label,command,key in [('升高半音','chromatic:1','up'),('降低半音','chromatic:-1','down'),('调内上移一级','up','scale_up'),('调内下移一级','down','scale_down')]:
            a=menu.addAction(tr(label),lambda checked=False,c=command:self.commandRequested.emit(c,tick));a.setEnabled(bool(notes))
            menu_shortcut(a,self,key)
        for label,command,key,delta in [('上移八度','chromatic:12','octave_up',12),('下移八度','chromatic:-12','octave_down',-12)]:
            a=menu.addAction(tr(label),lambda checked=False,c=command:self.commandRequested.emit(c,tick));a.setData(key);menu_shortcut(a,self,key)
            a.setEnabled(bool(notes) and all(21<=n.pitch+delta<=108 for n in notes))
        menu.addSeparator()
        join=menu.addAction(tr('合并相邻音符'),lambda:self.commandRequested.emit('join',tick));join.setEnabled(can_join(notes))
        menu_shortcut(join,self,'merge')
        quantize=menu.addAction(tr('按当前格点量化'),lambda:self.commandRequested.emit('quantize',tick));quantize.setEnabled(bool(notes))
        split=menu.addAction(tr('二等分音符'),lambda:self.commandRequested.emit('split',tick));split.setEnabled(can_split(notes,self.grid))
        menu_shortcut(split,self,'split')
        properties=menu.addAction(tr('编辑音符…'),lambda:self.noteProperties.emit(notes[0].id));properties.setEnabled(len(notes)==1)
        menu.addSeparator();delete=menu.addAction(tr('删除所选音符'),lambda:self.notesBatch.emit([],list(self.selected_ids)));delete.setEnabled(bool(notes));menu.addSeparator()
        menu_shortcut(delete,self,'delete')
        paste=menu.addAction(tr('在此粘贴音符'),lambda:self.commandRequested.emit('paste',self.snap_time(tick)));paste.setEnabled(self.has_note_clipboard)
        paste=menu.addAction(tr('在定位线处粘贴音符'),lambda:self.commandRequested.emit('paste',self.position_tick()));paste.setEnabled(self.has_note_clipboard)
        menu_shortcut(paste,self,'paste_selection')
        # Keep submenu actions alive when PySide creates temporary wrappers.
        menu.action_refs=menu.actions();copies.action_refs=copies.actions()
        from lingfeng.ui.menu_layout import arrange_note_menu
        arrange_note_menu(menu)

    def jump_to_measure(self,bar,offset=0):
        if not 0<=bar<len(self.project.measures):return
        tick=self.project.starts[bar]+offset
        self.horizontalScrollBar().setValue(round(tick/PPQ*self.zoom))
        self.cursor_tick=tick;self.playheadChanged.emit(tick)
        self.measureActivated.emit(bar);self.navigationRequested.emit();self.refresh()

    def timeline_menu(self,pos,preserve=False,*,translate=tr):
        tr=translate
        tick=self.tick_at(pos.x());bar=self.project.measure_at(tick);menu=QMenu(self)
        starts=self.project.starts
        selected=copy.deepcopy(self.selection) if self.selection and (preserve or any(a<=tick<b for a,b in self.selection)) else [starts[bar:bar+2]]
        from lingfeng.music.timing import selected_measures
        bars=selected_measures(self.project,selected);selected=[starts[i:i+2] for i in bars]
        self.selection=selected;self.selectionChanged.emit(selected);self.refresh_timeline()
        menu.addAction(tr('设置所选小节拍号…'),lambda:self.markerEditRequested.emit(selected,'meter'))
        menu.addAction(tr('设置所选小节调号…'),lambda:self.markerEditRequested.emit(selected,'key'))
        sections=QMenu(tr('段落标识'),menu);menu.section_menu=sections
        menu.section_action=menu.addMenu(sections);menu.section_action.setParent(menu)
        from lingfeng.music.model import SECTIONS
        sections.addAction(tr('移除段落标识'),lambda:self.sectionRequested.emit(bars,''))
        for name in SECTIONS:sections.addAction(name,lambda checked=False,n=name:self.sectionRequested.emit(bars,n))
        jumps=QMenu(tr('跳转小节'),menu);menu.section_jump_menu=jumps
        menu.section_jump_action=menu.addMenu(jumps);menu.section_jump_action.setParent(menu)
        marked_sections=self.project.section_tick_ranges()
        for name,start,_ in marked_sections:
            index=bisect_right(starts,start)-1
            action=jumps.addAction(tr('{0} · 第 {1} 小节',name,index+1),lambda checked=False,i=index:self.jump_to_measure(i));action.setData(index)
        if not jumps.actions():jumps.addAction(tr('暂无段落标识')).setEnabled(False)
        jumps.action_refs=jumps.actions()
        section=next((range(bisect_right(starts,a)-1,bisect_right(starts,b-1)) for _,a,b in marked_sections if a<=tick<b),())
        section_ranges=[starts[i:i+2] for i in section]
        menu.section_selection_action=menu.addAction(
            tr('选中本小节所在段落的所有小节'),
            lambda:self.measureSelectionRequested.emit(section_ranges,'bars'))
        menu.section_selection_action.setEnabled(bool(section_ranges))
        choose=QMenu(tr('选中小节音符'),menu);menu.measure_selection_menu=choose
        menu.measure_selection_action=menu.addMenu(choose);menu.measure_selection_action.setParent(menu)
        for key,label in (
            ('all_notes','三个卷帘的音符'),('melody','旋律卷帘 1 的音符'),
            ('instrument','旋律卷帘 2 的音符'),('harmony','和弦卷帘的音符'),
            ('chords','起点在所选小节内的和弦'),
        ):
            action=choose.addAction(tr(label),lambda checked=False,k=key:self.measureSelectionRequested.emit(selected,k))
            action.setData(key)
        choose.action_refs=choose.actions()
        source=bars[0]
        for label,kind in [('将本小节调性应用至后续所有小节','key'),('将本小节拍号应用至后续所有小节','meter')]:
            a=menu.addAction(tr(label),lambda checked=False,k=kind,i=source:self.markerPropagationRequested.emit(i,k));a.setEnabled(len(bars)==1 and source<len(self.project.measures)-1)
        menu.addSeparator()
        for label,index in [('在此小节前插入…',bar),('在此小节后插入…',bar+1)]:
            a=menu.addAction(tr(label),lambda checked=False,i=index:self.insertMeasureRequested.emit(i));a.setEnabled(len(bars)==1)
        menu.addSeparator();delete=menu.addAction(tr('删除所选小节…'),lambda:self.deleteMeasuresRequested.emit(bars));delete.setEnabled(0<len(bars)<len(self.project.measures))
        return menu

    def note_menu(self,pos,preserve=False):
        self.edit_target='notes';self.elementSelection.emit('notes');hit=self.note_hit(pos)
        if not preserve and hit and hit[1].id not in self.selected_ids:self.selected_ids=self.expand_note_selection({hit[1].id});self.selected_note=hit[1].id
        self.refresh_note_selection();menu=QMenu(self);self.selection_menu(menu,self.tick_at(pos.x()));return menu

    def delete_linked(self,nid):
        ids=[n.id for n in self.linked_notes(nid)]
        if len(ids)>1:self.notesBatch.emit([],ids)
        else:self.noteDeleted.emit(nid)

    def contextMenuEvent(self,event):
        if self.right_press or self.timeline_gesture.state or time.monotonic()-self.context_handled<.5:return
        self.drag=None;self.preview=None;self.previews={};self.marquee=None
        if event.pos().x()<KEY_W:return
        if event.pos().y()<self.timeline_height:
            if event.pos().y()<self.bar_ruler_height:self.timeline_menu(event.pos()).exec(event.globalPos())
            return
        if self.role=='harmony' and any(r.contains(event.pos()) for r,_ in self.structure_boxes):self.lane.contextMenuEvent(event);return
        self.note_menu(event.pos()).exec(event.globalPos())

    def keyPressEvent(self,event):
        if event.key()==Qt.Key.Key_Escape:
            self.timeline_gesture.cancel();self.marquee_hold.stop();self.right_press=False;self.pan_state=None;self.gap_click=False
            self.edge_timer.stop()
            self.lane.hold_timer.stop();self.lane.edge_timer.stop();self.lane.drag=None;self.lane.preview=None;self.lane.previews={};self.lane.drag_originals=[];self.lane.collapse_click=None;self.lane.update();self.structure_gesture=False
            self.drag=None;self.preview=None;self.previews={};self.marquee=None;self.collapse_notes=None;self.selected_ids.clear();self.selected_note='';self.refresh();return
        from lingfeng.ui.keybindings import binding_owner
        if binding_owner(self) is not None:return super().keyPressEvent(event)
        if event.modifiers()&Qt.KeyboardModifier.AltModifier and event.key() in (Qt.Key.Key_Up,Qt.Key.Key_Down):
            self.commandRequested.emit('up' if event.key()==Qt.Key.Key_Up else 'down',self.cursor_tick);return
        if event.key() in (Qt.Key.Key_Delete,Qt.Key.Key_Backspace) and self.selected_ids:self.notesBatch.emit([],list(self.selected_ids))
        elif event.key() in (Qt.Key.Key_Delete,Qt.Key.Key_Backspace) and self.selected_note:self.noteDeleted.emit(self.selected_note)
        elif event.matches(QKeySequence.StandardKey.SelectAll):
            self.selected_ids={n.id for n in self.notes};self.refresh_note_selection()
        else:super().keyPressEvent(event)

    def wheelEvent(self,event):
        if not self.time_wheel(event,event.position().x()):
            super().wheelEvent(event);self.navigationRequested.emit()

    def time_wheel(self,event,x):
        if event.modifiers()&(Qt.KeyboardModifier.ControlModifier|Qt.KeyboardModifier.ShiftModifier):
            self.zoom_at(1.2**(event.angleDelta().y()/120),x);self.navigationRequested.emit();event.accept();return True
        if event.modifiers()&Qt.KeyboardModifier.AltModifier or event.angleDelta().x():
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value()-(event.angleDelta().x() or event.angleDelta().y()));self.navigationRequested.emit();event.accept();return True
        event.ignore();return False
