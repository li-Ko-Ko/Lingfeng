"""Drum arrangement blocks on the shared chord/drum time axis."""
from dataclasses import replace
from bisect import bisect_right
from time import monotonic

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QSignalBlocker, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QApplication, QMenu, QWidget
from lingfeng.ui.workspace_tabs import WorkspaceTabBar
from lingfeng.ui.block_click import BlockClickAudition

from lingfeng.music.drums import (DrumBlock, apply_drum_pattern, arrangement_blocks, can_merge_block_fills, has_drawn_performance, pattern_for_block, pattern_groups,
                                 merge_drum_blocks, move_drum_block, phase_at_block, resize_drum_block, slice_drum_block, with_block_pattern)
from lingfeng.ui.drum_names import source_name, preset_name
from lingfeng.ui.drum_thumbnail import DrumThumbnails, Thumbnail, paint_thumbnail
from lingfeng.music.drum_clipboard import DrumClipboard
from lingfeng.music.model import uid, PPQ
from lingfeng.music.meter import region_at
from lingfeng.music.beat_groups import beat_line_ticks
from lingfeng.music.timing import grid_bucket, snap_time
from lingfeng.platform.i18n import tr
from lingfeng.ui.piano_roll import ChordLane, KEY_W
from lingfeng.ui.keybindings import menu_shortcut
from lingfeng.ui.theme import color, rhythm_block_colors


class ArrangementLane(ChordLane):
    def __init__(self, editor, owner):
        super().__init__(editor)
        self.owner=owner
        self.show_chords=True;self.show_drums=False
        self.active_track='chords'
        self.structure=False
        self.drums=DrumLane(self,owner)
        self.drums.hide()
        self.tabs=WorkspaceTabBar(self,stacked=True)
        self.tabs.setFixedWidth(KEY_W)
        self.tabs.setAccessibleName(tr('和弦／节奏轨'))
        for label in ('和弦','节奏'):
            self.tabs.addTab(tr(label))
        self.tabs.currentChanged.connect(self.show_track)
        self.chord_height=max(self.chord_height,self.minimum_tab_height())
        self.update_height()

    def minimum_tab_height(self):
        return self.tabs.sizeHint().height()+self.height_grip.height()

    def set_chord_height(self,height):
        super().set_chord_height(max(height,self.minimum_tab_height()))

    def show_track(self,index):
        self.owner.choose_arrangement_track('drums' if index else 'chords')
        (self.drums if index else self).setFocus()

    def set_tracks(self,chords,drums):
        self.show_chords,self.show_drums=bool(chords),bool(drums)
        active=self.active_track
        if not chords:active='drums' if drums else None
        elif not drums or active is None:active='chords'
        self.set_active_track(active)
        self.drums.setVisible(drums)
        self.update_height()

    def set_active_track(self,kind):
        self.active_track=kind
        with QSignalBlocker(self.tabs):self.tabs.setCurrentIndex(1 if kind=='drums' else 0)

    def mousePressEvent(self,event):
        self.owner.notify_arrangement_track('chords')
        super().mousePressEvent(event)

    def total_height(self):
        chord=super().total_height() if self.show_chords else 0
        return chord+(self.chord_height if self.show_drums else 0)

    def card_height(self):
        return self.chord_height

    def update_height(self):
        super().update_height()
        self.velocity_lane.setVisible(self.show_chords and self.velocity_visible)
        self.layout_tracks()

    def layout_tracks(self):
        drum_top=super().total_height() if self.show_chords else 0
        self.drums.setGeometry(0,drum_top,self.width(),self.chord_height)
        # Paint through the transparent resize handle so both tabs share the full gutter.
        self.tabs.setGeometry(0,0,KEY_W,self.total_height() if self.show_chords and self.show_drums else self.chord_height)
        self.tabs.raise_();self.height_grip.raise_()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.layout_tracks()

    def showEvent(self,event):
        super().showEvent(event)
        self.set_chord_height(self.chord_height)
        self.layout_tracks()

    def paintEvent(self,event):
        if self.show_chords:super().paintEvent(event)


