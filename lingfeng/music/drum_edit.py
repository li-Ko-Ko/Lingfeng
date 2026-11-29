"""Edit performed drum onsets on the project time axis."""
from bisect import bisect_right
from dataclasses import replace
from fractions import Fraction
from math import ceil

from lingfeng.music.drums import arrangement_blocks, cycle_base_tick, pattern_for_block, render_hits
from lingfeng.music.model import DrumHit


def performed_hits(project,blocks=None):
    return {(n.start,n.pitch):DrumHit(n.start,n.pitch,n.velocity,n.duration) for n in render_hits(project,blocks)}


def edit_drum_hits(project,removed,added,smart,rows=None):
    """Return just the changed blocks. An empty bar is materialized on its first edit."""
    rows=list(arrangement_blocks(project)) if rows is None else rows
    starts=[b.start for b in rows]
    changes=dict.fromkeys(removed)
    changes.update({(h.start,h.pitch):h for h in added})
    grouped={}
    for (tick,pitch),hit in sorted(changes.items()):
        index=bisect_right(starts,tick)-1
        if index>=0 and tick<rows[index].end:
            grouped.setdefault(index,{})[tick,pitch]=hit
    result=[]
    for index,updates in grouped.items():
        block=rows[index]
        edited=_edit_block(project,block,updates,smart)
        if edited!=block:result.append(edited)
    return result


def _edit_block(project,block,updates,smart):
    from lingfeng.music.drums import fill_bounds, source_bounds
    current=performed_hits(project,[block])
    changes={key:hit for key,hit in updates.items() if hit!=current.get(key)}
    if not changes:return block
    basis=replace(block,local_hits=[])
    source_start,source_end=source_bounds(block)
    fill_start,fill_end=fill_bounds(project,block)
    if smart and block.last_pattern_edit is not None and block.hits==[]:
        # These are written notes. Broadcast an edit at the same phase without
        # consulting a preset, reviving discarded bars, or crossing the fill.
        bar=project.measures[project.measure_at(block.start)]
        num,den=block.speed.as_integer_ratio()
        period=bar.ticks*block.bars*den//num
        repeated={}
        for (tick,pitch),hit in changes.items():
            if source_start<=tick<source_end and not fill_start<=tick<fill_end:
                first=source_start+(tick-source_start)%period
                for onset in range(first,source_end,period):
                    if not fill_start<=onset<fill_end:
                        repeated[onset,pitch]=replace(hit,start=onset) if hit else None
        changes={**repeated,**changes}
    elif smart:
        pattern=pattern_for_block(project,block)
        bar=project.measures[project.measure_at(block.start)]
        length=bar.ticks*pattern.bars
        origin=cycle_base_tick(project,block,pattern)
        speed=Fraction(block.speed)
        source={(h.start,h.pitch):h for h in pattern.hits}
        removed=set();added={}
        occurrence_changes={}
        for (tick,pitch),hit in changes.items():
            if not source_start<=tick<source_end or fill_start<=tick<fill_end:continue
            # Rendering floors the attack tick. At high speeds several distinct
            # source onsets of one piece can collapse to the same performed tick.
            first=(tick-origin)*speed
            offsets=[s%length for s in range(ceil(first),ceil(first+speed))]
            if not offsets:
                # A slowed source cannot encode every integer performance tick.
                # Keep the exact microtiming and broadcast the occurrence edit.
                period=int(length/speed)
                first_tick=source_start+(tick-source_start)%period
                for onset in range(first_tick,source_end,period):
                    if not fill_start<=onset<fill_end:
                        occurrence_changes[onset,pitch]=replace(hit,start=onset) if hit else None
                continue
            matches=[(s,pitch) for s in offsets if (s,pitch) in source]
            previous=source.get(matches[0]) if matches else None
            removed.update(matches)
            if hit is not None:
                start=previous.start if previous else offsets[0]
                old=current.get((tick,pitch))
                gate=previous.duration if previous and old and old.duration==hit.duration else max(1,round(hit.duration*speed))
                added[start,pitch]=replace(hit,start=start,duration=gate)
        for key in removed:source.pop(key)
        source.update(added)
        changes.update(occurrence_changes)
        if removed or added:
            basis=replace(basis,hits=sorted(source.values(),key=lambda h:(h.start,h.pitch)),bars=pattern.bars)
    # Compare against what the source and any ending fill actually play. Only
    # store an exception when the requested occurrence differs from that result.
    underlying=performed_hits(project,[basis])
    local={(block.start+h.start,h.pitch,h.fill_override):h for h in block.local_hits}
    for (tick,pitch),hit in changes.items():
        key=tick,pitch
        fill=block.fill if fill_start<=tick<fill_end else None
        edit_key=tick,pitch,fill
        local.pop(edit_key,None)
        if hit:hit=replace(hit,duration=min(hit.duration,block.end-tick))
        if underlying.get(key)!=hit:
            local[edit_key]=(replace(hit,start=tick-block.start,fill_override=fill) if hit else
                             DrumHit(tick-block.start,pitch,0,fill_override=fill))
    return replace(basis,local_hits=sorted(local.values(),key=lambda h:(h.start,h.pitch,h.fill_override or '')))
