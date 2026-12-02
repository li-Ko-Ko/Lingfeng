"""Pattern recognition is independent of note storage, voicing and dynamics.

The bounded cache includes musical content and bar phase, so each edit is reflected
immediately. Recognition never edits MIDI; region edits rebuild named patterns.
"""
import copy
from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache
from lingfeng.music.model import PPQ, PATTERNS, Note, uid
from lingfeng.platform.i18n import tr
from lingfeng.platform.rhythm_preferences import enabled as recognition_enabled
from lingfeng.music.beat_groups import beat_spans
from lingfeng.music.texture_catalog import ALL_METERS, PATTERN_METERS, TEXTURES

ALTERNATING=('alternating_quarters','alternating_eighths','alternating_offbeat')


def meters_in_span(project,start,end=None):
    starts=project.starts
    first=min(len(project.measures)-1,max(0,bisect_right(starts,start)-1))
    last=first if end is None else min(len(project.measures)-1,bisect_right(starts,max(start,end-1))-1)
    return {(bar.numerator,bar.denominator) for bar in project.measures[first:last+1]}


def supports(pattern,project,tick,end=None):
    return meters_in_span(project,tick,end).issubset(PATTERN_METERS.get(pattern,()))


def supported_patterns(project,tick,end=None):
    if project is None:return tuple(PATTERNS)
    meters=meters_in_span(project,tick,end)
    return tuple(p for p in PATTERNS if meters.issubset(PATTERN_METERS[p]))


