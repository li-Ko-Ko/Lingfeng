"""Portable bar-phased drum blocks for track and time-range clipboard operations."""
from copy import deepcopy
from dataclasses import dataclass, field, replace

from lingfeng.music.drums import SAVED_PATTERN_NAMES, _fill_coordinates, fit_hits_to_meter, outside_interval, pattern_for_block, slice_drum_block
from lingfeng.music.meter import region_at
from lingfeng.music.model import PPQ, uid


@dataclass
class DrumClipboard:
    entries:list
    implicit:set=field(default_factory=set)
    origins:list=field(default_factory=list)

    @classmethod
    def capture(cls,project,blocks,ranges=None):
        blocks=sorted(blocks,key=lambda b:b.start)
        if not blocks:return cls([])
        spans=ranges if ranges is not None else [(blocks[0].start,blocks[-1].end)]
        entries=[]
        stored={b.id for b in project.drum_blocks}
        implicit=set()
        origins=[]
        starts=project.starts
        for left,right in spans:
            for block in blocks:
                a,b=max(left,block.start),min(right,block.end)
                if a<b:
                    part=slice_drum_block(project,block,a,b)
                    span=([x-a for x in _fill_coordinates(project,part,starts)] if part.fill else None)
                    origins.append((a-starts[project.measure_at(a)],span))
                    clip=replace(part,start=a-spans[0][0])
                    if block.id in stored:pattern=pattern_for_block(project,block)
                    else:pattern=None;implicit.add(block.id)
                    entries.append((clip,pattern))
        return cls(deepcopy(entries),implicit,origins)

    def paste(self,project,tick,*,packed):
        if not self.entries or not 0<=tick<project.end:return set()
        cursor=tick
        limit=region_at(project,tick)[1] if packed else project.end
        ids=set()
        for index,(original,pattern) in enumerate(self.entries):
            start=cursor if packed else tick+original.start
            if start>=limit:break
            if original.id in self.implicit:
                end=min(start+original.duration,limit)
                if packed:
                    placed=project.put_drum_block(replace(original,id=uid(),start=start,duration=end-start))
                    ids.add(placed.id);cursor=placed.end
                elif project.drum_blocks:
                    project.drum_blocks=outside_interval(project,project.drum_blocks,start,end)
                continue
            bar=project.measures[project.measure_at(start)]
            key=original.pattern
            hits=original.hits
            bars=original.bars
            phase=original.phase_offset
            if (bar.numerator,bar.denominator)!=(pattern.numerator,pattern.denominator):
                old_ticks=PPQ*4*pattern.numerator//pattern.denominator
                hits=fit_hits_to_meter(pattern.hits,old_ticks,bar.ticks,pattern.bars)
                bars=pattern.bars
                phase=phase*bar.ticks//old_ticks
            elif hits is None and key not in SAVED_PATTERN_NAMES:
                # A different project may already use this ID for another rhythm.
                match=next((p for p in project.drum_patterns if replace(p,id=pattern.id)==pattern),None)
                if match is None:
                    used={p.id for p in project.drum_patterns}
                    match=replace(deepcopy(pattern),id=uid() if key in used else key)
                    project.drum_patterns.append(match)
                key=match.id
            block=replace(original,id=uid(),start=start,
                          pattern=key,hits=deepcopy(hits),bars=bars,phase_offset=phase)
            if self.origins and (bar.numerator,bar.denominator)==(pattern.numerator,pattern.denominator):
                beat,span=self.origins[index]
                starts=project.starts
                block.phase_shift+=start-starts[project.measure_at(start)]-beat
                if span is not None:
                    # Freeze a translated phrase only when its natural destination differs.
                    block.fill_span=None
                    if block.end>project.end or span!=[x-start for x in _fill_coordinates(project,block,starts)]:
                        block.fill_span=span.copy()
            placed=project.put_drum_block(block)
            ids.add(placed.id);cursor=placed.end
        return ids
