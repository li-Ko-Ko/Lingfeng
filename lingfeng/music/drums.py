"""Bar-phased percussion patterns using General MIDI percussion note numbers."""
from bisect import bisect_right
from dataclasses import asdict, replace
from functools import lru_cache
from fractions import Fraction

from lingfeng.music.model import DrumBlock, DrumHit, DrumPattern, Note, PPQ, uid
from lingfeng.music.beat_groups import beat_groups, default_groups
from lingfeng.music.drum_styles import (ALL_METERS, CLAVES, CLAVE_METERS, DRUM_METERS, GROUPS, LESSON_BEATS, REFERENCE_METERS, STYLES, TWO_BAR_PATTERNS,
                                        clave_hits, legacy_style_hits, style_hits)

MAX_CYCLE_BARS = 16
DRUM_SPEEDS = (0.25, 0.5, 1, 2, 4)

BUILTINS = {key: style[0] for key, style in LESSON_BEATS.items()}
# Retired IDs are still valid in performed blocks and saved edit recipes.
SAVED_PATTERN_NAMES = {'rock': '摇滚八分', 'four_floor': '四拍踩鼓',
            'shuffle': '摇摆节奏', 'half_time': '半拍律动'}
SAVED_PATTERN_NAMES.update({key:style[0] for key,style in STYLES.items()})
SAVED_PATTERN_NAMES.update({key:style[0] for key,style in CLAVES.items()})

# Shared by the score's compact cues and the editor's timing guides.
CUE_PIECES = {35:'kick', 36:'kick', 37:'sidestick', 38:'snare', 40:'snare'}
CUE_LABELS = {'kick':'大鼓', 'snare':'小鼓', 'sidestick':'鼓边'}


