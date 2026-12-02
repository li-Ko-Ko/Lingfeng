"""Read-only bar and beat preview shared by the two rhythm libraries."""
from math import ceil

from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QAbstractScrollArea, QToolTip

from lingfeng.music.model import Measure, PPQ
from lingfeng.music.beat_groups import beat_spans
from lingfeng.platform.i18n import tr
from lingfeng.ui.theme import color, is_dark


class PatternPreview(QAbstractScrollArea):
    row_height=21
    header=21

    def __init__(self,parent=None):
        super().__init__(parent)
        self.setMinimumHeight(112)
        self.setMaximumHeight(172)
        self.setAccessibleName(tr('节奏预览'))
        self.notes=[];self.rows=[];self.labels={};self.length=0
        self.beat=PPQ;self.gutter=75;self.scale=1
        for bar in (self.horizontalScrollBar(),self.verticalScrollBar()):
            bar.valueChanged.connect(self.viewport().update)
        self.setToolTip(tr('横向为拍，色条表示每次发音的起点和时值，颜色深浅表示力度。'))

    def set_music(self,notes,length,meter,labels,beat_lines='grouped'):
        self.notes=list(notes);self.length=length
        self.measure=meter if isinstance(meter,Measure) else Measure(*meter)
        self.beat_lines=beat_lines
        self.spans=beat_spans(self.measure,units=beat_lines=='units')
        self.beat=PPQ*4//self.measure.denominator
        self.labels=labels
        self.rows=sorted(labels,reverse=True)
        self.row_index={pitch:i for i,pitch in enumerate(self.rows)}
        self.verticalScrollBar().setValue(0);self.horizontalScrollBar().setValue(0)
        self.update_ranges()

    def update_ranges(self):
        fm=self.fontMetrics()
        self.gutter=max(50,min(138,self.viewport().width()//3,max((fm.horizontalAdvance(s)+12 for s in self.labels.values()),default=50)))
        width=max(1,self.viewport().width()-self.gutter-5)
        self.scale=max(25/self.beat,width/max(1,self.length))
        x=self.horizontalScrollBar();x.setPageStep(width);x.setRange(0,max(0,ceil(self.length*self.scale)-width))
        height=max(1,self.viewport().height()-self.header)
        y=self.verticalScrollBar();y.setPageStep(height);y.setRange(0,max(0,len(self.rows)*self.row_height-height))
        self.viewport().update()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'labels'):self.update_ranges()

    def beat_marks(self, left, right):
        bar_ticks=self.measure.ticks
        for bar in range(max(0,int(left)//bar_ticks),int(min(right,self.length))//bar_ticks+1):
            for index,(start,_) in enumerate(self.spans):
                tick=bar*bar_ticks+start
                if left<=tick<=right and tick<=self.length:
                    yield tick,bar,index

    def paintEvent(self,event):
        p=QPainter(self.viewport());w,h=self.viewport().width(),self.viewport().height()
        p.fillRect(self.viewport().rect(),color('#F8FAFC'))
        if not self.length:return
        x_scroll=self.horizontalScrollBar().value();y_scroll=self.verticalScrollBar().value()
        p.setClipRect(self.gutter,0,w-self.gutter,h)
        for tick,bar,index in self.beat_marks(x_scroll/self.scale,(x_scroll+w)/self.scale):
            x=round(self.gutter+tick*self.scale-x_scroll)
            if index==0 or self.beat_lines!='off':
                p.setPen(color('#9BACBF' if index==0 else '#DAE2EB'));p.drawLine(x,self.header,x,h)
            if tick<self.length:
                p.setPen(color('#526477'));p.drawText(x+2,self.header-5,f'{bar+1}.{index+1}')
        p.setClipping(False)
        for i,pitch in enumerate(self.rows):
            top=self.header+i*self.row_height-y_scroll
            if top<self.header-self.row_height or top>=h:continue
            p.setClipRect(0,self.header,w,max(0,h-self.header))
            p.setPen(color('#DAE2EB'));p.drawLine(0,top+self.row_height,w,top+self.row_height)
            p.setPen(color('#34465E'))
            p.drawText(QRectF(5,top,self.gutter-9,self.row_height),Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(self.labels[pitch],Qt.TextElideMode.ElideRight,self.gutter-9))
        p.setClipRect(self.gutter,self.header,w-self.gutter,h-self.header)
        ink=color('#9DACE8' if is_dark() else '#5268B1')
        for note in self.notes:
            x=self.gutter+note.start*self.scale-x_scroll
            width=max(3,note.duration*self.scale)
            y=self.header+self.row_index[note.pitch]*self.row_height-y_scroll+4
            if x+width<self.gutter or x>=w or y+14<self.header or y>=h:continue
            ink.setAlpha(75+note.velocity*180//127)
            p.fillRect(QRectF(x,y,width,self.row_height-8),ink)

    def viewportEvent(self,event):
        if event.type()==QEvent.Type.ToolTip and self.length:
            pos=event.pos()
            row=(pos.y()-self.header+self.verticalScrollBar().value())//self.row_height
            if pos.y()>=self.header and 0<=row<len(self.rows):
                label=self.labels[self.rows[row]]
                tick=(pos.x()-self.gutter+self.horizontalScrollBar().value())/self.scale
                hit=next((n for n in self.notes if n.pitch==self.rows[row] and n.start<=tick<n.start+max(n.duration,3/self.scale)),None)
                if pos.x()<self.gutter or hit:
                    if hit:label+=tr(' · 起点 {0} tick，时值 {1} tick，力度 {2}',hit.start,hit.duration,hit.velocity)
                    QToolTip.showText(event.globalPos(),label,self.viewport())
                    return True
        return super().viewportEvent(event)
