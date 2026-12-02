"""Percussion piano roll. The shared project camera maps source cycles into score time."""
from dataclasses import replace
from bisect import bisect_right
from math import ceil, floor
from time import monotonic

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal, QSignalBlocker
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractScrollArea, QFrame, QMenu, QToolTip

from lingfeng.music.drums import cycle_base_tick
from lingfeng.music.beat_groups import beat_line_ticks
from lingfeng.music.model import DrumHit, PPQ
from lingfeng.music.timing import grid_cell
from lingfeng.platform.i18n import tr, tr_en
from lingfeng.ui.piano_roll import KEY_W, PitchScrollBar
from lingfeng.ui.navigation import watch_scrollbar
from lingfeng.ui.theme import color, rhythm_block_colors


class DrumGrid(QAbstractScrollArea):
    viewChanged=Signal()
    selectionChanged=Signal()
    navigationRequested=Signal()
    gutter_width=155
    row_height=32

    def __init__(self,roll):
        super().__init__(roll)
        self.roll=roll
        self.camera=roll.owner.main_roll
        self.setVerticalScrollBar(PitchScrollBar(self))
        self.verticalScrollBar().wheel_speed=roll.owner.roll_wheel_speed
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setMouseTracking(True)
        self.selected=set()
        self.hits={}
        self.onsets=[];self.longest=0
        self.piece_onsets={}
        self.pitches=[]
        self.origin=0;self.cycle=1;self.speed=1;self.limit=0;self.block_bounds=(0,0)
        self.measure_starts=[]
        self.last_camera=None
        self.gesture=None;self.preview=[];self.marquee=None
        self.clipboard=[]
        self.context_handled=0
        self.horizontalScrollBar().valueChanged.connect(self.scroll_changed)
        self.navigationRequested.connect(lambda:roll.owner.cancel_follow(self))
        watch_scrollbar(self.horizontalScrollBar(),self.navigationRequested.emit)
        self.verticalScrollBar().valueChanged.connect(self.viewport().update)

    def set_pattern(self,block,pattern,hits):
        self.gesture=None;self.preview=[];self.marquee=None
        self.pitches=self.roll.pitches
        self.hits=hits
        self.onsets=sorted(hits)
        self.longest=max((h.duration for h in hits.values()),default=0)
        self.piece_onsets={}
        for tick,pitch in sorted(self.hits):self.piece_onsets.setdefault(pitch,[]).append(tick)
        self.selected.intersection_update(self.hits)
        project=self.roll.owner.project
        self.measure_starts=project.starts
        if block:
            bar=project.measure_at(block.start)
            self.bar_ticks=project.measures[bar].ticks
            self.beat=PPQ*4//pattern.denominator
            self.cycle=self.bar_ticks*pattern.bars
            self.speed=block.speed
            self.origin=float(cycle_base_tick(project,block,pattern))
            self.block_bounds=(block.start,block.end)
        else:
            self.origin=0;self.cycle=project.measures[0].ticks;self.speed=1;self.block_bounds=(0,0)
        self.limit=project.end
        self.sync_camera()

    def project_x(self,tick):
        return self.gutter_width+tick*self.camera.zoom/PPQ-self.horizontalScrollBar().value()

    def project_tick(self,x):
        return round((x-self.gutter_width+self.horizontalScrollBar().value())*PPQ/self.camera.zoom)

    def source_tick(self,absolute):
        return round((absolute-self.origin)*self.speed)%self.cycle

    def scroll_project(self,tick):
        self.horizontalScrollBar().setValue(floor(tick*self.camera.zoom/PPQ))

    def ensure_project(self,tick):
        if not self.tick_visible(tick):self.scroll_project(tick)

    def tick_visible(self,tick):
        return self.gutter_width<=self.project_x(tick)<self.viewport().width()-5

    def pan_to(self,horizontal):
        bar=self.horizontalScrollBar();before=bar.value();bar.setValue(horizontal)
        if before!=bar.value():self.navigationRequested.emit()

    def sync_camera(self):
        bar=self.horizontalScrollBar()
        shared=self.camera.horizontalScrollBar()
        camera=(self.camera.zoom,shared.value())
        width=max(1,self.viewport().width()-self.gutter_width)
        with QSignalBlocker(bar):
            bar.setPageStep(width)
            bar.setRange(0,
                         max(shared.maximum(),ceil(self.limit*self.camera.zoom/PPQ)-width))
            if self.last_camera!=camera:bar.setValue(shared.value())
        self.last_camera=camera
        self.verticalScrollBar().setRange(0,max(0,len(self.pitches)*self.row_height-self.viewport().height()))
        self.verticalScrollBar().setPageStep(self.viewport().height())
        self.viewport().update();self.viewChanged.emit()

    def scroll_changed(self,value):
        bar=self.camera.horizontalScrollBar()
        self.last_camera=self.camera.zoom,max(bar.minimum(),min(bar.maximum(),value))
        bar.setValue(value)
        self.viewport().update();self.viewChanged.emit()

    def zoom_at(self,factor,x=None):
        x=self.gutter_width+(self.viewport().width()-self.gutter_width)/2 if x is None else x
        tick=self.project_tick(x)
        self.camera.zoom_at(factor,x-self.gutter_width+KEY_W)
        self.sync_camera()
        self.horizontalScrollBar().setValue(round(tick*self.camera.zoom/PPQ-(x-self.gutter_width)))
        self.navigationRequested.emit()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'last_camera'):self.sync_camera()

    def pitch_at(self,y):
        row=floor((y+self.verticalScrollBar().value())/self.row_height)
        return self.pitches[row] if 0<=row<len(self.pitches) else None

    def row_y(self,pitch):
        return self.pitches.index(pitch)*self.row_height-self.verticalScrollBar().value()

    def set_row_height(self,value):
        top=self.verticalScrollBar().value()/self.row_height
        self.row_height=value
        self.sync_camera()
        self.verticalScrollBar().setValue(round(top*value))

    def grid_cell(self,tick):
        return grid_cell(self.measure_starts,tick,self.roll.step.currentData(),self.roll.step.bars)

    def source_x(self,tick,repeat=0):
        return self.project_x(self.origin+(repeat*self.cycle+tick)/self.speed)

    def visible_hits(self):
        left=self.project_tick(self.gutter_width-6)-self.longest
        end=self.project_tick(self.viewport().width())+1
        begin=bisect_right(self.onsets,(left,-1))
        for key in self.onsets[begin:bisect_right(self.onsets,(end,127))]:
            hit=self.hits[key]
            if self.project_x(hit.start+hit.duration)>=self.gutter_width-6:yield key,hit

    def hit_rect(self,hit):
        width=max(6,hit.duration*self.camera.zoom/PPQ)
        return QRectF(self.project_x(hit.start),self.row_y(hit.pitch)+6,width,self.row_height-12)

    def hit_at(self,pos):
        if pos.x()<self.gutter_width or not 0<=self.project_tick(pos.x())<self.limit:
            return None,None
        pitch=self.pitch_at(pos.y())
        tick=self.project_tick(pos.x())
        ticks=self.piece_onsets.get(pitch,[])
        left=bisect_right(ticks,self.project_tick(pos.x()-6)-self.longest-1)
        for tick in reversed(ticks[left:bisect_right(ticks,tick+1)]):
            key=tick,pitch;rect=self.hit_rect(self.hits[key])
            if rect.contains(pos):return key,rect
        return None,None

    def cell_at(self,pos):
        absolute=self.project_tick(pos.x())
        pitch=self.pitch_at(pos.y())
        if pos.x()<self.gutter_width or pitch is None or not 0<=absolute<self.limit:return None
        return self.grid_cell(absolute)[0],pitch

    def update_selection(self):
        self.viewport().update();self.selectionChanged.emit()

    def displayed_velocity(self,hit):
        lane=self.roll.velocity_lane
        if lane.preview_value is not None and (hit.start,hit.pitch) in lane.drag_keys:return lane.preview_value
        return hit.velocity

    def hit_label(self,hit):
        if self.roll.owner.drum_note_label=='off':return ''
        if self.roll.owner.drum_note_label=='velocity':return str(self.displayed_velocity(hit))
        return self.roll.kit_name(hit.pitch)

    def row_label(self,pitch):
        return self.roll.kit_label(pitch) if self.roll.owner.drum_show_pitch else self.roll.kit_name(pitch)

    def viewportEvent(self,event):
        if event.type()==QEvent.Type.ToolTip:
            key,_=self.hit_at(event.pos())
            if key:
                hit=self.hits[key]
                QToolTip.showText(event.globalPos(),f'{self.roll.kit_label(hit.pitch)} · {tr_en("力度")} {self.displayed_velocity(hit)}',self.viewport())
            else:QToolTip.hideText()
            event.accept();return True
        return super().viewportEvent(event)

    def paint_label(self,p,hit,rect,ink):
        label=self.hit_label(hit)
        if not label:return
        fm=p.fontMetrics()
        onsets=self.piece_onsets.get(hit.pitch,[])
        index=bisect_right(onsets,hit.start)
        next_tick=onsets[index] if index<len(onsets) else self.limit
        right=min(self.project_x(next_tick),self.viewport().width())-2
        inner=min(right,rect.right())-rect.left()-5
        gap=right-rect.right()-3
        outside=inner<fm.horizontalAdvance(label) and gap>inner
        x=rect.right()+3 if outside else rect.left()+3
        width=gap if outside else inner
        if width<fm.horizontalAdvance('…')+2:return
        p.setPen(color('#34465E') if outside else ink)
        p.drawText(QRectF(x,rect.top(),width,rect.height()),Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(label,Qt.TextElideMode.ElideRight,int(width)))

    def paintEvent(self,event):
        p=QPainter(self.viewport())
        width,height=self.viewport().width(),self.viewport().height()
        p.fillRect(self.viewport().rect(),color('#F8FAFC'))
        for row,pitch in enumerate(self.pitches):
            y=self.row_y(pitch)
            if y>=height or y+self.row_height<=0:continue
            if row%2:p.fillRect(QRectF(0,y,width,self.row_height),color('#EDF1F6'))
            p.setPen(color('#DAE2EB'));p.drawLine(0,int(y+self.row_height),width,int(y+self.row_height))
            p.setPen(color('#34465E'))
            label=self.row_label(pitch)
            p.drawText(QRectF(8,y,self.gutter_width-12,self.row_height),Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(label,Qt.TextElideMode.ElideRight,self.gutter_width-12))
        p.setClipRect(QRectF(self.gutter_width,0,max(0,width-self.gutter_width),height))
        start,end=self.block_bounds
        p.fillRect(QRectF(self.project_x(start),0,(end-start)*self.camera.zoom/PPQ,height),QColor(42,155,136,15))
        palettes={(sel,empty):rhythm_block_colors(sel,empty) for sel in (False,True) for empty in (False,True)}
        preview_keys={(h.start,h.pitch) for h in self.preview}
        step=self.roll.step.currentData()
        while step*self.camera.zoom/PPQ<4:step*=2
        first=max(0,bisect_right(self.measure_starts,self.project_tick(self.gutter_width))-1)
        last=min(len(self.measure_starts)-1,bisect_right(self.measure_starts,self.project_tick(width)))
        for i in range(first,last):
            start_tick,end_tick=self.measure_starts[i:i+2]
            if self.roll.step.bars:step=end_tick-start_tick
            for ticks,ink in ((range(start_tick+step,end_tick,step),'#E8EDF2'),
                              (beat_line_ticks(self.roll.owner.project,i,start_tick),'#C2CDD9')):
                p.setPen(color(ink))
                for tick in ticks:
                    x=self.project_x(tick);p.drawLine(QPointF(x,0),QPointF(x,height))
            x=self.project_x(start_tick);p.setPen(QPen(color('#9BACBF'),1.35))
            p.drawLine(QPointF(x,0),QPointF(x,height))
        for hit in [*(h for _,h in self.visible_hits()),*self.preview]:
            rect=self.hit_rect(hit)
            if rect.bottom()<0 or rect.top()>height:continue
            key=hit.start,hit.pitch
            selected=key in self.selected or key in preview_keys
            background,border,ink=palettes[selected,False]
            p.setPen(QPen(border,1));p.setBrush(background);p.drawRect(rect)
            p.fillRect(QRectF(rect.left()+1,rect.bottom()-3,max(1,(rect.width()-2)*self.displayed_velocity(hit)/127),2),ink)
            self.paint_label(p,hit,rect,ink)
        cell=self.roll.selection
        if cell and cell not in self.hits and cell[1] in self.pitches:
            x=self.project_x(cell[0]);edge=self.project_x(min(self.limit,cell[0]+step))
            p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(QPen(color('#247D6E'),1,Qt.PenStyle.DashLine))
            p.drawRect(QRectF(x,self.row_y(cell[1])+2,max(2,edge-x),self.row_height-4))
        if self.marquee:
            p.setPen(QPen(color('#247D6E'),1,Qt.PenStyle.DashLine));p.setBrush(QColor(70,166,144,40));p.drawRect(self.marquee)
        self.roll.paint_playhead(p,self.viewport())
        p.end()

    def mousePressEvent(self,event):
        pos=event.position();button=event.button();self.setFocus()
        if button==Qt.MouseButton.MiddleButton:
            self.gesture=('pan',QPointF(pos),self.horizontalScrollBar().value(),self.verticalScrollBar().value())
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor);return
        self.gesture=None;self.preview=[];self.marquee=None
        if not self.pitches:return
        pitch=self.pitch_at(pos.y())
        if pos.x()<self.gutter_width:
            if button==Qt.MouseButton.LeftButton and pitch is not None:
                self.selected={key for key in self.hits if key[1]==pitch}
                self.roll.audition_pitch(pitch);self.update_selection()
            return
        additive=bool(event.modifiers()&(Qt.KeyboardModifier.ControlModifier|Qt.KeyboardModifier.ShiftModifier))
        draw=self.roll.tool.currentData()=='draw'
        key,rect=self.hit_at(pos)
        cell=key or self.cell_at(pos)
        if cell is None:return
        self.roll.select_cell(cell)
        if button==Qt.MouseButton.LeftButton and key:
            if additive:self.selected.symmetric_difference_update({key})
            elif key not in self.selected:self.selected={key}
            self.roll.audition_pitch(key[1])
            edge=min(4,rect.width()/4)
            mode='resize' if pos.x()>=rect.right()-edge else 'left' if pos.x()<=rect.left()+edge else 'move'
            self.gesture=(mode,QPointF(pos),key,draw and not additive)
        elif button==Qt.MouseButton.LeftButton and draw and not additive:
            self.selected.clear()
            self.gesture=('draw',QPointF(pos),cell)
            self.roll.audition_pitch(cell[1])
        elif button==Qt.MouseButton.RightButton:
            self.gesture=('marquee',QPointF(pos),set(self.selected) if additive else set())
            if key and key not in self.selected:self.selected={key}
        elif button==Qt.MouseButton.LeftButton:
            self.gesture=('marquee',QPointF(pos),set(self.selected) if additive else set())
            if not additive:self.selected.clear()
        self.update_selection()

    def mouseMoveEvent(self,event):
        if not self.gesture:
            key,rect=self.hit_at(event.position())
            near_edge=key and min(abs(event.position().x()-rect.left()),abs(event.position().x()-rect.right()))<=min(4,rect.width()/4)
            self.viewport().setCursor(Qt.CursorShape.SizeHorCursor if near_edge else Qt.CursorShape.ArrowCursor)
            return
        mode,origin,*args=self.gesture
        pos=event.position();delta=pos-origin
        if mode=='pan':
            self.pan_to(args[0]-round(delta.x()))
            self.verticalScrollBar().setValue(args[1]-round(delta.y()));return
        if delta.manhattanLength()<4:
            self.preview=[];self.marquee=None;self.viewport().update();return
        if mode=='marquee':
            self.marquee=QRectF(origin,pos).normalized()
            self.selected=args[0]|{key for key,h in self.visible_hits() if self.marquee.intersects(self.hit_rect(h))}
        else:
            step=self.roll.step.currentData()
            dt=round(delta.x()*PPQ/self.camera.zoom/step)*step
            if self.roll.step.bars:
                left,right=self.grid_cell(args[0][0]);step=right-left
                target=left+round(delta.x()*PPQ/self.camera.zoom)
                a,b=self.grid_cell(max(0,min(self.limit-1,target)))
                dt=(a if target-a<b-target else b)-left
            if mode=='draw':
                tick,pitch=args[0]
                self.preview=[DrumHit(tick,pitch,self.roll.velocity.value(),max(1,min(self.limit-tick,dt+step)))]
            elif self.selected:
                notes=[self.hits[k] for k in self.selected]
                if mode=='resize':
                    self.preview=[replace(h,duration=max(1,min(self.limit-h.start,h.duration+dt))) for h in notes]
                elif mode=='left':
                    dt=max(-min(h.start for h in notes),min(min(h.duration-1 for h in notes),dt))
                    self.preview=[replace(h,start=h.start+dt,duration=h.duration-dt) for h in notes]
                else:
                    dt=max(-min(h.start for h in notes),min(self.limit-1-max(h.start for h in notes),dt))
                    dy=round(delta.y()/self.row_height)
                    rows=[self.pitches.index(h.pitch) for h in notes]
                    dy=max(-min(rows),min(len(self.pitches)-1-max(rows),dy))
                    self.preview=[replace(h,start=h.start+dt,pitch=self.pitches[r+dy]) for h,r in zip(notes,rows)]
        self.update_selection()

    def mouseReleaseEvent(self,event):
        if not self.gesture:return
        mode,origin,*args=self.gesture
        self.mouseMoveEvent(event)
        moved=(event.position()-origin).manhattanLength()>=4
        edits=list(self.preview)
        self.gesture=None;self.preview=[];self.marquee=None;self.viewport().unsetCursor()
        if event.button()==Qt.MouseButton.RightButton:
            self.context_handled=monotonic()
            self.popup_hit_menu(event.position().toPoint(),event.globalPosition().toPoint(),preserve=moved)
            self.update_selection();return
        if mode=='draw' or (mode in ('move','resize','left') and not moved and args[1]):
            if not moved:self.roll.write_hits('toggle',args[0])
            elif edits:self.roll.change_hits(set(),edits)
        elif moved and mode in ('move','resize','left') and edits:
            self.roll.change_hits(self.selected,edits)
        self.update_selection()

    def mouseDoubleClickEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton:return
        self.gesture=None
        key,_=self.hit_at(event.position())
        cell=key or self.cell_at(event.position())
        if cell and self.roll.tool.currentData()=='smart':
            self.roll.select_cell(cell);self.roll.write_hits('toggle',cell)

    def wheelEvent(self,event):
        if not self.time_wheel(event,event.position().x()):super().wheelEvent(event)

    def time_wheel(self,event,x):
        delta=event.angleDelta()
        if event.modifiers()&(Qt.KeyboardModifier.ControlModifier|Qt.KeyboardModifier.ShiftModifier):
            self.zoom_at(1.2**(delta.y()/120),x)
        elif event.modifiers()&Qt.KeyboardModifier.AltModifier or delta.x():
            self.pan_to(self.horizontalScrollBar().value()-(delta.x() or delta.y()))
        else:
            event.ignore();return False
        event.accept();return True

    def select_all(self):
        self.selected=set(self.hits);self.update_selection()

    def copy_hits(self,cut=False):
        if not self.selected:return
        origin=min(t for t,p in self.selected)
        self.clipboard=[replace(self.hits[k],start=k[0]-origin) for k in sorted(self.selected)]
        if cut:self.roll.remove_hit()

    def paste_hits(self,tick=None):
        if tick is None:tick=self.roll.selection[0] if self.roll.selection else self.camera.position_tick()
        self.roll.change_hits(set(),[replace(h,start=tick+h.start) for h in self.clipboard if 0<=tick+h.start<self.limit])

    def move_hits(self,direction):
        if not self.selected:return
        delta=self.roll.step.currentData()*direction
        if self.roll.step.bars:
            tick=min(t for t,p in self.selected)
            delta=(self.grid_cell(tick)[1] if direction>0 else self.grid_cell(max(0,tick-1))[0])-tick
        if self.selected and all(0<=t+delta<self.limit for t,p in self.selected):
            self.roll.change_hits(self.selected,[replace(self.hits[k],start=k[0]+delta) for k in sorted(self.selected)])

    def move_pieces(self,rows):
        hits=[self.hits[key] for key in sorted(self.selected)]
        indices=[self.pitches.index(h.pitch)+rows for h in hits]
        if all(0<=i<len(self.pitches) for i in indices):
            self.roll.change_hits(self.selected,[replace(h,pitch=self.pitches[i]) for h,i in zip(hits,indices)])

    def hit_menu(self,pos,preserve=False):
        from lingfeng.ui.keybindings import menu_shortcut
        from lingfeng.ui.velocity_menu import populate_velocity_menu
        key,_=self.hit_at(pos)
        cell=key or self.cell_at(pos)
        if cell is None:return None
        self.roll.select_cell(cell)
        if not preserve and key and key not in self.selected:self.selected={key};self.update_selection()
        menu=QMenu(self)
        def action(label,callback,enabled,command=None):
            item=menu.addAction(tr(label),callback);item.setEnabled(enabled)
            if command:menu_shortcut(item,self,command)
        selected=bool(self.selected)
        velocity=menu.addMenu(tr('修改力度'));menu.velocity_menu=velocity;velocity.setEnabled(selected)
        populate_velocity_menu(velocity,'drums',self.roll.change_velocity)
        for label,cmd,slot in [('复制所选音符','copy_selection',self.copy_hits),
                               ('剪切所选音符','cut_selection',lambda:self.copy_hits(True)),
                               ('删除所选音符','delete',self.roll.remove_hit)]:
            action(label,slot,selected,cmd)
        action('向左移动一个格点',lambda:self.move_hits(-1),selected)
        action('向右移动一个格点',lambda:self.move_hits(1),selected)
        menu.addSeparator()
        action('在此粘贴音符',lambda:self.paste_hits(cell[0]),bool(self.clipboard),'paste_selection')
        action('在定位线处粘贴音符',lambda:self.paste_hits(self.camera.position_tick()),bool(self.clipboard))
        action('全选',self.select_all,bool(self.hits),'select_all')
        menu.action_refs=menu.actions()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        return menu

    def popup_hit_menu(self,pos,global_pos,preserve=False):
        menu=self.hit_menu(pos,preserve)
        if menu:
            self.active_menu=menu
            menu.popup(global_pos)

    def contextMenuEvent(self,event):
        if self.gesture or monotonic()-self.context_handled<.5:return
        self.popup_hit_menu(event.pos(),event.globalPos())

    def keyPressEvent(self,event):
        key=event.key()
        if key in (Qt.Key.Key_Insert,Qt.Key.Key_Return,Qt.Key.Key_Enter):
            self.roll.toggle_hit();return
        if key not in (Qt.Key.Key_Left,Qt.Key.Key_Right,Qt.Key.Key_Up,Qt.Key.Key_Down) or not self.pitches:
            return super().keyPressEvent(event)
        if self.selected:
            if key in (Qt.Key.Key_Left,Qt.Key.Key_Right):self.move_hits(-1 if key==Qt.Key.Key_Left else 1)
            else:self.move_pieces(-1 if key==Qt.Key.Key_Up else 1)
            return
        tick,pitch=self.roll.selection or (0,self.pitches[0])
        row=self.pitches.index(pitch)
        if key==Qt.Key.Key_Left:tick=self.grid_cell(max(0,tick-1))[0]
        if key==Qt.Key.Key_Right:tick=min(self.limit-1,self.grid_cell(tick)[1])
        if key==Qt.Key.Key_Up:row=max(0,row-1)
        if key==Qt.Key.Key_Down:row=min(len(self.pitches)-1,row+1)
        cell=tick,self.pitches[row]
        self.roll.select_cell(cell);self.selected={cell} if cell in self.hits else set()
        self.ensure_project(tick)
        y=self.row_y(cell[1])
        if y<0 or y+self.row_height>self.viewport().height():self.verticalScrollBar().setValue(row*self.row_height)
        self.update_selection()