def builtin_pattern(key, numerator, denominator, groups=(), *, legacy=False):
    if not legacy and (numerator,denominator) not in DRUM_METERS[key]:
        raise ValueError('鼓组节奏型与目标小节拍号不匹配。')
    groups = groups or default_groups(numerator,denominator)
    if key in CLAVES:
        if (numerator,denominator) not in CLAVE_METERS:
            raise ValueError('鼓组节奏型与目标小节拍号不匹配。')
        return DrumPattern(SAVED_PATTERN_NAMES[key],numerator,denominator,clave_hits(key),id=key,bars=2)
    if key in STYLES:
        if (numerator,denominator)==REFERENCE_METERS[key]:
            groups=default_groups(numerator,denominator)
        hits=legacy_style_hits(key,numerator,denominator) if legacy else style_hits(key,groups,denominator)
        bars=2 if key in TWO_BAR_PATTERNS else 1
        if bars==2:
            offset=numerator*PPQ*4//denominator
            hits=hits+[replace(hit,start=hit.start+offset) for hit in hits]
        return DrumPattern(SAVED_PATTERN_NAMES[key],numerator,denominator,hits,id=key,bars=bars)
    unit = PPQ * 4 // denominator
    hits = []
    tick = 0
    if legacy or key=='four_floor':groups=(1,)*numerator
    for index,size in enumerate(groups):
        beat=size*unit
        kick_period = {'four_floor': 1, 'half_time': 4}.get(key, 2)
        if index % kick_period == 0:
            hits.append(DrumHit(tick, 36, 104))
        backbeat = index % 4 == (1 if len(groups)==2 and not legacy else 2) if key == 'half_time' else index % 2 == 1
        if backbeat:
            hits.append(DrumHit(tick, 37 if key == 'shuffle' else 38, 98))
        upbeat = beat * 2 // 3 if key == 'shuffle' else beat // 2
        hits.extend([DrumHit(tick, 42, 78, beat // 6),
                     DrumHit(tick + upbeat, 42, 62, beat // 6)])
        tick += beat
    return DrumPattern(SAVED_PATTERN_NAMES[key], numerator, denominator,
                       sorted(hits, key=lambda hit: (hit.start, hit.pitch)), id=key)


@lru_cache(maxsize=64)
def _group_ids(numerator,denominator):
    meter=numerator,denominator
    return [(name,tuple(k for k in ids if meter in DRUM_METERS[k])) for name,ids in GROUPS.items()]


@lru_cache(maxsize=64)
def _selection_groups(numerator,denominator):
    # The pickers need identifiers and labels, so they can rebuild a menu or
    # refresh a cell without allocating notes for the entire library.
    return [(name,[DrumPattern(SAVED_PATTERN_NAMES[k],numerator,denominator,[],id=k,bars=2 if k in TWO_BAR_PATTERNS else 1) for k in ids])
            for name,ids in _group_ids(numerator,denominator)]


def patterns_for(project,tick):
    return [p for _,rows in pattern_groups(project,tick) for p in rows]


def pattern_groups(project,tick,*,labels_only=False):
    bar=project.measures[project.measure_at(tick)]
    meter=bar.numerator,bar.denominator
    groups=list(_selection_groups(*meter)) if labels_only else [
        (name,[builtin_pattern(key,*meter,beat_groups(bar)) for key in ids]) for name,ids in _group_ids(*meter)]
    custom=[p for p in project.drum_patterns if (p.numerator,p.denominator)==meter]
    if custom:groups.append(('工程鼓型',custom))
    return groups


def materialize_saved_dictionary_blocks(data):
    """Read standalone files from the earlier catalog without registering its grooves."""
    custom={p.get('id') for p in data.get('drum_patterns',[])}
    pending=[b for b in data.get('drum_blocks',[]) if b.get('hits') is None
             and isinstance(b.get('pattern'),str) and b['pattern'].startswith('rd:') and b['pattern'] not in custom]
    if not pending:return
    from lingfeng.music.rhythm_dictionary import drum_entries
    saved={e['id']:e for e in drum_entries()}
    for block in pending:
        entry=saved.get(block['pattern'])
        if entry:
            block.update(pattern='custom',bars=entry['bars'],
                         hits=[dict(start=t,pitch=p,velocity=v,duration=d) for t,p,v,d in entry['drums']])


def migrate_style_ids(data):
    """Preserve custom IDs that were valid before the expanded catalog."""
    patterns=data.get('drum_patterns',[])
    occupied={p.get('id') for p in patterns}
    renamed={}
    for pattern in patterns:
        old=pattern.get('id')
        if old not in STYLES and old not in CLAVES:continue
        if old not in renamed:
            new='custom:'+old
            while new in occupied:new='custom:'+new
            renamed[old]=new
            occupied.add(new)
        pattern['id']=renamed[old]
    if renamed:
        for block in data.get('drum_blocks',[]):
            if block.get('pattern') in renamed:block['pattern']=renamed[block['pattern']]


def preserve_legacy_drum_catalog(project):
    """Materialize an old ID only when its original performance would change."""
    if not project.measures:return
    for block in project.drum_blocks:
        if isinstance(block.pattern,str) and block.pattern in SAVED_PATTERN_NAMES and block.hits is None and type(block.start) is int:
            bar=project.measures[project.measure_at(block.start)]
            meter=bar.numerator,bar.denominator
            if meter not in ALL_METERS or bar.ticks<=0:continue
            old=builtin_pattern(block.pattern,*meter,legacy=True)
            if (meter not in DRUM_METERS[block.pattern] or
                    old.hits!=builtin_pattern(block.pattern,*meter,beat_groups(bar)).hits):
                block.hits=old.hits
                block.bars=old.bars
                if bar.ticks<bar.nominal_ticks:
                    cycle=bar.ticks*old.bars
                    folded={}
                    for hit in old.hits:
                        onset=hit.start%cycle
                        folded[onset,hit.pitch]=replace(hit,start=onset)
                    block.hits=sorted(folded.values(),key=lambda h:(h.start,h.pitch))
        recipe=block.last_pattern_edit
        if isinstance(recipe,dict) and recipe.get('pattern_id') in SAVED_PATTERN_NAMES and 'source' not in recipe:
            key=recipe['pattern_id']
            meter=tuple(recipe.get('meter',()))
            if (len(meter)==2 and meter[0] in range(1,17) and meter[1] in (2,4,8,16)
                    and (key not in CLAVES or meter in CLAVE_METERS)):
                old=builtin_pattern(key,*meter,legacy=True)
                if meter not in DRUM_METERS[key] or old.hits!=builtin_pattern(key,*meter).hits:
                    recipe['source']=asdict(old)


def _resolve(project, block, bar):
    if block.hits is not None:
        label='空白节奏块' if block.pattern=='' and not block.hits else '自定义鼓型'
        if has_drawn_performance(block):label='单次鼓点'
        return DrumPattern(label, bar.numerator, bar.denominator, block.hits, id=block.id, bars=block.bars)
    if block.pattern in SAVED_PATTERN_NAMES:
        return builtin_pattern(block.pattern, bar.numerator, bar.denominator, beat_groups(bar))
    pattern = next((p for p in project.drum_patterns if p.id == block.pattern), None)
    if pattern is None:
        raise ValueError('找不到节奏块的节奏型。')
    if (pattern.numerator, pattern.denominator) != (bar.numerator, bar.denominator):
        raise ValueError('鼓组节奏型与目标小节拍号不匹配。')
    return pattern


def pattern_for_block(project, block):
    return _resolve(project, block, project.measures[project.measure_at(block.start)])


def last_applied_pattern(project,block):
    """Retrieve the complete source for quick edit, independent of the saved performance."""
    recipe=block.last_pattern_edit
    if not recipe:return None
    key=recipe['pattern_id']
    bar=project.measures[project.measure_at(block.start)]
    if 'source' not in recipe:
        if (bar.numerator,bar.denominator) in DRUM_METERS[key]:
            return builtin_pattern(key,bar.numerator,bar.denominator,beat_groups(bar))
        pattern=builtin_pattern(key,*recipe['meter'])
    else:
        data=recipe['source']
        pattern=DrumPattern(**dict(data,hits=[DrumHit(**h) for h in data['hits']]))
    if (bar.numerator,bar.denominator)==(pattern.numerator,pattern.denominator):return pattern
    old_ticks=PPQ*4*pattern.numerator//pattern.denominator
    hits=fit_hits_to_meter(pattern.hits,old_ticks,bar.ticks,pattern.bars)
    return replace(pattern,numerator=bar.numerator,denominator=bar.denominator,hits=hits)


def stamp_drum_pattern(project,block,pattern,start_bar=1,*,speed=None,bars=None):
    """Write the rotated preset once into the entire current block, retaining only edit defaults."""
    speed=block.speed if speed is None else speed
    bars=pattern.bars if bars is None else bars
    if type(start_bar) is not int or not 1<=start_bar<=pattern.bars:
        raise ValueError('鼓型起始小节无效。')
    if type(speed) not in (int,float) or speed not in DRUM_SPEEDS:
        raise ValueError('鼓组演奏速度无效。')
    bar=project.measures[project.measure_at(block.start)]
    if (pattern.numerator,pattern.denominator)!=(bar.numerator,bar.denominator):
        raise ValueError('鼓组节奏型与目标小节拍号不匹配。')
    shift=(start_bar-1)*bar.ticks
    cycle=pattern.bars*bar.ticks
    rotated=replace(pattern,hits=[replace(h,start=(h.start-shift)%cycle) for h in pattern.hits])
    source=resize_cycle(rotated,bars)
    target=replace(block,pattern='',hits=source.hits,bars=bars,speed=speed,
                   phase_offset=0,phase_shift=0,source_head=0,source_tail=0,
                   local_hits=[],fill=None,fill_span=None,last_pattern_edit=None)
    hits=[DrumHit(n.start-block.start,n.pitch,n.velocity,n.duration) for n in render_hits(project,[target])]
    recipe=dict(pattern_id=pattern.id,start_bar=start_bar,bars=bars,speed=speed,
                meter=[pattern.numerator,pattern.denominator])
    if (tuple(recipe['meter']) not in DRUM_METERS.get(pattern.id,())
            or builtin_pattern(pattern.id,*recipe['meter'],beat_groups(bar)).hits != pattern.hits):
        recipe['source']=asdict(pattern)
    return replace(target,hits=[],local_hits=hits,fill=block.fill,last_pattern_edit=recipe)


def apply_drum_pattern(project,block,key):
    if not key:return with_block_pattern(block,'')
    source=pattern_for_block(project,replace(block,pattern=key,hits=None))
    return stamp_drum_pattern(project,block,source)


def has_drawn_performance(block):
    """An empty source with one-time notes on the underlying rhythm."""
    return block.hits==[] and any(h.velocity>0 and h.fill_override is None for h in block.local_hits)


def _captured_hit(note,origin,bar_ticks):
    tick=note.start-origin
    return DrumHit(tick,note.pitch,note.velocity,note.duration,
                   across_bar=tick%bar_ticks+note.duration>bar_ticks)


def capture_drum_pattern(project,blocks):
    """Capture selected performance at 1×. Fold only repetitions of the entire selection."""
    from lingfeng.music.cycles import bar_signatures, complete_bar_range, complete_cycle
    blocks=sorted(blocks,key=lambda b:b.start)
    if not blocks:raise ValueError('请先选择要另存为鼓型的节奏块。')
    if any(a.end!=b.start for a,b in zip(blocks,blocks[1:])):
        raise ValueError('选中的节奏块必须连续。请用 Shift 连选相邻块，并选中要保留的空白块。')
    try:
        first,stop=complete_bar_range(project,blocks[0].start,blocks[-1].end)
    except ValueError:
        raise ValueError('保存鼓型时，选区的起点和终点都须在小节线上。请补选相邻块，或将选区两端的块边缘拖到小节线。')
    bar=project.measures[first]
    meter=(bar.numerator,bar.denominator)
    if any((m.numerator,m.denominator)!=meter for m in project.measures[first+1:stop]):
        raise ValueError('一个鼓型只能使用一种拍号。请在拍号变化处分开选择并分别保存。')
    notes=render_hits(project,blocks)
    events=((n.start,n.end,(n.pitch,n.velocity,n.duration)) for n in notes)
    bars,repeats=complete_cycle(bar_signatures(project,first,stop,events))
    if bars>MAX_CYCLE_BARS:
        raise ValueError('此选区的完整循环超过 16 小节。请缩短选区，或将其分成最多 16 小节的鼓型分别保存。')
    origin=blocks[0].start
    hits=[_captured_hit(n,origin,bar.ticks) for n in notes if n.start<origin+bars*bar.ticks]
    return DrumPattern('自定义鼓型',*meter,hits,bars=bars),repeats


def reusable_pattern(project, block):
    """Capture a source, or capture one-time edits against their original barlines."""
    if not has_drawn_performance(block):
        return pattern_for_block(project,block)
    first=project.measure_at(block.start)
    bars=project.measure_at(block.end-1)-first+1
    if bars>MAX_CYCLE_BARS:
        raise ValueError('单次鼓点跨越超过 16 个小节，请先拆分节奏块再保存或循环试听。')
    origin=project.starts[first]
    bar=project.measures[first]
    hits=[_captured_hit(note,origin,bar.ticks) for note in render_hits(project,[block])]
    return DrumPattern('单次鼓点',bar.numerator,bar.denominator,hits,bars=bars)


def pattern_identity(project, block):
    """Return a catalog key and name, or a generic label for unlisted performance data."""
    if block.hits is None:
        if block.pattern in SAVED_PATTERN_NAMES:return block.pattern,SAVED_PATTERN_NAMES[block.pattern]
        for preset in project.drum_patterns:
            if preset.id==block.pattern:return preset.id,preset.name
        raise ValueError('找不到节奏块的节奏型。')
    if has_drawn_performance(block):return None,'单次鼓点'
    if not block.hits:return None,'空白节奏块' if block.pattern=='' else '自定义鼓型'
    pattern=pattern_for_block(project,block)
    key=pattern.id if pattern.id in SAVED_PATTERN_NAMES or any(p.id==pattern.id for p in project.drum_patterns) else None
    return key,pattern.name


def pattern_name(project,block):
    return pattern_identity(project,block)[1]


def recognize_pattern(project, tick, hits, bars=None,preferred=None):
    """Match the canonical cycle of onsets and kit pieces, independently of dynamics and gate."""
    fingerprint=_fingerprint(hits)
    if not fingerprint:return None
    bar=project.measures[project.measure_at(tick)]
    meter=bar.numerator,bar.denominator
    if bars is None:bars=1+fingerprint[-1][0]//bar.ticks
    groups=beat_groups(bar)
    candidates=_builtin_fingerprints(*meter,groups).get((bars,fingerprint), ())
    if preferred in candidates:return preferred
    if preferred:
        for p in project.drum_patterns:
            if p.id==preferred and p.bars==bars and (p.numerator,p.denominator)==meter and _fingerprint(p.hits)==fingerprint:return preferred
    if candidates:
        if len(candidates)>1:
            ordered=sorted(hits,key=lambda h:(h.start,h.pitch))
            for key in candidates:
                if builtin_pattern(key,*meter,groups).hits==ordered:return key
        return candidates[0]
    return next((p.id for p in project.drum_patterns if p.bars==bars and (p.numerator,p.denominator)==meter
                 and _fingerprint(p.hits)==fingerprint),None)


def _fingerprint(hits):
    return tuple(sorted((hit.start,hit.pitch) for hit in hits))


@lru_cache(maxsize=64)
def _builtin_fingerprints(numerator,denominator,groups=()):
    matches={}
    for key in BUILTINS:
        if (numerator,denominator) not in DRUM_METERS[key]:continue
        preset=builtin_pattern(key,numerator,denominator,groups)
        matches.setdefault((preset.bars,_fingerprint(preset.hits)),[]).append(key)
    return matches


def resize_cycle(pattern,bars):
    """Extend with silent measures or trim the end, preserving the source grid."""
    if type(bars) is not int or not 1<=bars<=MAX_CYCLE_BARS:
        raise ValueError('鼓组循环长度无效。')
    limit=PPQ*4*pattern.numerator//pattern.denominator*bars
    return replace(pattern,bars=bars,hits=[replace(h,duration=min(h.duration,limit-h.start))
                                          for h in pattern.hits if h.start<limit])


def _cycle_bars(project,block):
    if block.hits is not None:return block.bars
    if block.pattern in SAVED_PATTERN_NAMES:return 2 if block.pattern in TWO_BAR_PATTERNS else 1
    return next(p.bars for p in project.drum_patterns if p.id==block.pattern)


def migrate_global_phase(project):
    """Keep globally aligned legacy performances intact when switching to block-relative origins."""
    starts=project.starts
    for block in project.drum_blocks:
        bar=bisect_right(starts,block.start)-1
        ticks=project.measures[bar].ticks
        num,den=block.speed.as_integer_ratio()
        block.phase_offset=(block.phase_offset+bar*ticks*num//den)%(ticks*_cycle_bars(project,block))


def cycle_base_tick(project,block,pattern):
    """Project coordinate of source zero in the repetition containing the block's left edge."""
    bar=project.measure_at(block.start)
    origin=project.starts[bar]+block.phase_shift
    size=project.measures[bar].ticks*pattern.bars
    speed=Fraction(block.speed)
    source=(block.start-origin)*speed+block.phase_offset
    return origin+((source//size)*size-block.phase_offset)/speed


def phase_at_block(project,block,tick):
    """Source position at a project tick, also usable on a neighboring fragment."""
    bar=project.measure_at(block.start)
    length=project.measures[bar].ticks*_cycle_bars(project,block)
    return ((tick-project.starts[bar]-block.phase_shift)*Fraction(block.speed)+block.phase_offset)%length


def decode_block_fills(raw):
    if not isinstance(raw,dict):raise ValueError('节奏块的加花设置无效。')
    decoded={}
    for offset,key in raw.items():
        if isinstance(offset,str) and offset.isascii() and offset.isdecimal() and str(int(offset))==offset:
            offset=int(offset)
        if type(offset) is not int or offset<0 or offset in decoded:
            raise ValueError('节奏块的加花设置无效。')
        decoded[offset]=key
    return decoded


def migrate_measure_fills(project,legacy):
    """Split only after interior filled bars, retaining the old groove's phase and attacks."""
    from lingfeng.music.drum_fills import FILL_NAMES
    starts=project.starts
    occupied={b.id for b in project.drum_blocks}
    result=[]
    for block in project.drum_blocks:
        marked=legacy.get(block.id)
        if not marked:
            result.append(block)
            continue
        first=bisect_right(starts,block.start)-1
        last=bisect_right(starts,block.end-1)-1
        if block.fill is not None or any(offset>last-first or not isinstance(key,str) or key not in FILL_NAMES
                                         for offset,key in marked.items()):
            raise ValueError('节奏块的加花设置无效。')
        begin=block.start
        for offset,key in sorted(marked.items()):
            end=min(block.end,starts[first+offset+1])
            part=slice_drum_block(project,block,begin,end)
            result.append(replace(part,fill=key))
            begin=end
        if begin<block.end:result.append(slice_drum_block(project,block,begin,block.end))
        # The first segment keeps the ID used by existing editor references.
        for index in range(len(result)-1,-1,-1):
            part=result[index]
            if part.start==block.start:break
            new_id=f'{block.id}:fill:{part.start}'
            while new_id in occupied:new_id+=':'
            occupied.add(new_id)
            result[index]=replace(part,id=new_id)
    project.drum_blocks=result


def can_merge_block_fills(project,blocks):
    """A merge keeps the rightmost block's fill. Earlier audible fills must survive it."""
    if not any(b.fill for b in blocks):return True
    from lingfeng.music.drum_fills import fill_phrase
    starts=project.starts
    final=project.measure_at(blocks[-1].end-1)
    final_key=blocks[-1].fill
    for b in blocks[:-1]:
        bar=bisect_right(starts,b.end-1)-1
        key=final_key if bar==final else None
        if key==b.fill:continue
        meter=project.measures[bar]
        for fill in (key,b.fill):
            if fill and b.end>starts[bar]+fill_phrase(fill,meter.numerator,meter.denominator)[0]:
                return False
    return True


def slice_drum_block(project,block,start,end):
    """Copy surviving music, keeping a fill only on fragments which inherit it."""
    if start==block.start and end==block.end:return block
    part=resize_drum_block(project,block,start,end)
    if block.fill and end<block.end and fill_bounds(project,part)[0]>=fill_bounds(project,part)[1]:
        return replace(part,fill=None,fill_span=None,local_hits=[h for h in part.local_hits if h.fill_override is None])
    return part


def source_bounds(block):
    return block.start+block.source_head,block.end-block.source_tail


def _fill_coordinates(project,block,starts):
    if block.fill_span is not None:
        return tuple(block.start+offset for offset in block.fill_span)
    from lingfeng.music.drum_fills import fill_phrase
    index=bisect_right(starts,block.end-1)-1
    bar=project.measures[index]
    begin,_=fill_phrase(block.fill,bar.numerator,bar.denominator)
    return starts[index],min(block.end,max(block.start,starts[index]+begin)),block.end


def fill_bounds(project,block):
    """Actual project-time interval replaced by this fill (possibly empty after trimming)."""
    if not block.fill:return block.end,block.end
    return _fill_coordinates(project,block,project.starts)[1:]


def _intersection(left,right,start,end):
    left=max(start,min(end,left))
    return left,max(left,min(end,right))


def _clip_insets(block,start,end):
    left,right=_intersection(*source_bounds(block),start,end)
    span=None
    if block.fill_span is not None:
        anchor,a,b=(block.start+x for x in block.fill_span)
        a,b=_intersection(a,b,start,end)
        span=[anchor-start,a-start,b-start]
    return dict(source_head=left-start,source_tail=end-right,fill_span=span)


def resize_drum_block(project,block,start,end):
    """An edge edit crops existing notes and exposes silence on either side."""
    if start==block.start and end==block.end:return block
    phase=block.phase_offset
    old=project.measure_at(block.start)
    new=project.measure_at(start)
    if old!=new:
        ticks=project.measures[old].ticks
        num,den=block.speed.as_integer_ratio()
        phase=(phase+(new-old)*ticks*num//den)%(ticks*_cycle_bars(project,block))
    left,right=_intersection(*source_bounds(block),start,end)
    part=replace(block,start=start,duration=end-start,phase_offset=phase,
                 source_head=left-start,source_tail=end-right,fill_span=None,
                 local_hits=slice_local_hits(block,max(start,block.start),min(end,block.end)))
    if start<block.start:
        part.local_hits=[replace(h,start=h.start+block.start-start) for h in part.local_hits]
    if block.fill:
        starts=project.starts
        anchor,left,right=_fill_coordinates(project,block,starts)
        left,right=_intersection(left,right,start,end)
        if (anchor,left,right)!=_fill_coordinates(project,part,starts):
            part.fill_span=[anchor-start,left-start,right-start]
    return part


def move_drum_block(project,block,start):
    """Translate a performance, including microtiming at fractional speeds."""
    if block.start==start:return block
    starts=project.starts
    old_bar=starts[project.measure_at(block.start)]
    new_bar=starts[project.measure_at(start)]
    shift=block.phase_shift+(start-new_bar)-(block.start-old_bar)
    moved=replace(block,start=start,phase_shift=shift)
    if block.fill and block.fill_span is None:
        coords=_fill_coordinates(project,block,starts)
        offsets=[x-block.start for x in coords]
        if offsets!=[x-start for x in _fill_coordinates(project,moved,starts)]:
            moved.fill_span=offsets
    return moved


def slice_local_hits(block,start,end):
    """Keep occurrence edits with their sounding tick when a block edge moves."""
    offset=start-block.start
    return [replace(h,start=h.start-offset,duration=min(h.duration,end-block.start-h.start))
            for h in block.local_hits if offset<=h.start<end-block.start]


def merged_local_hits(blocks):
    return [replace(h,start=h.start+b.start-blocks[0].start) for b in blocks for h in b.local_hits]


def merge_drum_blocks(project,blocks):
    """Keep the shared source, and retain one-time edits and silent gaps across the join."""
    first,last=blocks[0],blocks[-1]
    spans=[(a,b) for a,b in map(source_bounds,blocks) if a<b]
    left=spans[0][0] if spans else first.start
    right=spans[-1][1] if spans else left
    recipe=first.last_pattern_edit if all(b.last_pattern_edit==first.last_pattern_edit for b in blocks) else None
    combined=replace(first,duration=last.end-first.start,source_head=left-first.start,source_tail=last.end-right,last_pattern_edit=recipe,
                     fill=last.fill,fill_span=None,local_hits=merged_local_hits(blocks))
    if last.fill and last.fill_span is not None:
        combined.fill_span=[v+last.start-first.start for v in last.fill_span]
    original={(n.start,n.pitch):(n.velocity,n.duration) for n in render_hits(project,blocks)}
    actual={(n.start,n.pitch):(n.velocity,n.duration) for n in render_hits(project,[combined])}
    fill_left,fill_right=fill_bounds(project,combined)
    edits={(h.start,h.pitch,h.fill_override):h for h in combined.local_hits}
    for tick,pitch in original.keys()|actual.keys():
        if original.get((tick,pitch))==actual.get((tick,pitch)):continue
        velocity,duration=original.get((tick,pitch),(0,1))
        fill=combined.fill if fill_left<=tick<fill_right else None
        hit=DrumHit(tick-first.start,pitch,velocity,duration,fill_override=fill)
        edits[hit.start,pitch,fill]=hit
    combined.local_hits=sorted(edits.values(),key=lambda h:(h.start,h.pitch,h.fill_override or ''))
    return combined


def cycle_hit_in_block(project,block,pattern,source_tick):
    """Whether any repetition of this source onset falls inside the block."""
    starts=project.starts
    first=bisect_right(starts,block.start)-1
    bar_ticks=project.measures[first].ticks
    cycle=pattern.bars*bar_ticks
    if not 0<=source_tick<cycle:return False
    num,den=block.speed.as_integer_ratio()
    origin=starts[first]+block.phase_shift
    left,right=source_bounds(block)
    period=cycle*den
    source_tick=(source_tick-block.phase_offset)%cycle
    first_repeat=-(-((left-origin)*num-source_tick*den)//period)
    onset=origin+(first_repeat*period+source_tick*den)//num
    return onset<right


def render_hits(project, blocks=None):
    starts = project.starts
    result = []
    for block in sorted(project.drum_blocks if blocks is None else blocks, key=lambda b: b.start):
        first = bisect_right(starts, block.start) - 1
        pattern = _resolve(project, block, project.measures[first])
        bar_ticks=project.measures[first].ticks
        cycle=pattern.bars*bar_ticks
        origin=starts[first]+block.phase_shift
        source_left,source_right=source_bounds(block)
        num,den=block.speed.as_integer_ratio()
        begin=(source_left-origin)*num//(cycle*den)
        stop=-(-((source_right-origin)*num)//(cycle*den))
        attacks={}
        for repeat in range(begin,stop) if pattern.hits else ():
            for hit in pattern.hits:
                source=repeat*cycle+(hit.start-block.phase_offset)%cycle
                tick=origin+source*den//num
                if source_left <= tick < source_right:
                    available=cycle-hit.start if hit.across_bar else bar_ticks-hit.start%bar_ticks
                    gate=min(hit.duration,available)
                    release=origin+(source+gate)*den//num
                    duration=min(max(1,release-tick),source_right-tick)
                    key=tick,hit.pitch
                    # Compression can land two same-piece attacks on one MIDI tick.
                    if key in attacks:
                        kept=attacks[key]
                        kept.velocity=max(kept.velocity,hit.velocity)
                        kept.duration=max(kept.duration,duration)
                    else:
                        attacks[key]=Note(tick,duration,hit.pitch,hit.velocity,id=f'{block.id}:{tick}:{hit.pitch}')
        _apply_local_hits(block,attacks,None,block.start,block.end)
        if block.fill:
            left,phrase=block_fill_phrase(project,block,starts)
            right=block.start+block.fill_span[2] if block.fill_span is not None else block.end
            _apply_block_fill(block,attacks,left,right,phrase)
            _apply_local_hits(block,attacks,block.fill,left,right)
        result.extend(attacks.values())
    return sorted(result, key=lambda n: (n.start, n.pitch))


def block_fill_phrase(project,block,starts=None):
    """Return the replacement boundary and phrase on the project time axis."""
    if not block.fill:return block.end,()
    from lingfeng.music.drum_fills import fill_phrase
    if starts is None:starts=project.starts
    anchor,left,right=_fill_coordinates(project,block,starts)
    index=bisect_right(starts,block.start)-1
    bar=project.measures[index]
    _,phrase=fill_phrase(block.fill,bar.numerator,bar.denominator)
    return left,[(anchor+h.start,h) for h in phrase if left<=anchor+h.start<right]


def with_block_fill(block,fill,*,reapply=False):
    if block.fill==fill and not (reapply and block.fill_span is not None):return block
    return replace(block,fill=fill,fill_span=None,local_hits=[h for h in block.local_hits if h.fill_override is None])


def with_block_pattern(block,key):
    """Explicit deployment populates the current extent, including previously silent edges."""
    return replace(block,pattern=key,hits=None if key else [],bars=1,phase_offset=0,last_pattern_edit=None,
                   phase_shift=0,source_head=0,source_tail=0,fill_span=None,local_hits=[])


def _apply_local_hits(block,attacks,fill,left,right):
    for hit in block.local_hits:
        tick=block.start+hit.start
        if hit.fill_override!=fill or not left<=tick<right:continue
        key=tick,hit.pitch
        if hit.velocity:
            attacks[key]=Note(tick,min(hit.duration,right-tick),hit.pitch,hit.velocity,
                              id=f'{block.id}:local:{tick}:{hit.pitch}')
        else:attacks.pop(key,None)


def _apply_block_fill(block,attacks,left,right,phrase):
    if left>=right:return
    for identity,note in list(attacks.items()):
        if left<=note.start<right:del attacks[identity]
        elif note.start<left<note.end:note.duration=left-note.start
    for tick,hit in phrase:
        attacks[tick,hit.pitch]=Note(tick,min(hit.duration,right-tick),hit.pitch,hit.velocity,
                                     id=f'{block.id}:fill:{tick}:{hit.pitch}')


def _validate_hits(hits, ticks, min_velocity=1):
    from lingfeng.music.drum_fills import FILL_NAMES
    occupied = set()
    for hit in hits:
        if (not isinstance(hit, DrumHit) or type(hit.start) is not int or not 0 <= hit.start < ticks
                or type(hit.duration) is not int or hit.duration <= 0
                or type(hit.across_bar) is not bool
                or (hit.fill_override is not None and (min_velocity!=0 or not isinstance(hit.fill_override,str)
                                                       or hit.fill_override not in FILL_NAMES))
                or type(hit.pitch) is not int or not 0 <= hit.pitch <= 127
                or type(hit.velocity) is not int or not min_velocity <= hit.velocity <= 127):
            raise ValueError('鼓点的时间、乐器或力度无效。')
        row=hit.start,hit.pitch,hit.fill_override
        if row in occupied:
            raise ValueError('同一鼓件在同一位置只能有一个鼓点。')
        occupied.add(row)


def change_drum_grouping(project,index,groups):
    """Changing beam groups keeps live legacy presets sounding as before."""
    bar=project.measures[index]
    old=beat_groups(bar)
    target=groups or default_groups(bar.numerator,bar.denominator)
    if old!=target and project.drum_blocks:
        left,right=project.starts[index:index+2]
        for block in project.drum_blocks:
            if left<=block.start<right and block.hits is None and block.pattern in SAVED_PATTERN_NAMES:
                before=builtin_pattern(block.pattern,bar.numerator,bar.denominator,old)
                after=builtin_pattern(block.pattern,bar.numerator,bar.denominator,target)
                if before.hits!=after.hits:
                    block.hits=before.hits
                    block.bars=before.bars
    bar.beat_groups=groups


def _meter_ends(project, starts, *, by_groups=False):
    ends = [starts[i] for i, (previous, bar) in enumerate(zip(project.measures, project.measures[1:]), 1)
            if ((previous.numerator, previous.denominator) != (bar.numerator, bar.denominator) or
                (by_groups and beat_groups(previous)!=beat_groups(bar)))]
    return ends + [starts[-1]]


def _validate_block(project, block, bar, starts):
    if block.last_pattern_edit is not None:_validate_edit_recipe(block.last_pattern_edit)
    if (any(type(v) is not int or v<0 for v in (block.source_head,block.source_tail))
        or block.source_head+block.source_tail>block.duration or type(block.phase_shift) is not int):
        raise ValueError('节奏块的标识、时间或拍号边界无效。')
    if block.fill_span is not None and (
        not block.fill or not isinstance(block.fill_span,list) or len(block.fill_span)!=3
        or any(type(v) is not int for v in block.fill_span)
        or not 0<=block.fill_span[1]<=block.fill_span[2]<=block.duration):
        raise ValueError('节奏块的加花设置无效。')
    if block.local_hits:_validate_hits(block.local_hits,block.duration,min_velocity=0)
    if type(block.bars) is not int or not 1<=block.bars<=MAX_CYCLE_BARS:
        raise ValueError('鼓组循环长度无效。')
    if type(block.speed) not in (int,float) or block.speed not in DRUM_SPEEDS:
        raise ValueError('鼓组演奏速度无效。')
    if type(block.phase_offset) is not int or block.phase_offset<0:
        raise ValueError('鼓组循环相位无效。')
    if block.fill is not None:
        from lingfeng.music.drum_fills import FILL_NAMES
        if not isinstance(block.fill,str) or block.fill not in FILL_NAMES:
            raise ValueError('节奏块的加花设置无效。')
    if block.hits is None:
        if block.pattern not in SAVED_PATTERN_NAMES or (bar.numerator,bar.denominator) not in DRUM_METERS[block.pattern]:
            _resolve(project, block, bar)
    else:
        _validate_hits(block.hits, bar.ticks*block.bars)


def _validate_pattern(p):
    if (not isinstance(p.name,str) or not p.name.strip() or not isinstance(p.id,str) or not p.id
            or type(p.numerator) is not int or p.numerator not in range(1,17)
            or type(p.denominator) is not int or p.denominator not in (2,4,8,16)
            or type(p.bars) is not int or not 1<=p.bars<=MAX_CYCLE_BARS or not isinstance(p.hits,list)):
        raise ValueError('鼓组节奏型名称、标识或拍号无效。')
    if (not isinstance(p.category,str) or not isinstance(p.tags,list)
            or any(not isinstance(tag,str) or not tag.strip() for tag in p.tags)):
        raise ValueError('鼓型的分类或标签无效。')
    _validate_hits(p.hits, PPQ*4*p.numerator//p.denominator*p.bars)


def _validate_edit_recipe(recipe):
    try:
        key=recipe['pattern_id'];num,den=recipe['meter']
        if (not isinstance(key,str) or not key or type(num) is not int or num not in range(1,17)
                or type(den) is not int or den not in (2,4,8,16)
                or type(recipe['speed']) not in (int,float) or recipe['speed'] not in DRUM_SPEEDS
                or type(recipe['bars']) is not int or not 1<=recipe['bars']<=MAX_CYCLE_BARS):
            raise ValueError
        if 'source' in recipe:
            data=recipe['source']
            pattern=DrumPattern(**dict(data,hits=[DrumHit(**h) for h in data['hits']]))
            _validate_pattern(pattern)
            if (pattern.id,pattern.numerator,pattern.denominator)!=(key,num,den):raise ValueError
            standard_bars=pattern.bars
        else:
            if (num,den) not in DRUM_METERS.get(key,()):raise ValueError
            standard_bars=2 if key in TWO_BAR_PATTERNS else 1
        if type(recipe['start_bar']) is not int or not 1<=recipe['start_bar']<=standard_bars:raise ValueError
    except (TypeError,KeyError,ValueError) as exc:
        raise ValueError('节奏块的快速编辑选项无效。') from exc


def validate_drums(project):
    ids=set(SAVED_PATTERN_NAMES)
    for p in project.drum_patterns:
        _validate_pattern(p)
        if p.id in ids:raise ValueError('鼓组节奏型名称、标识或拍号无效。')
        ids.add(p.id)
    if not project.drum_blocks:
        return
    starts = project.starts
    ends = _meter_ends(project, starts)
    occupied = set()
    previous = 0
    for block in sorted(project.drum_blocks, key=lambda b: b.start):
        if (not isinstance(block.id, str) or not block.id or block.id in occupied
                or type(block.start) is not int or type(block.duration) is not int
                or not previous <= block.start < block.end <= starts[-1]
                or block.end > ends[bisect_right(ends, block.start)]):
            raise ValueError('节奏块的标识、时间或拍号边界无效。')
        _validate_block(project, block, project.measures[bisect_right(starts, block.start)-1],starts)
        previous = block.end
        occupied.add(block.id)


def remap_blocks(project, blocks, pieces):
    """Copy surviving slices with their new absolute positions and unique identities."""
    result = []
    for block in blocks:
        for i, (a, b, shift) in enumerate(pieces(block.start, block.end)):
            hits = [replace(hit) for hit in block.hits] if block.hits is not None else None
            clipped=slice_drum_block(project,block,a,b) if a!=block.start or b!=block.end else block
            result.append(replace(clipped, start=a+shift, duration=b-a, hits=hits, id=uid() if i else block.id))
    return sorted(result, key=lambda b: b.start)


def splice_blocks(project,blocks, old_end, new_end):
    if new_end < old_end:
        def shift(tick):
            return tick - max(0, min(tick, old_end)-new_end)
        kept=[]
        for block in blocks:
            start,end=shift(block.start),shift(block.end)
            if start>=end:continue
            left,right=map(shift,source_bounds(block))
            span=([shift(block.start+x)-start for x in block.fill_span] if block.fill_span is not None else None)
            edits=[replace(h,start=shift(block.start+h.start)-start,
                           duration=max(1,shift(block.start+h.start+h.duration)-shift(block.start+h.start))) for h in block.local_hits
                   if not new_end<=block.start+h.start<old_end]
            if new_end<=block.start<old_end:
                block=slice_drum_block(project,block,old_end,block.end)
            kept.append(replace(block,start=start,duration=end-start,local_hits=edits,source_head=left-start,
                                source_tail=end-right,fill_span=span if block.fill else None))
        return kept
    cut = min(old_end, new_end)
    def pieces(a, b):
        if a < cut:
            yield a, min(b, cut), 0
        if b > old_end:
            yield max(a, old_end), b, new_end-old_end
    return remap_blocks(project,blocks, pieces) if old_end != new_end else list(blocks)


def fit_hits_to_meter(hits, old_ticks, new_ticks, bars):
    """Keep each cycle side's local offsets, trimming the end of each shortened bar."""
    result=[]
    for hit in hits:
        side,offset=divmod(hit.start,old_ticks)
        if side<bars and offset<new_ticks:result.append(replace(hit,start=side*new_ticks+offset))
    return result


def conform_meter(project, blocks, previous_ticks=None, previous_measure=None):
    """Split at meter transitions. Retain available custom onsets in the edited bar."""
    if not blocks:
        return []
    starts = project.starts
    ends = _meter_ends(project, starts)
    presets = {p.id: p for p in project.drum_patterns}
    result = []
    for block in blocks:
        a = block.start
        first=bisect_right(starts,a)-1
        while a < block.end:
            b = min(block.end, ends[bisect_right(ends, a)])
            index=bisect_right(starts,a)-1
            bar = project.measures[index]
            hits = block.hits
            bars=block.bars
            old_ticks=previous_ticks(index,a) if previous_ticks else bar.ticks
            preset = presets.get(block.pattern)
            if hits is None and preset and (preset.numerator, preset.denominator) != (bar.numerator, bar.denominator):
                hits = preset.hits
                bars=preset.bars
                old_ticks=PPQ*4*preset.numerator//preset.denominator
            elif hits is None and block.pattern in SAVED_PATTERN_NAMES and (bar.numerator,bar.denominator) not in DRUM_METERS[block.pattern]:
                previous=previous_measure(index,a) if previous_measure else None
                meter=REFERENCE_METERS[block.pattern]
                groups=()
                if previous and (previous.numerator,previous.denominator) in DRUM_METERS[block.pattern]:
                    meter=previous.numerator,previous.denominator
                    groups=beat_groups(previous)
                source=builtin_pattern(block.pattern,*meter,groups)
                hits,bars=source.hits,source.bars
                old_ticks=PPQ*4*meter[0]//meter[1]
            if hits is not None:
                hits = fit_hits_to_meter(hits,old_ticks,bar.ticks,bars)
            phase=block.phase_offset*bar.ticks//old_ticks
            if index!=first:
                num,den=block.speed.as_integer_ratio()
                phase=(phase+(index-first)*bar.ticks*num//den)%(bar.ticks*(bars if hits is not None else _cycle_bars(project,block)))
            bounds=_clip_insets(block,a,b)
            span=bounds['fill_span']
            fill=block.fill if b==block.end or (span is not None and span[1]<span[2]) else None
            if not fill:bounds['fill_span']=None
            result.append(replace(block, start=a, duration=b-a, hits=hits, bars=bars, phase_offset=phase,fill=fill,
                                  local_hits=slice_local_hits(block,a,b),**bounds,
                                  id=block.id if a == block.start else uid()))
            a = b
    return result


def put_block(project, block):
    if (type(block.start) is not int or type(block.duration) is not int
            or not 0 <= block.start < project.end or block.duration <= 0
            or not isinstance(block.id, str) or not block.id):
        raise ValueError('节奏块的标识或时间范围无效。')
    starts = project.starts
    previous=next((b for b in project.drum_blocks if b.id==block.id),None)
    within_original=previous and previous.start<=block.start and block.end<=previous.end
    ends = _meter_ends(project, starts, by_groups=not within_original)
    boundary = ends[bisect_right(ends, block.start)]
    end=min(boundary,block.end)
    cropped=_clip_insets(block,block.start,end) if end!=block.end else {}
    block = replace(block,duration=end-block.start,local_hits=slice_local_hits(block,block.start,end),**cropped)
    first=bisect_right(starts,block.start)-1
    _validate_block(project, block, project.measures[first],starts)
    remaining = outside_interval(project,(b for b in project.drum_blocks if b.id != block.id), block.start, block.end)
    project.drum_blocks = sorted([*remaining, block], key=lambda b: b.start)
    return block


def outside_interval(project,blocks, start, end):
    def pieces(a, b):
        if a < start:
            yield a, min(b, start), 0
        if b > end:
            yield max(a, end), b, 0
    return remap_blocks(project,blocks, pieces)


def arrangement_blocks(project):
    """Fill uncovered spans with editable, silent bar-sized slots for the arrangement view."""
    actual=sorted(project.drum_blocks,key=lambda block:block.start)
    starts=project.starts
    occupied={block.id for block in actual}
    cursor=0
    for block in [*actual,None]:
        end=starts[-1] if block is None else block.start
        bar=bisect_right(starts,cursor)
        while cursor<end:
            right=min(end,starts[bar])
            key=f'gap:{cursor}:{right}'
            while key in occupied:key+=':'
            yield DrumBlock(cursor,right-cursor,pattern='',id=key,hits=[])
            cursor=right;bar+=1
        if block is not None:
            yield block
            cursor=block.end