@dataclass(frozen=True)
class Rhythm:
    pattern:str
    pitches:tuple
    gate:float

    def events(self,duration,beat=PPQ,groups=None):
        strokes=TEXTURES[self.pattern].strokes
        if strokes:
            eighth=PPQ//2
            for bar in range(0,duration,4*PPQ):
                for position,units in strokes:
                    tick=bar+position*eighth
                    if tick>=duration:break
                    length=min(duration-tick,max(1,round(units*eighth*self.gate)))
                    for pitch in self.pitches:yield tick,length,pitch
            return
        grouped=self.pattern in ('group_chords','group_arpeggio','waltz_bass','sustained_bass_beats',*ALTERNATING)
        if grouped and (groups is None or self.pattern=='waltz_bass'):
            groups=tuple((t,t+beat) for t in range(0,duration,beat))
        if self.pattern in ('group_chords','group_arpeggio','waltz_bass'):
            for index,(start,end) in enumerate(groups):
                end=min(end,duration)
                span=end-start
                if self.pattern=='group_arpeggio' and span>beat and len(self.pitches)>1:
                    # Bass on the accent. Spread the voicing over the remaining
                    # subdivisions, including extensions even in a short group.
                    count=(span+beat-1)//beat
                    upper=self.pitches[1:]
                    length=max(1,round(beat*self.gate))
                    yield start,min(span,length),self.pitches[0]
                    for i in range(count-1):
                        first=i*len(upper)//(count-1)
                        last=(i+1)*len(upper)//(count-1)
                        t=start+(i+1)*beat
                        for pitch in upper[first:max(first+1,last)]:yield t,min(end-t,length),pitch
                else:
                    pitches=self.pitches
                    if self.pattern=='waltz_bass':
                        pitches=self.pitches[:1] if index%3==0 else self.pitches[1:]
                    for pitch in pitches:yield start,max(1,round(span*self.gate)),pitch
            return
        if self.pattern=='sustained_bass_beats':
            if len(self.pitches)<2:return
            bass,*upper=self.pitches
            # Both layers sustain to their next boundary, like block's full
            # sustain. Gate remains saved for switching to other textures.
            yield 0,duration,bass
            for t,end in groups:
                for pitch in upper:yield t,min(duration,end)-t,pitch
            return
        if self.pattern in ALTERNATING:
            if len(self.pitches)<2:return
            bass,*upper=self.pitches
            # Use only supplied chord tones. Diminished/augmented qualities keep
            # their altered fifth; an omitted fifth repeats the root bass.
            fifth=next((p for p in upper if (p-upper[0])%12 in (6,7,8)),upper[0])-12
            for index,(t,end) in enumerate(groups):
                yield t,min(duration-t,max(1,round((end-t)*self.gate))),bass if index%2==0 else fifth
            if self.pattern=='alternating_offbeat':
                for t,end in groups:
                    # Play the last subdivision of a grouped beat; on an
                    # undivided written beat use its halfway point.
                    unit=min(beat,(end-t)//2)
                    t=end-unit
                    if t<duration:
                        for pitch in upper:yield t,min(duration-t,max(1,round(unit*self.gate))),pitch
                return
            step=PPQ if self.pattern=='alternating_quarters' else PPQ//2
            for t in range(0,duration,step):
                for pitch in upper:yield t,min(duration-t,max(1,round(step*self.gate))),pitch
            return
        step=duration if self.pattern=='block' else PPQ if self.pattern in ('quarters','bass_chord','offbeat') else PPQ//2
        offset=PPQ//2 if self.pattern=='offbeat' else 0
        for index,t in enumerate(range(offset,duration,step)):
            pitches=self.pitches
            if self.pattern in ('up','down'):
                order=pitches if self.pattern=='up' else pitches[::-1];pitches=(order[index%len(order)],)
            elif self.pattern=='alberti':
                middle=next((p for p in pitches[1:-1] if p%12!=pitches[0]%12),pitches[min(1,len(pitches)-1)])
                pitches=((pitches[0],pitches[-1],middle,pitches[-1])[index%4],)
            elif self.pattern=='bass_chord':pitches=pitches[:1] if index%2==0 else pitches[1:]
            length=min(duration-t,step if self.pattern=='block' else max(1,round(step*self.gate)))
            for pitch in pitches:yield t,length,pitch


@lru_cache(maxsize=512)
def _recognize(duration,hint,gate,canonical,notes):
    if not notes:return None
    actual=tuple(sorted(notes));actual_onsets={t for t,d,p in notes}
    used=tuple(sorted({p for t,d,p in notes}))
    # Prefer the existing pattern for short/ambiguous fragments. An exact match
    # to the existing full voicing preserves the intended arpeggio after cropping.
    voicings=tuple(dict.fromkeys((canonical,used)))
    for pattern in dict.fromkeys((hint,*PATTERNS)):
        step=duration if pattern=='block' else PPQ if pattern in ('quarters','bass_chord','offbeat','alternating_quarters','sustained_bass_beats') else PPQ//2
        varied=TEXTURES[pattern].strokes or pattern in ('group_chords','group_arpeggio','waltz_bass',*ALTERNATING)
        if varied:
            probe=Rhythm(pattern,canonical,gate)
            if actual_onsets!={t for t,d,p in probe.events(duration)}:continue
        else:
            offset=PPQ//2 if pattern=='offbeat' else 0
            if actual_onsets!=set(range(offset,duration,step)):continue
        full_lengths={d for t,d,p in notes if t+d<duration}
        if not varied and pattern not in ('block','sustained_bass_beats') and len(full_lengths)>1:continue
        units={step}
        if varied:
            units.add(PPQ)
            units.update(length*PPQ//2 for _,length in TEXTURES[pattern].strokes)
        gates=(gate,) if pattern in ('block','sustained_bass_beats') else tuple(dict.fromkeys((gate,*(d/unit for d in full_lengths for unit in units),1.0)))
        for pitches in voicings:
            if pattern in ('alberti','bass_chord') and len(pitches)<2:continue
            for candidate_gate in gates:
                if not .05<=candidate_gate<=1:continue
                rhythm=Rhythm(pattern,pitches,candidate_gate)
                if tuple(sorted(rhythm.events(duration)))==actual:return rhythm
    return None


def rhythm_bar(measure,origin=0):
    return origin,measure.ticks,PPQ*4//measure.denominator,beat_spans(measure)


def bar_grid(start,end,project=None):
    if project is None:
        from lingfeng.music.model import Measure
        standard=Measure()
        return tuple(rhythm_bar(standard,a-start) for a in range(start//(4*PPQ)*(4*PPQ),end,4*PPQ))
    starts=project.starts
    return tuple(rhythm_bar(m,a-start) for a,b,m in zip(starts,starts[1:],project.measures) if a<end and b>start)


def clipped_bar_events(rhythm,duration,bars):
    for origin,length,beat,groups in bars:
        for t,d,pitch in rhythm.events(length,beat,groups):
            a=max(0,origin+t);b=min(duration,origin+t+d)
            if a<b:yield a,b-a,pitch


@lru_cache(maxsize=512)
def _recognize_bar(duration,bars,hint,gate,canonical,notes,allowed=tuple(PATTERNS)):
    actual=tuple(sorted(notes));used=tuple(sorted({p for t,d,p in notes}))
    positive_attacks={(t,p) for t,d,p in notes if t>0}
    durations={d for _,d,_ in notes}
    for pattern in dict.fromkeys((hint,*PATTERNS)):
        if pattern not in allowed:continue
        if not notes and pattern!=hint:continue
        step=PPQ if pattern in ('quarters','bass_chord','offbeat','alternating_quarters') else PPQ//2
        lengths={step}
        lengths.update(units*PPQ//2 for _,units in TEXTURES[pattern].strokes)
        if pattern in ALTERNATING or pattern in ('group_chords','group_arpeggio','waltz_bass'):
            for _,_,beat,groups in bars:
                lengths.update((beat,beat//2))
                lengths.update(right-left for left,right in groups)
        for pitches in dict.fromkeys((canonical,used)):
            if not pitches or pattern in ('alberti','bass_chord') and len(pitches)<2:continue
            candidate=Rhythm(pattern,pitches,gate)
            played=tuple(sorted(clipped_bar_events(candidate,duration,bars)))
            if played==actual:return candidate
            if pattern in ('block','sustained_bass_beats'):continue
            # Only the left crop can gain or lose an attack when the gate
            # changes. Mismatched interior pitches/onsets rule out every gate.
            if {(t,p) for t,d,p in played if t>0}!=positive_attacks:continue
            gates={1.0,*(d/unit for d in durations for unit in lengths if .05<=d/unit<=1)}
            for g in sorted(gates-{gate},reverse=True):
                rhythm=Rhythm(pattern,pitches,g)
                if tuple(sorted(clipped_bar_events(rhythm,duration,bars)))==actual:return rhythm
    return None


def analyze(chord,project=None):
    if not recognition_enabled():return None
    if chord.recognition_disabled or chord.custom_rhythm or not chord.recognized:return None
    allowed=supported_patterns(project,chord.start,chord.end)
    if chord.notes is None:
        return Rhythm(chord.pattern,tuple(chord.pitches),chord.gate) if chord.pattern in allowed else None
    if not chord.bar_aligned and chord.pattern in allowed:
        relative=Rhythm(chord.pattern,tuple(chord.pitches),chord.gate)
        if sorted(relative.events(chord.duration))==sorted((n.start,n.duration,n.pitch) for n in chord.notes):
            return relative
    if chord.recognized:
        match=_recognize_bar(chord.duration,bar_grid(chord.start,chord.end,project),chord.pattern,chord.gate,
            tuple(chord.pitches),tuple(sorted((n.start,n.duration,n.pitch) for n in chord.notes)),allowed)
        if match:return match
        if project is not None:
            # A genuine continuous sustain may span bar lines without retriggers.
            match=_recognize(chord.duration,'block',chord.gate,tuple(chord.pitches),tuple(sorted((n.start,n.duration,n.pitch) for n in chord.notes)))
            if match and (match.pattern=='block' or not chord.bar_aligned and match.pattern in allowed):return match
            return None
    return _recognize(chord.duration,chord.pattern,chord.gate,tuple(chord.pitches),
                      tuple(sorted((n.start,n.duration,n.pitch) for n in chord.notes)))


def label(chord,project=None):
    if not recognition_enabled():return ''
    if chord.recognition_disabled:return tr('禁用节奏型识别')
    if not chord.recognized:return tr('未知节奏型')
    if chord.custom_rhythm:return tr('自定义（锁定）')
    rhythm=analyze(chord,project)
    return tr(PATTERNS[rhythm.pattern]) if rhythm else tr('未知节奏型')


def analyze_performed(chord,project=None):
    """Identify the played fragment before replacing a chord's root/quality.

    Unlike region editing, regeneration must not infer a texture from voices
    omitted by the old chord. A lone gated bass pulse is a quarter block here,
    even if it was previously cropped from a bass/chord alternation.
    """
    if not recognition_enabled():return None
    if chord.recognition_disabled or chord.custom_rhythm or not chord.recognized:return None
    if chord.notes is None:return analyze(chord,project)
    if chord.pattern in ALTERNATING:
        match=analyze(chord,project)
        if match and match.pattern in ALTERNATING:return match
    notes=tuple(sorted((n.start,n.duration,n.pitch) for n in chord.notes))
    used=tuple(sorted({n.pitch for n in chord.notes}))
    if not used:return None
    allowed=supported_patterns(project,chord.start,chord.end)
    match=_recognize_bar(chord.duration,bar_grid(chord.start,chord.end,project),chord.pattern,chord.gate,
                         used,notes,allowed)
    if match:return match
    match=_recognize(chord.duration,chord.pattern,chord.gate,used,notes)
    return match if match and match.pattern in allowed else None


def regenerate(chord,start,end,project=None,rhythm=None,*,explicit=False):
    """Rebuild a recognized texture, or explicitly synthesize a chosen pattern.

    The user preference stops inferred rebuilds, including an earlier cached
    match passed by a caller. Explicit creation/pattern commands still generate
    their selected pattern and use real bar boundaries without recognizing MIDI.
    """
    if not recognition_enabled() and not explicit:return None
    if chord.recognition_disabled or not chord.recognized or chord.custom_rhythm:return None
    rhythm=rhythm or (Rhythm(chord.pattern,tuple(chord.pitches),chord.gate) if explicit else analyze(chord,project))
    if rhythm is None:return None
    if project is not None and not supports(rhythm.pattern,project,start):return None
    if project is not None:
        from lingfeng.music.meter import region_at
        end=min(end,region_at(project,start)[1])
    # A rhythmic match alone does not establish a complete chord name. Keep
    # incomplete/custom voicings intact unless they match the declared template.
    if {p%12 for p in rhythm.pitches}!={p%12 for p in chord.pitches}:return None
    result=copy.deepcopy(chord);result.start=start;result.duration=end-start
    result.bar_aligned=True
    result.pattern=rhythm.pattern;result.gate=rhythm.gate
    template=Rhythm(result.pattern,tuple(result.pitches),result.gate)
    result.notes=[Note(t,d,p,result.velocity_for_pitch(p,template.pitches)) for t,d,p in clipped_bar_events(template,result.duration,bar_grid(start,end,project))]
    if explicit:
        result.pattern='block'
        result.bar_aligned=False
    return result


def extend(chord,start,end,rhythm=None):
    """Regenerate the recognized rhythm using its actual pitches and velocities."""
    if not recognition_enabled():return None
    if chord.recognition_disabled:return None
    rhythm=rhythm or analyze(chord)
    if rhythm is None:return None
    result=copy.deepcopy(chord);result.start=start;result.duration=end-start;result.pattern=rhythm.pattern;result.gate=rhythm.gate
    source=chord.render_notes();by_event={(n.start,n.pitch):n for n in source};by_pitch={n.pitch:n for n in source}
    result.notes=[]
    for t,d,pitch in rhythm.events(result.duration):
        old=by_event.get((start+t,pitch));reference=old or by_pitch.get(pitch)
        result.notes.append(Note(t,d,pitch,reference.velocity if reference else chord.velocity_for_pitch(pitch,rhythm.pitches),id=old.id if old else uid()))
    # Keep the compact generated representation only when it is lossless.
    candidate=copy.deepcopy(result);candidate.notes=None
    signature=lambda notes:sorted((n.start,n.duration,n.pitch,n.velocity) for n in notes)
    if signature(candidate.render_notes())==signature(result.render_notes()):return candidate
    return result