class DrumLane(QWidget):
    blockActivated=Signal(str)

    def __init__(self,lane,owner,history_source='drums',preview_transport=None,grid_control=None):
        super().__init__(lane)
        self.lane=lane
        self.owner=owner
        owner.thumbnailPiecesChanged.connect(self.update)
        self.history_source=history_source
        self.translate=tr
        self.preview_transport=preview_transport
        self.grid_control=grid_control
        self.navigation_view=None
        if grid_control is not None:grid_control.currentIndexChanged.connect(lambda _:self.update())
        self.selection_lane=self if history_source=='drums' else owner.drum_lane
        if self.selection_lane is self:
            self._selected=set()
            self._clipboard=DrumClipboard([])
            self._cursor=0
            self._anchor=None
        self.drag=None
        self.preview=[]
        self.arranged_project=None
        self.arranged_source=None
        self.pan=None
        self.marquee=None
        self.press_pos=None
        self.click_audition=BlockClickAudition(self,self.audition_click)
        self.context_handled=0
        self.scroller=QTimer(self)
        self.scroller.setInterval(30)
        self.scroller.timeout.connect(self.scroll_drag)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(self.translate('节奏轨'))

    @property
    def project(self):return self.owner.project

    def audition_blocks(self,blocks):
        project=self.project
        transport=self.owner.transport
        if self.preview_transport is not None:
            transport=self.preview_transport
            try:
                transport.configure(project.audio)
                transport.set_volumes(dict(project.volumes,drums=project.drum_volume))
            except (RuntimeError,OSError) as exc:
                self.owner.status_message(str(exc));return
        transport.audition_drum_blocks(project,blocks)

    def audition_click(self,block_id,held):
        block=self.block(block_id) if block_id in self.selected else None
        if block and (block.hits!=[] or block.fill or block.local_hits):self.audition_blocks([block])

    @property
    def selected(self):return self.selection_lane._selected
    @selected.setter
    def selected(self,ids):
        self.selection_lane._selected=ids
        self.selection_lane.update()
        if getattr(self.owner,'workspace_ready',False):
            for roll in self.owner.editing_rolls():
                peer=getattr(roll,'drum_lane',None)
                if peer is not None and peer.isVisible():peer.update()
        floating=getattr(getattr(self.owner,'drum_window',None),'arrangement',None)
        if floating is not None:floating.lane.update()

    @property
    def anchor(self):return self.selection_lane._anchor
    @anchor.setter
    def anchor(self,value):self.selection_lane._anchor=value

    @property
    def cursor(self):return self.selection_lane._cursor
    @cursor.setter
    def cursor(self,value):self.selection_lane._cursor=value

    @property
    def clipboard(self):return self.selection_lane._clipboard
    @clipboard.setter
    def clipboard(self,value):self.selection_lane._clipboard=value

    def arrangement(self):
        project=self.project
        if project is not self.arranged_project or self.arranged_source is not project.drum_blocks:
            self.rows=list(arrangement_blocks(project))
            self.by_id={b.id:b for b in self.rows}
            self.row_starts=[b.start for b in self.rows]
            self.arranged_project=project;self.arranged_source=project.drum_blocks
        return self.rows

    def thumbnails(self):
        lane=self.selection_lane
        cached=getattr(lane,'thumbnail_cache',None)
        if cached is None or not cached.matches(self.project):
            lane.thumbnail_cache=DrumThumbnails(self.project)
        return lane.thumbnail_cache

    def preview_data(self):
        old=getattr(self,'preview_thumbnails',{}) if getattr(self,'preview_project',None) is self.project else {}
        current={}
        for block in self.preview:
            item=old.get(block.id)
            current[block.id]=item if item and item[0]==block else (block,Thumbnail.from_block(self.project,block))
        self.preview_thumbnails=current
        self.preview_project=self.project
        return {key:item[1] for key,item in current.items()}

    def block(self,block_id):
        self.arrangement()
        return self.by_id.get(block_id)

    def selected_blocks(self):
        self.arrangement()
        return sorted((self.by_id[i] for i in self.selected if i in self.by_id),key=lambda b:b.start)

    def rect_for(self,block):
        x=self.lane.x_at(block.start);end=self.lane.x_at(block.start+block.duration)
        inset=min(2,(end-x)/4)
        return QRectF(x+inset,5,max(1,end-x-2*inset),self.height()-10)

    def block_at(self,pos):
        rows=self.arrangement()
        if not rows or pos.x()<KEY_W:return None
        i=max(0,bisect_right(self.row_starts,self.lane.tick_at(pos.x()))-1)
        return rows[i] if self.rect_for(rows[i]).contains(pos) else None

    def paintEvent(self,event):
        painter=QPainter(self)
        painter.fillRect(self.rect(),color('#FAFBFD'))
        painter.setClipRect(KEY_W,0,self.width()-KEY_W,self.height())
        left,right=self.lane.tick_at(KEY_W),self.lane.tick_at(self.width())
        for tick in self.lane.editor.visible_grid_points(left,right,*self.grid_settings()):
            x=self.lane.x_at(tick)
            painter.setPen(color('#E4E9EF'))
            painter.drawLine(QPointF(x,0),QPointF(x,self.height()))
        starts=self.project.starts
        painter.setPen(color('#C2CDD9'))
        for bar in range(self.project.measure_at(left),self.project.measure_at(right)+1):
            for tick in beat_line_ticks(self.project,bar,starts[bar]):
                x=self.lane.x_at(tick)
                painter.drawLine(QPointF(x,0),QPointF(x,self.height()))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        previews={b.id:b for b in self.preview}
        rows=self.arrangement()
        first=max(0,bisect_right(self.row_starts,left)-1)
        visible=[b for b in rows[first:bisect_right(self.row_starts,right)] if b.id not in previews]
        atlas=self.thumbnails()
        preview_data=self.preview_data()
        pitches=atlas.visible_pitches(getattr(self.owner,'thumbnail_hidden_pitches',()),preview_data)
        for block in [*visible,*self.preview]:
            rect=self.rect_for(block)
            if rect.right()<KEY_W or rect.left()>self.width():continue
            active=block.id in self.selected
            blank=not block.pattern and block.hits==[] and not block.fill and not block.local_hits
            fill,border,ink=rhythm_block_colors(active,blank)
            painter.setBrush(fill)
            painter.setPen(QPen(border,2 if active else 1))
            painter.drawRect(rect)
            data=preview_data.get(block.id) or atlas.blocks.get(block.id)
            if data:
                paint_thumbnail(painter,rect,data,pitches,self.lane.x_at,left,right,active)
        if self.lane.editor.anchor_tick is not None:
            x=self.lane.x_at(self.lane.editor.anchor_tick)
            painter.setPen(QPen(color('#426BAA'),1.5,Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(x,0),QPointF(x,self.height()))
        self.paint_playhead(painter)
        if self.marquee is not None:
            painter.setPen(QPen(rhythm_block_colors(True,False)[1],1,Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.marquee)

    def paint_playhead(self,painter):
        x=self.lane.x_at(self.lane.editor.visual_tick())
        painter.setPen(QPen(color('#D15F49'),1.5))
        painter.drawLine(QPointF(x,0),QPointF(x,self.height()))

    def tick_at(self,pos):
        return max(0,min(self.project.end-1,self.lane.tick_at(pos.x())))

    def grid_settings(self):
        if self.grid_control is not None:return self.grid_control.currentData(),self.grid_control.bars
        return self.lane.editor.grid,self.lane.editor.grid_bars

    def bucket(self,tick):
        return grid_bucket(self.project,tick,*self.grid_settings())

    def add(self,tick,pattern='auto',length='auto'):
        start=self.bucket(tick)[0]
        project=self.project
        bar=project.measure_at(start)
        if length=='auto':
            rows=self.arrangement()
            i=max(0,bisect_right(self.row_starts,start)-1)
            end=min(rows[i].end,project.starts[bar+1])
        else:
            unit,count=length.split(':')
            beat=PPQ*4//project.measures[bar].denominator
            end=start+(beat if unit=='beats' else project.measures[bar].ticks)*int(count)
            end=min(end,region_at(project,start)[1])
        block=DrumBlock(start,end-start,'',hits=[])
        if pattern=='auto':
            measure=project.measures[bar]
            pattern='ssd_money_beat' if (measure.numerator,measure.denominator)==(4,4) else None
        if pattern:block=apply_drum_pattern(project,block,pattern)
        if self.owner.mutate(tr('添加节奏块'),lambda project:project.put_drum_block(block),source=self.history_source):
            self.selected={block.id}
            self.blockActivated.emit(block.id)
            self.update()
            return block.id

    def assign(self,pattern):
        blocks=self.selected_blocks()
        if not blocks:return
        updates=[apply_drum_pattern(self.project,b,pattern) for b in blocks]
        if updates==blocks:return
        def apply(project):
            for b in updates:project.put_drum_block(b)
        self.owner.mutate(tr('应用鼓型'),apply,source=self.history_source)

    def next_block(self):
        self.click_audition.cancel()
        blocks=self.selected_blocks()
        if not blocks:return
        rows=self.arrangement()
        i=bisect_right(self.row_starts,blocks[-1].start)%len(rows)
        target=rows[i]
        self.selected={target.id};self.anchor=target.id
        self.lane.editor.ensure_tick(target.start)
        self.blockActivated.emit(target.id)
        self.update()

    def remove(self):
        ids={b.id for b in self.project.drum_blocks if b.id in self.selected}
        active=self.block(self.owner.drum_window.block_id) if self.history_source=='drum_roll' else None
        if ids and self.owner.mutate(tr('删除节奏块'),lambda p:setattr(p,'drum_blocks',[b for b in p.drum_blocks if b.id not in ids]),source=self.history_source):
            self.selected=set()
            if active is not None and active.id in ids:
                replacement=next(b for b in self.arrangement() if b.start<=active.start<b.end)
                self.blockActivated.emit(replacement.id)
            self.update()

    def paste(self,tick):
        if not self.clipboard.entries or not 0<=tick<self.project.end:return
        ids=set()
        def apply(project):
            ids.update(self.clipboard.paste(project,tick,packed=True))
        if self.owner.mutate(tr('粘贴节奏块'),apply,source=self.history_source):
            self.selected=ids
            if len(ids)==1:self.blockActivated.emit(next(iter(ids)))
            self.update()

    def command(self,command):
        if command=='delete':self.remove()
        elif command in ('copy_selection','cut_selection'):
            blocks=self.selected_blocks()
            if not blocks:return
            clip=DrumClipboard.capture(self.project,blocks)
            if command=='cut_selection':
                changed=[b for b in blocks if b.pattern or b.hits!=[] or b.fill or b.local_hits]
                if not changed:return
                def cut(project):
                    for b in changed:project.put_drum_block(replace(with_block_pattern(b,''),fill=None))
                if not self.owner.mutate(tr('剪切节奏块'),cut,source=self.history_source):return
            self.clipboard=clip
        elif command=='paste_selection':self.paste(self.lane.editor.position_tick())
        elif command=='split':self.bisect_selected()
        elif command=='merge':self.merge()
        elif command=='select_all':
            self.selected={b.id for b in self.arrangement()}
            self.update()
        elif command=='edit_chord' and len(self.selected)==1:self.owner.edit_drum_block(next(iter(self.selected)),self)
        elif command in ('left','right'):
            blocks=self.selected_blocks()
            if blocks:
                a,b=self.bucket(blocks[0].start)
                self.commit_drag(self.translated(blocks,(b-a)*(1 if command=='right' else -1)))

    def bisect_selected(self):
        blocks=self.selected_blocks()
        if not blocks or any(b.duration<2 for b in blocks):return
        halves=[]
        for block in blocks:
            length=block.duration//2
            center=block.start+length
            halves.extend([slice_drum_block(self.project,block,block.start,center),
                           replace(slice_drum_block(self.project,block,center,block.end),id=uid())])
        def apply(project):
            for block in halves:project.put_drum_block(block)
        if self.owner.mutate(tr('二等分节奏块'),apply,source=self.history_source):
            self.selected={b.id for b in halves};self.update()

    def can_merge(self):
        blocks=sorted(self.selected_blocks(),key=lambda b:b.start)
        if len(blocks)<2:return False
        first=blocks[0]
        pattern=pattern_for_block(self.project,first)
        limit=region_at(self.project,first.start)[1]
        if blocks[-1].end>limit or any(a.end!=b.start for a,b in zip(blocks,blocks[1:])):return False
        if not can_merge_block_fills(self.project,blocks):return False
        for block in blocks[1:]:
            if block.speed!=first.speed:return False
            if block.last_pattern_edit!=first.last_pattern_edit:return False
            if phase_at_block(self.project,first,block.start)!=phase_at_block(self.project,block,block.start):return False
            if (block.pattern,block.hits,block.bars)==(first.pattern,first.hits,first.bars):continue
            other=pattern_for_block(self.project,block)
            if not pattern.hits or (pattern.bars,pattern.hits)!=(other.bars,other.hits):return False
        return True

    def merge(self):
        if not self.can_merge():return
        blocks=sorted(self.selected_blocks(),key=lambda b:b.start)
        block=merge_drum_blocks(self.project,blocks)
        if self.owner.mutate(tr('合并节奏块'),lambda project:project.put_drum_block(block),source=self.history_source):
            self.selected={block.id};self.blockActivated.emit(block.id);self.update()

    def translated(self,blocks,delta,drop=None):
        if not blocks:return []
        lo,hi,meter=region_at(self.project,blocks[0].start)
        if any(not lo<=b.start<b.end<=hi for b in blocks):return []
        if drop is not None and 0<=drop<self.project.end:
            lo,hi,target_meter=region_at(self.project,drop)
            if target_meter!=meter:return []
        if max(b.end for b in blocks)-min(b.start for b in blocks)>hi-lo:return []
        delta=max(lo-min(b.start for b in blocks),min(delta,hi-max(b.end for b in blocks)))
        return [move_drum_block(self.project,b,b.start+delta) for b in blocks]

    def commit_drag(self,blocks):
        if not any(b!=self.block(b.id) for b in blocks):return
        ids={b.id for b in blocks}
        if len(blocks)==1:self.blockActivated.emit(blocks[0].id)
        def apply(project):
            project.drum_blocks=[b for b in project.drum_blocks if b.id not in ids]
            for block in blocks:project.put_drum_block(block)
        self.owner.mutate(tr('调整节奏块'),apply,source=self.history_source)

    def mousePressEvent(self,event):
        self.click_audition.cancel()
        if event.button()==Qt.MouseButton.MiddleButton:
            camera=self.navigation_view or self.lane.editor
            self.pan=event.position().x(),camera.horizontalScrollBar().value()
            self.setCursor(Qt.CursorShape.ClosedHandCursor);return
        if event.button() not in (Qt.MouseButton.LeftButton,Qt.MouseButton.RightButton):return
        self.setFocus()
        pos=event.position()
        if pos.x()<KEY_W:return
        if self.history_source=='drum_roll' and not self.lane.ruler.inside_project(pos.x()):return
        self.owner.select_element('drums')
        if self.history_source=='drums':self.owner.notify_arrangement_track('drums')
        self.press_pos=QPointF(pos)
        self.press_tick=self.lane.tick_at(pos.x())
        self.last_pos=QPointF(pos)
        self.moved=False
        self.before=set(self.selected)
        self.click_selection=None
        self.marquee=None
        self.right_press=event.button()==Qt.MouseButton.RightButton
        self.additive=bool(event.modifiers()&(Qt.KeyboardModifier.ControlModifier|Qt.KeyboardModifier.ShiftModifier))
        self.cursor=self.bucket(self.tick_at(pos))[0]
        block=self.block_at(pos)
        self.drag=None
        if self.right_press:return
        if block:
            rect=self.rect_for(block)
            width=min(6,rect.width()/3)
            mode='left' if pos.x()-rect.left()<=width else 'right' if rect.right()-pos.x()<=width else 'move'
            if mode=='move':self.click_audition.press(block.id,pos)
        if not block:
            if not self.additive:self.selected=set()
        elif event.modifiers()&Qt.KeyboardModifier.ShiftModifier and self.anchor:
            ordered=[b.id for b in self.arrangement()]
            a,b=sorted((ordered.index(self.anchor) if self.anchor in ordered else ordered.index(block.id),ordered.index(block.id)))
            self.selected=set(ordered[a:b+1])|(self.before if event.modifiers()&Qt.KeyboardModifier.ControlModifier else set())
            self.press_pos=None
        elif event.modifiers()&Qt.KeyboardModifier.ControlModifier:
            self.selected=self.selected^{block.id}
            self.anchor=block.id
            self.press_pos=None
        else:
            self.anchor=block.id
            if block.id in self.selected:self.click_selection=set() if len(self.selected)==1 else {block.id}
            if block.id not in self.selected:self.selected={block.id}
            self.drag=(mode,block,QPointF(pos),self.selected_blocks())
        self.update()

    def mouseMoveEvent(self,event):
        pos=event.position()
        self.click_audition.move(pos)
        if self.pan:
            origin,scroll=self.pan
            camera=self.navigation_view or self.lane.editor
            camera.pan_to(round(scroll+origin-pos.x()))
            return
        if self.press_pos is None:
            block=self.block_at(pos)
            key=(id(self.project),block.id if block else None)
            if key!=getattr(self,'tooltip_key',None):
                from html import escape
                from lingfeng.music.drum_fills import FILL_NAMES
                self.tooltip_key=key
                label=source_name(self.project,block,self.translate) if block else ''
                if block and block.fill:label+='\n'+FILL_NAMES[block.fill]
                self.setToolTip('<span>'+escape(label).replace('\n','<br>')+'</span>' if label else '')
            edge=False
            if block:
                rect=self.rect_for(block)
                edge=min(pos.x()-rect.left(),rect.right()-pos.x())<=min(6,rect.width()/3)
            self.setCursor(Qt.CursorShape.SizeHorCursor if edge else Qt.CursorShape.OpenHandCursor if block else Qt.CursorShape.ArrowCursor)
            return
        self.last_pos=QPointF(pos)
        threshold=QApplication.startDragDistance() if self.drag and self.drag[0]=='move' else 4
        if (pos-self.press_pos).manhattanLength()>=threshold:self.moved=True
        if not self.moved:return
        if not self.scroller.isActive():self.scroller.start()
        self.preview_at(pos)

    def preview_at(self,pos):
        if not self.drag:
            first=QPointF(self.lane.x_at(self.press_tick),self.press_pos.y())
            self.marquee=QRectF(first,pos).normalized()
            self.marquee.setHeight(max(1,self.marquee.height()))
            self.marquee.setWidth(max(1,self.marquee.width()))
            self.setCursor(Qt.CursorShape.CrossCursor)
            self.selected=(self.before if self.additive else set())|{b.id for b in self.arrangement() if self.marquee.intersects(self.rect_for(b))}
            self.update()
            return
        mode,block,origin,blocks=self.drag
        delta=self.lane.tick_at(pos.x())-self.press_tick
        if not delta:
            self.preview=[]
        else:
            start,end=block.start,block.start+block.duration
            step,bars=self.grid_settings()
            if bars:step=bars*self.project.measures[self.project.measure_at(start)].ticks
            if mode=='move':
                self.preview=self.translated(blocks,round(delta/step)*step,self.lane.tick_at(pos.x()))
                self.setCursor(Qt.CursorShape.ClosedHandCursor if self.preview else Qt.CursorShape.ForbiddenCursor)
            else:
                lo,hi,_=region_at(self.project,start)
                edge=start if mode=='left' else end
                target=edge+delta
                snapped=snap_time(self.project,target,step,bars)
                minimum=min(block.duration,step)
                candidate=max(lo,min(end-minimum,snapped)) if mode=='left' else min(hi,max(start+minimum,snapped))
                if abs(target-candidate)<abs(delta):
                    if mode=='left':start=candidate
                    else:end=candidate
                self.preview=[resize_drum_block(self.project,block,start,end)]
        self.update()

    def scroll_drag(self):
        if self.press_pos is None or not self.isVisible():
            self.scroller.stop();return
        x=self.last_pos.x()
        delta=max(-12,round((x-KEY_W-24)/2)) if x<KEY_W+24 else min(12,round((x-self.width()+24)/2)) if x>self.width()-24 else 0
        camera=self.navigation_view or self.lane.editor
        bar=camera.horizontalScrollBar()
        previous=bar.value()
        if delta:bar.setValue(previous+delta)
        if bar.value()!=previous:
            camera.navigationRequested.emit()
            self.preview_at(self.last_pos)

    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MouseButton.MiddleButton and self.pan:
            self.mouseMoveEvent(event);self.pan=None;self.unsetCursor();return
        if self.press_pos is None:
            if event.button()==Qt.MouseButton.LeftButton:self.click_audition.release(event.position(),self.selected)
            return
        self.mouseMoveEvent(event)
        self.scroller.stop()
        blocks=self.preview
        self.drag=None;self.preview=[];self.press_pos=None;self.marquee=None
        self.unsetCursor()
        if self.right_press:
            self.context_handled=monotonic()
            self.context_menu(event.position(),self.moved).popup(event.globalPosition().toPoint())
        elif self.moved:
            self.commit_drag(blocks)
        else:
            if self.click_selection is not None:self.selected=self.click_selection
            if len(self.selected)==1:self.blockActivated.emit(next(iter(self.selected)))
            self.click_audition.release(event.position(),self.selected)
        self.update()

    def mouseDoubleClickEvent(self,event):
        self.click_audition.cancel()
        if event.button()!=Qt.MouseButton.LeftButton or event.position().x()<KEY_W:return
        self.drag=None;self.preview=[];self.press_pos=None
        block=self.block_at(event.position())
        if block:
            self.selected={block.id};self.anchor=block.id
            self.owner.edit_drum_block(block.id,self)

    def context_menu(self,pos,preserve=False):
        self.click_audition.cancel()
        tr=self.translate
        self.setFocus()
        self.cursor=self.bucket(self.tick_at(pos))[0]
        rows=self.arrangement()
        tick=self.lane.tick_at(pos.x())
        block=rows[bisect_right(self.row_starts,tick)-1] if 0<=tick<self.project.end else None
        if not preserve:
            if block and block.id not in self.selected:self.selected={block.id}
        self.update()
        menu=QMenu(self);menu.setToolTipsVisible(True)
        selected=self.selected_blocks()
        def action(parent,label,callback,enabled=True,key=None):
            entry=parent.addAction(tr(label),callback)
            entry.setEnabled(bool(enabled))
            if key:menu_shortcut(entry,self,key)
            return entry
        action(menu,'编辑节奏块…',lambda:self.owner.edit_drum_block(selected[0].id,self),len(selected)==1,'edit_chord')
        action(menu,'打开节奏卷帘',lambda:self.owner.open_drum_roll(selected[0].id),len(selected)==1)
        target=block if block and block.id in self.selected else (selected[0] if selected else None)
        action(menu,'另存为鼓型…',lambda:self.owner.save_drum_pattern(target.id,self),target is not None)
        audible=any(b.fill or b.local_hits or pattern_for_block(self.project,b).hits for b in selected if b.fill or b.local_hits or b.hits!=[])
        action(menu,'试听',lambda:self.audition_blocks(selected),audible)
        action(menu,'管理鼓型…',self.owner.drum_pattern_library)
        window=self.owner.drum_window
        looping=window and target and window.block_id==target.id and window.transport.playing
        source_audible=target and (has_drawn_performance(target) or
                                   (target.hits if target.hits is not None else pattern_for_block(self.project,target).hits))
        action(menu,'停止试听' if looping else '循环试听当前鼓型',
               lambda:self.owner.preview_drum_pattern_cycle(target.id),
               len(selected)==1 and self.owner.workspace=='compose' and not self.owner.transport.playing and (source_audible or looping))
        from lingfeng.ui.drum_fill_menu import add_fill_menu
        add_fill_menu(menu,self.owner,selected,tr,self.history_source)
        menu.addSeparator()
        action(menu,'复制所选节奏块',lambda:self.command('copy_selection'),selected,'copy_selection')
        action(menu,'剪切所选节奏块',lambda:self.command('cut_selection'),any(b.pattern or b.hits!=[] or b.fill or b.local_hits for b in selected),'cut_selection')
        start=block.start if block else self.cursor
        action(menu,'在此节奏块开头覆盖粘贴' if block else '在此粘贴节奏块',lambda:self.paste(start),self.clipboard.entries)
        action(menu,'在定位线处粘贴节奏块',lambda:self.command('paste_selection'),self.clipboard.entries,'paste_selection')
        menu.addSeparator()
        action(menu,'二等分节奏块',self.bisect_selected,selected and all(b.duration>=2 for b in selected),'split')
        action(menu,'合并相邻节奏块',self.merge,self.can_merge(),'merge')
        menu.addSeparator()

        def populate_patterns(sub,tick,slot,checked=None,allowed=None):
            for group,patterns in pattern_groups(self.project,tick,labels_only=True):
                if allowed is not None:patterns=[p for p in patterns if p.id in allowed]
                if not patterns:continue
                family=sub.addMenu(tr(group))
                for pattern in patterns:
                    label=preset_name(pattern.id,pattern.name)
                    option=family.addAction(label,lambda checked=False,k=pattern.id:slot(k))
                    option.setData(pattern.id)
                    if checked is not None:
                        option.setCheckable(True);option.setChecked(pattern.id in checked)
        choices=menu.addMenu(tr('应用鼓型'))
        if selected:
            from lingfeng.music.meter import signature
            ticks={signature(self.project,b.start):b.start for b in selected}
            allowed=set.intersection(*({p.id for _,rows in pattern_groups(self.project,t,labels_only=True) for p in rows}
                                       for t in ticks.values()))
            choices.setEnabled(bool(allowed))
            identified={b.pattern for b in selected if b.hits is None}
            populate_patterns(choices,selected[0].start,self.assign,identified if len(identified)==1 else set(),allowed)
        else:choices.setEnabled(False)
        moves=menu.addMenu(tr('节奏块移动'))
        for label,command,direction in [('向左移动一个格点','left',-1),('向右移动一个格点','right',1)]:
            a,b=self.bucket(selected[0].start if selected else self.cursor)
            moved=self.translated(selected,direction*(b-a))
            enabled=bool(moved) and moved!=selected
            action(moves,label,lambda checked=False,k=command:self.command(k),enabled,command)

        insert=menu.addMenu(tr('插入'))
        line=self.lane.editor.position_tick()
        for label,tick in [('在此插入空白节奏块',self.cursor),('在定位线处插入空白节奏块',line)]:
            lengths=insert.addMenu(tr(label))
            for title,length in [('自动','auto')]+[(f'{n} 拍',f'beats:{n}') for n in (1,2,3)]+[(f'{n} 小节',f'bars:{n}') for n in (1,2,3,4)]:
                action(lengths,title,lambda checked=False,t=tick,l=length:self.add(t,None,l))
        presets=insert.addMenu(tr('添加节奏块'))
        populate_patterns(presets,self.cursor,lambda key:self.add(self.cursor,key))
        menu.addSeparator()
        action(menu,'删除节奏块',self.remove,any(b.id in self.selected for b in self.project.drum_blocks),'delete')
        for surface in [menu,*menu.findChildren(QMenu)]:
            surface.action_refs=surface.actions()
        from lingfeng.ui.menu_layout import arrange_editor_menu
        arrange_editor_menu(menu,'drum')
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        return menu

    def keyPressEvent(self,event):
        if event.key()==Qt.Key.Key_Escape:
            self.click_audition.cancel()
            self.drag=None;self.press_pos=None;self.marquee=None;self.preview=[];self.selected=set()
            self.scroller.stop();self.update();event.accept()
        else:super().keyPressEvent(event)

    def contextMenuEvent(self,event):
        if self.press_pos is not None or monotonic()-self.context_handled<.5 or event.pos().x()<KEY_W:return
        if self.history_source=='drum_roll' and not self.lane.ruler.inside_project(event.pos().x()):return
        self.context_menu(event.pos()).popup(event.globalPos())

    def wheelEvent(self,event):
        self.lane.wheelEvent(event)

    def hideEvent(self,event):
        self.click_audition.cancel()
        self.drag=None;self.preview=[];self.press_pos=None;self.marquee=None;self.pan=None
        self.scroller.stop()
        super().hideEvent(event)
