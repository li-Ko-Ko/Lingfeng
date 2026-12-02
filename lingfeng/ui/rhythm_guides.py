"""User-selected percussion onsets and colors for piano-roll note grids."""
from bisect import bisect_left, bisect_right
import re

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPen

from lingfeng.music.drums import CUE_LABELS
from lingfeng.music.beat_groups import ruler_spans
from lingfeng.music.percussion import KIT_LABELS


DEFAULT_COLOR = '#36889b'
DEFAULT_PIECES = ('snare', 'kick', 'sidestick')
VARIANTS = {'gm35':'kick', 'gm40':'snare'}
GUIDE_PIECES = {**CUE_LABELS, **{f'gm{pitch}':label for pitch,label in enumerate(KIT_LABELS,35)
                                  if pitch not in (36,37,38)}}
PITCH_TO_PIECE = {pitch:f'gm{pitch}' for pitch in range(35,82)}
PITCH_TO_PIECE.update({36:'kick',37:'sidestick',38:'snare'})
GUIDE_PITCHES = {key:tuple(p for p,k in PITCH_TO_PIECE.items() if k==key or VARIANTS.get(k)==key)
                 for key in GUIDE_PIECES}


def guide_preferences(value):
    value = value if isinstance(value, dict) else {}
    items = value.get('items')
    if not isinstance(items, list):
        items = [dict(piece=piece,enabled=value.get(piece) is not False) for piece in DEFAULT_PIECES]
    rows = []
    seen = set()
    for row in items:
        if not isinstance(row,dict):
            continue
        piece = row.get('piece')
        if not isinstance(piece,str) or piece not in GUIDE_PIECES or piece in seen:
            continue
        color = row.get('color')
        if not isinstance(color,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',color):
            color = DEFAULT_COLOR
        rows.append(dict(piece=piece,enabled=row.get('enabled') is not False,color=color.lower()))
        seen.add(piece)
    return dict(enabled=value.get('enabled') is not False,items=rows)


def index_guides(project):
    starts = project.starts
    pieces = {}
    for note in project.drum_hits():
        piece = PITCH_TO_PIECE.get(note.pitch)
        if piece:
            pieces.setdefault(note.start, set()).add(piece)
    ticks = sorted(pieces)
    beat_heads = [{t for t, _ in ruler_spans(project, i, start)}
                  for i, start in enumerate(starts[:-1])]
    rows = []
    for tick in ticks:
        bar = bisect_right(starts, tick) - 1
        offset = tick - starts[bar]
        kind = 'bar' if offset == 0 else 'beat' if tick in beat_heads[bar] else 'subdivision'
        rows.append((kind, tuple(sorted(pieces[tick]))))
    return ticks, rows


def paint_rhythm_guides(painter, owner, left_tick, right_tick, x_at, top, bottom):
    while owner is not None and not hasattr(owner, 'rhythm_guides'):
        owner = owner.parentWidget() or getattr(owner, 'owner', None)
    if owner is None or bottom <= top or not owner.project.drum_blocks:
        return
    settings = owner.rhythm_guides
    if not settings['enabled'] or not any(item['enabled'] for item in settings['items']):
        return
    if owner._rhythm_guide_cache is None:
        owner._rhythm_guide_cache = index_guides(owner.project)
    ticks, rows = owner._rhythm_guide_cache
    inks = {item['piece']:item['color'] if item['enabled'] else None for item in settings['items']}
    for variant,group in VARIANTS.items():
        inks.setdefault(variant,inks.get(group))
    painter.save()
    for i in range(bisect_left(ticks, left_tick), bisect_right(ticks, right_tick)):
        kind,pieces = rows[i]
        visible = list(dict.fromkeys(inks[key] for key in pieces if inks.get(key)))
        if not visible:
            continue
        x = x_at(ticks[i])
        width = {'bar':2.1, 'beat':1.5, 'subdivision':1.1}[kind]
        for part, color in enumerate(visible):
            ink = QColor(color)
            ink.setAlpha(165 if kind == 'subdivision' else 200)
            pen = QPen(ink, width)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            # Simultaneous pieces interleave on one line, at the actual onset.
            if len(visible) > 1:
                dash = min(5.0, (bottom-top)/len(visible)) / width
                pen.setDashPattern([dash, (len(visible)-1)*dash])
                pen.setDashOffset(-part*dash)
            elif kind == 'subdivision':
                pen.setStyle(Qt.PenStyle.DotLine)
            painter.setPen(pen)
            painter.drawLine(QPointF(x,top), QPointF(x,bottom))
    painter.restore()
