"""Time-aligned miniature drum hits with one shared kit layout per project."""
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass, field
from math import ceil, floor

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor

from lingfeng.music.drums import render_hits
from lingfeng.music.model import PPQ
from lingfeng.ui.theme import is_dark


DEFAULT_THUMBNAIL_PITCHES = frozenset((35, 36, 37, 38, 40))


def hidden_thumbnail_pitches(preferences):
    saved = preferences.get('thumbnail_hidden_pitches')
    if isinstance(saved, list):
        hidden = {p for p in saved if type(p) is int and 0 <= p <= 127}
        # Older versions wrote an empty list even for untouched preferences.
        if hidden or (not saved and 'follow_drum_thumbnail' in preferences):
            return hidden
    return set(range(128)) - DEFAULT_THUMBNAIL_PITCHES


@dataclass
class Thumbnail:
    rows: dict
    projections: dict=field(default_factory=dict,repr=False,compare=False)

    @classmethod
    def from_block(cls,project,block):
        item=cls({})
        for note in render_hits(project,[block]):item.add(note)
        return item

    def add(self,note):
        self.rows.setdefault(note.pitch,[]).append((note.start,note.velocity))

    def project_columns(self,x_at,first_tick,last_tick,left,right,width):
        # A playhead repaint reuses the projected cells. Keep the two windows'
        # cameras independently; neither a theme change nor a kit filter moves time.
        key=(x_at(0),x_at(PPQ),first_tick,last_tick,left,right,width)
        if key in self.projections:return self.projections[key]
        result={}
        for pitch,notes in self.rows.items():
            lo=bisect_left(notes,(first_tick-PPQ//8,))
            hi=bisect_right(notes,(last_tick,128))
            columns={}
            for i in range(lo,hi):
                tick,velocity=notes[i]
                column=max(left,min(right,round(x_at(tick))))
                columns[column]=max(columns.get(column,0),velocity)
            if not columns:continue
            xs=list(columns)
            marks=[]
            for i,column in enumerate(xs):
                room=xs[i+1]-column-1 if i+1<len(xs) else right+1-column
                marks.append((column,max(1,min(width,room)),columns[column]))
            result[pitch]=marks
        if len(self.projections)==2:self.projections.pop(next(iter(self.projections)))
        self.projections[key]=result
        return result


class DrumThumbnails:
    """Index the ordinary playback result once for both arrangement lanes."""
    def __init__(self,project):
        self.project=project
        self.sources=project.drum_blocks
        self.presets=project.drum_patterns
        self.measures=project.measures
        self.sizes=(len(self.sources),len(self.presets),len(self.measures))
        ordered=sorted(self.sources,key=lambda b:b.start)
        self.blocks={}
        index=0
        for note in render_hits(project):
            while note.start>=ordered[index].end:index+=1
            block_id=ordered[index].id
            if block_id not in self.blocks:self.blocks[block_id]=Thumbnail({})
            self.blocks[block_id].add(note)
        self.uses=Counter(p for data in self.blocks.values() for p in data.rows)
        self.pitches=tuple(sorted(self.uses,reverse=True))

    def visible_pitches(self,hidden,previews=None):
        pitches=self.pitches
        if previews:
            uses=self.uses.copy()
            for key,new in previews.items():
                if key in self.blocks:uses.subtract(self.blocks[key].rows.keys())
                uses.update(new.rows.keys())
            pitches=sorted((p for p in uses if uses[p]>0),reverse=True)
        return tuple(p for p in pitches if p not in hidden)

    def matches(self,project):
        return (project is self.project and self.sources is project.drum_blocks and
                self.presets is project.drum_patterns and self.measures is project.measures and
                self.sizes==(len(self.sources),len(self.presets),len(self.measures)))


# The same GM piece keeps its color when another block adds or removes a row.
_COLORS=(('#246393','#83CFFF'),('#AB425E','#FF9DB5'),('#985519','#FFC07C'),
         ('#007C78','#72DDD2'),('#6553A2','#C4B0FF'),('#467537','#B1DC8D'))


def piece_color(pitch,bright):
    if pitch in (35,36):family=0
    elif pitch in (38,39,40):family=1
    elif pitch in (37,41,43,45,47,48,50):family=2
    elif pitch in (42,44,46):family=3
    elif pitch in (49,51,52,53,55,57,59):family=4
    else:family=5
    return QColor(_COLORS[family][int(bright)])


def paint_thumbnail(painter,rect,thumbnail,pitches,x_at,first_tick,last_tick,selected):
    if not pitches:return
    left=ceil(rect.left()+1)
    right=floor(rect.right()-1)
    if right<left:left=right=round(rect.center().x())
    top=rect.top()+2
    row_height=max(1,rect.height()-4)/len(pitches)
    mark_height=max(1,min(7,floor(row_height*.72)))
    width=max(1,min(10,round((x_at(PPQ)-x_at(0))/8)))
    bright=selected or is_dark()
    cells=thumbnail.project_columns(x_at,first_tick,last_tick,left,right,width)
    for index,pitch in enumerate(pitches):
        marks=cells.get(pitch)
        if not marks:continue
        y=round(top+(index+.5)*row_height-mark_height/2)
        color=piece_color(pitch,bright)
        for column,span,velocity in marks:
            color.setAlpha(110+velocity*145//127)
            painter.fillRect(QRect(column,y,span,mark_height),color)
