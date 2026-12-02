"""Operations on chord regions, independent of any particular piano-roll view."""
import copy
from dataclasses import dataclass
from lingfeng.music.model import Chord, Note, PATTERNS, QUALITIES, PPQ, uid
from lingfeng.platform.i18n import tr
from lingfeng.platform.chord_preferences import display_context, relative_major_enabled

from lingfeng.music.quality_catalog import QUALITY_LABELS, written_quality
QUALITY_ORDER=list(QUALITIES)


def set_quality_order(order):
    order=order if isinstance(order,(list,tuple)) else []
    QUALITY_ORDER[:]=list(dict.fromkeys(q for q in order if isinstance(q,str) and q in QUALITIES))+[q for q in QUALITIES if q not in order]


def quality_items():
    from lingfeng.platform.chord_preferences import active_quality_codes
    active = active_quality_codes()
    order = dict.fromkeys((*QUALITY_ORDER, *QUALITIES))
    return [(q,(written_quality(q) or 'M')+' · '+tr(QUALITY_LABELS[q])) for q in order if q in active]


def written_intervals(quality):
    from lingfeng.music.chord_spelling import QUALITY_DEGREES
    counts={};result={}
    for degree,offset in zip(QUALITY_DEGREES[quality],QUALITIES[quality]):
        occurrence=counts.get(degree,0)
        counts[degree]=occurrence+1
        result[degree,occurrence]=offset
    return result


def quality_voicing(chord,value,pitches):
    """Replace written chord degrees while retaining the performed registers."""
    old=written_intervals(chord.quality);new=written_intervals(value)
    pitches=tuple(sorted(set(pitches)));lowest=min(pitches)
    bass_pc=chord.root%12 if chord.bass is None else chord.bass%12
    bass=lowest if lowest%12==bass_pc else None
    # A repeated root above the bass establishes the upper chord register.
    # Rootless voicings derive that register from their written chord degrees.
    upper=[p for p in pitches if p!=bass]
    roots=[p for p in upper if p%12==chord.root%12]
    anchors=[p-offset for p in upper for offset in old.values() if (p-chord.root)%12==offset%12]
    root=min(roots or anchors or [lowest-(lowest-chord.root)%12])
    result=[];present=set()
    for pitch in pitches:
        if pitch==bass:
            result.append(pitch)
            continue
        degree=next((d for d,offset in old.items() if (pitch-chord.root)%12==offset%12),None)
        if degree is None:result.append(pitch)
        elif degree in new:
            result.append(pitch+new[degree]-old[degree]);present.add(degree)
    for degree,offset in new.items():
        if degree not in present:result.append(root+offset)
    return tuple(sorted(set(result)))


def chord_edit_state(chord, project=None):
    """Return the performed symbol and a voicing only if its scanned bass occurs above."""
    from lingfeng.music.recognition import recognize_block
    from lingfeng.platform.chord_preferences import chord_scan_ranges
    if chord.marked or chord.recognition_disabled or not chord.recognized:
        return None, ()
    pitches = {note.pitch for note in chord.render_notes()}
    context = project.context_at(chord.start) if project is not None else None
    preferred = (chord.root % 12, chord.quality)
    matches = recognize_block(pitches, preferred, context=context, flat=chord.flat)
    if not matches:
        return None, ()
    symbol = next((c for c in matches if (c.root, c.quality) == preferred), matches[0])
    if symbol.bass_unknown:
        return symbol, ()
    bass_pc = symbol.root if symbol.bass is None else symbol.bass
    bass_low, bass_high, upper_low, upper_high = chord_scan_ranges()
    if not any(upper_low <= pitch <= upper_high and pitch % 12 == bass_pc for pitch in pitches):
        return symbol, ()
    bass = min(pitch for pitch in pitches if bass_low <= pitch <= bass_high and pitch % 12 == bass_pc)
    return symbol, tuple(sorted(pitch for pitch in pitches if pitch >= bass))


def can_edit_chord_symbol(chord, project=None):
    symbol, _ = chord_edit_state(chord, project)
    return symbol is not None


def can_edit_chord_bass(chord, project=None):
    _, voicing = chord_edit_state(chord, project)
    return bool(voicing)


can_edit_chord_root = can_edit_chord_bass


def _use_edit_symbol(chord, symbol):
    from lingfeng.music.recognition import update_symbol
    if chord.notes is None and (symbol.root, symbol.quality, symbol.bass) != (chord.root % 12, chord.quality, chord.bass):
        chord.materialize()
    update_symbol(chord, [symbol])


def change_quality(chord, value, project=None, regenerate_notes=True, chord_start=60):
    """Revoice the played upper attacks without deriving an accompaniment pattern."""
    from lingfeng.platform.chord_preferences import chord_scan_ranges
    if value not in QUALITIES:raise ValueError(tr('无效的和弦性质。'))
    symbol, bass_voicing = chord_edit_state(chord, project)
    if symbol is None:return
    _use_edit_symbol(chord, symbol)
    if not bass_voicing:
        from lingfeng.music.block_accompaniment import block_notes
        chord.quality=value
        chord.bass=None
        chord.bass_unknown=False
        chord.pattern='block'
        chord.custom_rhythm=chord.bar_aligned=False
        chord.instrument_symbol_preference=None
        chord.notes=block_notes(chord,project)
        return
    if chord.quality==value:return
    chord.materialize()
    old, new = written_intervals(chord.quality), written_intervals(value)
    if old==new:
        chord.quality=value
        return
    bass_low, bass_high, _, _ = chord_scan_ranges()
    bass_pc = (chord.root if chord.bass is None else chord.bass) % 12
    pitches = sorted({note.pitch for note in chord.notes})
    basses = {pitch for pitch in pitches if bass_low <= pitch <= bass_high}
    # Compact legacy blocks may have moved both voices by several octaves.
    if not basses and pitches and pitches[0]%12 == bass_pc:
        if chord.bass is not None or any(p%12==bass_pc for p in pitches[1:]):
            basses.add(pitches[0])
    upper = [p for p in pitches if p not in basses]
    register = chord_start if all(chord_start <= p < chord_start+12 for p in upper) else min(upper,default=chord_start)
    register = min(register,97)
    pulses = {}
    rewritten = []
    added = new.keys() - old.keys()
    for note in chord.notes:
        if note.pitch in basses:
            rewritten.append(note)
            continue
        interval = (note.pitch-chord.root)%12
        degree = next((key for key,offset in old.items() if offset%12==interval),None)
        # In a struck chord the root is a useful duration/velocity reference.
        if note.start not in pulses or interval==0:
            pulses[note.start] = note
        if degree is None:
            rewritten.append(note)
        elif degree in new:
            moved=copy.copy(note);moved.pitch+=new[degree]-old[degree]
            rewritten.append(moved)
    for start, source in pulses.items():
        for key in sorted(added):
            pitch = register + (chord.root+new[key]-register)%12
            rewritten.append(Note(start,source.duration,pitch,source.velocity))
    chord.notes=[]
    latest={}
    for note in sorted(rewritten,key=lambda n:(n.start,n.pitch)):
        previous=latest.get(note.pitch)
        if previous and previous.start==note.start:
            previous.duration=max(previous.duration,note.duration)
            continue
        if previous and previous.end>note.start:
            previous.duration=note.start-previous.start
        chord.notes.append(note)
        latest[note.pitch]=note
    chord.quality=value
    if regenerate_notes and bass_voicing and chord.bass is not None:
        _replace_bass_voice(chord,chord.root%12,bass_voicing)


def _replace_bass_voice(chord,bass,pitches):
    if bass!=(chord.root%12 if chord.bass is None else chord.bass%12):chord.materialize()
    if chord.notes and pitches:
        lowest=min(pitches)
        upper=min((p for p in pitches if p>lowest),default=109)
        target=lowest-lowest%12+bass
        if target>=upper:target-=12
        if target<21:raise ValueError(tr('变换后的音符超出 88 键范围。'))
        for note in chord.notes:
            if note.pitch==lowest:note.pitch=target
    chord.bass=None if bass==chord.root%12 else bass


def replace_bass(chord,bass,project=None):
    """Replace the scanned bass only when its pitch class also sounds in the upper register."""
    if bass not in range(12):raise ValueError(tr('无效的低音。'))
    symbol, voicing = chord_edit_state(chord, project)
    if not voicing:return
    _use_edit_symbol(chord, symbol)
    _replace_bass_voice(chord,bass,voicing)


def invert_chord(chord,index,project=None):
    symbol, voicing = chord_edit_state(chord, project)
    if not voicing:return
    tones=QUALITIES[symbol.quality]
    if not 0<=index<len(tones):raise ValueError(tr('无效的和弦转位。'))
    _use_edit_symbol(chord, symbol)
    _replace_bass_voice(chord,(chord.root+tones[index])%12,voicing)


def change_root(chord,target,project=None,regenerate_notes=True):
    """Transpose the performance; reset a separately editable bass to root position."""
    if target not in range(12):raise ValueError(tr('无效的和弦根音。'))
    symbol, voicing = chord_edit_state(chord, project)
    if not voicing:return
    _change_root(chord,target,symbol,voicing)


def _change_root(chord,target,symbol,voicing):
    _use_edit_symbol(chord, symbol)
    if target!=chord.root%12 or chord.bass not in (None,chord.root%12):chord.materialize()
    delta=target-chord.root%12
    if chord.notes is not None:
        for note in chord.notes:note.pitch+=delta
    if delta:chord.root_accidental=None
    chord.root=48+target
    _replace_bass_voice(chord,target,[p+delta for p in voicing])


def chord_contexts(project,chord,*,roll=False):
    result=[]
    for context in project.contexts:
        if context.start>=chord.end or context.end<=chord.start:continue
        if roll:context=display_context(context)
        if not result or (context.tonic,context.mode)!=(result[-1].tonic,result[-1].mode):result.append(context)
    if result:return result
    context=project.context_at(chord.start)
    return [display_context(context) if roll else context]


def roman_label(project,chord,flat=None,*,roll=False):
    # Slash remains reserved for a bass note; arrows mark temporal key changes.
    if flat is None:flat=chord.flat
    # The lane and its recognition menu use the written root at the block onset,
    # even when the Roman numeral is relative to a different tonic.
    root_context=project.context_at(chord.start) if roll else None
    labels=[]
    for c in chord_contexts(project,chord,roll=roll):
        label=chord.roman(c.tonic,flat,c.mode,root_context=root_context)
        if not (roll and relative_major_enabled() and labels and labels[-1]==label):
            labels.append(label)
    return ' → '.join(labels)


def contextual_chord_name(project,chord,context=None):
    from lingfeng.music.chord_spelling import tone_for
    if chord.empty:return 'N.C.'
    symbol=chord.display_symbol
    if symbol is None:return tr('未识别')
    context=context or project.context_at(chord.start)
    label=tone_for(symbol.root,context,chord).name+written_quality(symbol.quality)
    if symbol.bass_unknown:label+='/?'
    elif symbol.bass is not None:label+='/'+tone_for(symbol.bass,context,chord).name
    return label


def chord_pitch_name(project,chord,pitch,context=None):
    from lingfeng.music.chord_spelling import tone_for
    return tone_for(pitch,context or project.context_at(chord.start),chord).pitch_name(pitch)


def chord_degree_text(project,chord,pitch,context=None,unicode=True):
    from lingfeng.music.chord_spelling import degree_label
    return degree_label(pitch,context or project.context_at(chord.start),chord,unicode)


def chord_details(project,chord,tick=None,compact=False,*,roll=False):
    """Actual voicing, its scale degrees, and the lowest performed pitch."""
    from html import escape
    from lingfeng.platform.i18n import tr
    if compact:return compact_chord_details(project,chord,roll=roll)
    pitches=sorted({n.pitch for n in chord.render_notes()})
    heading=escape(roman_label(project,chord,chord.flat,roll=roll)+' · '+contextual_chord_name(project,chord))
    if not pitches:return '<b>'+heading+'</b><br>'+tr('空白和弦区间，尚无音符。')
    lines=['<b>'+heading+'</b>']
    for context in chord_contexts(project,chord,roll=roll):
        tonic=context.tonic
        rows=' · '.join(escape(chord_degree_text(project,chord,p,context)+' = '+chord_pitch_name(project,chord,p,context)) for p in pitches)
        bass=pitches[0];bass_text=escape(chord_degree_text(project,chord,bass,context)+' = '+chord_pitch_name(project,chord,bass,context))
        mode='' if roll and relative_major_enabled() else ' · '+context.mode
        lines.extend(['<b>'+escape('1 = '+chord_pitch_name(project,chord,tonic,context)+mode)+'</b>',tr('和弦音')+'：'+rows,tr('实际低音')+'：'+bass_text])
    return '<br>'.join(lines)


def compact_chord_details(project,chord,*,roll=False):
    """Creation hints: actual pitch classes, ordered and numbered by the chord."""
    from html import escape
    from lingfeng.music.chord_spelling import QUALITY_DEGREES, tone_for, Tone, accidental, NATURALS
    from lingfeng.music.model import QUALITIES, MAJOR
    from lingfeng.ui.theme import roll_pitch_name
    pitches=sorted({n.pitch for n in chord.render_notes()})
    title=escape(roman_label(project,chord,chord.flat,roll=roll)+' · '+contextual_chord_name(project,chord))
    if not pitches:return '<b>'+title+'</b><br>'+tr('空白和弦区间，尚无音符。')
    pcs=list(dict.fromkeys(p%12 for p in pitches));parts=['<b>'+title+'</b>']
    for context in chord_contexts(project,chord,roll=roll):
        mode='' if roll and relative_major_enabled() else ' · '+context.mode
        parts.append('<div style="margin-top:6px"><b>'+escape('1 = '+roll_pitch_name(context.tonic)+mode)+'</b></div>')
        names=[]
        if chord.recognized and not chord.marked:
            root=tone_for(chord.root,context,chord)
            for offset,degree in zip(QUALITIES[chord.quality],QUALITY_DEGREES[chord.quality]):
                pc=(chord.root+offset)%12
                if pc not in pcs:continue
                letter=(root.letter+degree-1)%7
                name=Tone(letter,accidental(pc,NATURALS[letter])).name
                alter=offset-(MAJOR[(degree-1)%7]+12*((degree-1)//7))
                label=('#'*alter if alter>0 else 'b'*-alter)+str(degree)
                names.append(escape(label+': '+name))
        else:
            names=[escape(tone_for(pc,context).name) for pc in pcs]
        parts.append('<table cellspacing="0" cellpadding="3"><tr><td>'+escape(tr('和弦音'))+'</td><td>'+' &nbsp; '.join(names)+'</td></tr><tr><td>'+escape(tr('实际低音'))+'</td><td>'+escape(tone_for(pitches[0],context,chord if chord.recognized else None).name)+'</td></tr></table>')
    return ''.join(parts)


def blank_chord(project, tick, length='auto'):
    if not 0<=tick<project.end:return None
    bar=project.measure_at(tick)
    if length=='auto':end=min([project.starts[bar+1]]+[c.start for c in project.chords if c.start>tick])
    else:
        unit,count=length.split(':');count=int(count)
        if count<1:raise ValueError(tr('和弦结构范围无效。'))
        if unit=='beats':end=tick+count*PPQ*4//project.measures[bar].denominator
        elif unit=='bars':
            # Preserve the offset inside the starting bar, including meter changes.
            end=tick+sum(m.ticks for m in project.measures[bar:bar+count])
        else:raise ValueError(tr('和弦结构范围无效。'))
    from lingfeng.music.meter import region_at
    end=min(project.end,end,region_at(project,tick)[1])
    return Chord(tick,end-tick,project.context_at(tick).tonic,notes=[],recognized=False)


def pattern_template(chord):
    """Return a canonical generator only when it preserves the performed events."""
    from lingfeng.music.rhythm import analyze, extend
    rhythm=analyze(chord)
    if rhythm is None:return None
    result=extend(chord,chord.start,chord.end,rhythm)
    return result if result.notes is None else None


def can_merge_chords(chords,project=None):
    ordered=sorted(chords,key=lambda c:c.start)
    if any(c.recognition_disabled for c in ordered):return False
    if project and ordered:
        from lingfeng.music.meter import region_at
        if ordered[-1].end>region_at(project,ordered[0].start)[1]:return False
    return len(ordered)>1 and all(a.end==b.start for a,b in zip(ordered,ordered[1:]))


def split_chords(project,ids):
    from lingfeng.music.note_operations import can_split
    selected=[c for c in project.chords if c.id in ids]
    if not can_split(selected):raise ValueError(tr('二等分后的音符不能短于 1/64；三连音不能短于 1/64 三连音。'))
    notes=project.harmony_notes();cuts=[];result=[]
    for c in selected:
        mid=c.start+c.duration//2
        cuts.append(mid)
        result.extend([c.clip(c.start,mid),c.clip(mid,c.end)])
    project.chords=sorted([c for c in project.chords if c.id not in ids]+result,key=lambda c:c.start)
    project.set_harmony_notes(_cut_events(notes,cuts))
    return {c.id for c in result}


def _cut_events(notes,cuts):
    """Explicit splits rearticulate only at the requested cut, not every region."""
    result=[]
    for note in notes:
        points=[note.start]+sorted(t for t in cuts if note.start<t<note.end)+[note.end]
        for index,(a,b) in enumerate(zip(points,points[1:])):
            part=copy.copy(note);part.start=a;part.duration=b-a
            if index:part.id=uid();part.event_id=''
            result.append(part)
    return result


def merge_chords(project,ids):
    selected=sorted((c for c in project.chords if c.id in ids),key=lambda c:c.start)
    if not can_merge_chords(selected,project):raise ValueError(tr('只能合并同一拍号区间内相邻的和弦。'))
    notes=project.harmony_notes()
    result=copy.deepcopy(selected[0]);result.duration=selected[-1].end-result.start
    result.custom_rhythm=any(c.custom_rhythm for c in selected)
    project.chords=sorted([c for c in project.chords if c.id not in ids]+[result],key=lambda c:c.start)
    project.set_harmony_notes(notes)
    return {result.id}


def split_at_position(project,tick):
    chord=project.chord_at(tick)
    if not chord or not chord.start<tick<chord.end:raise ValueError(tr('定位线必须位于和弦内部。'))
    notes=project.harmony_notes();pieces=[chord.clip(chord.start,tick),chord.clip(tick,chord.end)]
    project.chords=sorted([c for c in project.chords if c.id!=chord.id]+pieces,key=lambda c:c.start)
    project.set_harmony_notes(_cut_events(notes,[tick]))
    return {c.id for c in pieces}


def move_chords(project,ids,delta):
    session=ChordMoveSession.capture(project,ids)
    session.apply(project,delta)


def can_move_horizontal(project,chords):
    from lingfeng.music.meter import region_at
    return bool(chords) and len({region_at(project,c.start) for c in chords})==1


@dataclass
class ChordMoveSession:
    """Unclipped originals live only while this chord selection is being moved."""
    chords:list
    bounds:tuple
    delta:int=0

    @property
    def ids(self):return {c.id for c in self.chords}

    @classmethod
    def capture(cls,project,ids):
        from lingfeng.music.meter import region_at
        selected=[c for c in project.chords if c.id in ids]
        if not can_move_horizontal(project,selected):raise ValueError(tr('只能左右移动同一连续拍号区间内的和弦。'))
        return cls(copy.deepcopy(selected),region_at(project,selected[0].start))

    def extents(self):
        result=copy.deepcopy(self.chords)
        for c in result:c.start+=self.delta
        return result

    def apply(self,project,delta,bounds=None):
        from lingfeng.music.meter import moved_chord
        bounds=bounds or self.bounds
        if bounds[2]!=self.bounds[2]:raise ValueError(tr('目标拍号与来源和弦不匹配。'))
        results=[moved_chord(project,c,c.start+self.delta+delta,bounds) for c in self.chords]
        project.chords=[c for c in project.chords if c.id not in self.ids]
        for c in results:
            if c is not None:project.put_chord(c)


def diatonic_chord(chord,context,steps,project=None):
    """Move within the local scale, adapt quality and replace bass by the new root."""
    from lingfeng.music.model import MODES
    from lingfeng.music.note_operations import scale_index, scale_pitch
    symbol, voicing = chord_edit_state(chord, project)
    if not voicing:raise ValueError(tr('调内移动要求和弦属性可识别，且全部和弦音都在当前调式内。'))
    chord=copy.deepcopy(chord)
    _use_edit_symbol(chord, symbol)
    pitches=chord.pitches if chord.notes is None else [n.pitch for n in chord.notes]
    tones=[chord.root+i for i in QUALITIES[chord.quality]]
    if chord.recognition_disabled or not chord.recognized or any((p-context.tonic)%12 not in MODES[context.mode] for p in [*tones,*pitches]):
        raise ValueError(tr('调内移动要求和弦属性可识别，且全部和弦音都在当前调式内。'))
    move=lambda p:scale_pitch(scale_index(p,context)+steps,context)
    root=move(chord.root);intervals={(move(chord.root+i)-root)%12 for i in QUALITIES[chord.quality]}
    quality=next((q for q,t in QUALITIES.items() if {i%12 for i in t}==intervals),None)
    if quality is None:raise ValueError(tr('移动后的和弦性质暂不支持识别。'))
    result=chord
    if steps or chord.bass not in (None,chord.root%12):result.materialize()
    if result.notes is not None:
        for n in result.notes:n.pitch=move(n.pitch)
    if root%12!=chord.root%12:result.root_accidental=None
    result.root=48+root%12;result.quality=quality
    _replace_bass_voice(result,root%12,[move(p) for p in voicing])
    if any(not 21<=n.pitch<=108 for n in result.render_notes()):raise ValueError(tr('变换后的音符超出 88 键范围。'))
    return result


def can_move_diatonic(project,chords,steps):
    if not chords:return False
    try:
        for c in chords:diatonic_chord(c,project.context_at(c.start),steps,project)
    except ValueError:return False
    return True


def chord_for_degree(project, old, degree, size, generation=None):
    """Build a root-position chord by stacking scale thirds at the region start."""
    from lingfeng.music.note_operations import scale_pitch
    from lingfeng.music.block_accompaniment import block_notes
    from lingfeng.platform.chord_preferences import default_velocity

    context = project.context_at(old.start)
    index = degree - 1
    if relative_major_enabled():
        from lingfeng.music.model import MAJOR, MODE_MAJOR_OFFSETS
        index = (index - MAJOR.index(MODE_MAJOR_OFFSETS[context.mode])) % 7
    root = scale_pitch(index, context)
    intervals = tuple(scale_pitch(index + 2 * i, context) - root for i in range(size))
    quality = next(q for q, tones in QUALITIES.items() if tones == intervals)
    chord = copy.copy(old)
    chord.root = 48 + root % 12
    chord.root_accidental = None
    chord.quality = quality
    chord.bass = None
    chord.notes = None
    chord.recognized = True
    chord.recognition_disabled = chord.marked = chord.custom_rhythm = False
    chord.instrument_symbol_preference = None
    if old.notes == []:
        chord.velocity = default_velocity('harmony')

    chord.pattern = 'block'
    chord.bar_aligned = False
    chord.bass_unknown = False
    generation = generation or {}
    chord.gate = generation.get('gate', round(old.gate * 100)) / 100
    layers = {key: generation[key] for key in ('bass_start', 'chord_start', 'bass_rhythm', 'chord_rhythm')
              if key in generation}
    chord.notes = block_notes(chord, project, **layers)
    return chord


@dataclass
class ChordClipboard:
    chords:list
    meters:tuple=()

    @classmethod
    def capture(cls,chords,project=None):
        from lingfeng.music.meter import signature
        ordered=sorted(chords,key=lambda c:c.start)
        return cls(copy.deepcopy(ordered),tuple(signature(project,c.start) if project else (4,4) for c in ordered)) if ordered else None

    def can_paste(self,project,tick):
        return bool(self.chords) and type(tick) is int and 0<=tick<=project.end

    def paste(self,project,tick,*,packed=True):
        """Paste actual MIDI, stopping at the destination meter region's end.

        Chord selections are packed in order. Range clips already store relative
        starts and can retain their gaps with ``packed=False``. Neither path
        regenerates notes when the source and destination meters differ.
        """
        from lingfeng.music.meter import region_at
        if not self.can_paste(project,tick):return set()
        limit=min(project.end,region_at(project,tick)[1]);cursor=tick
        ids=set();event_ids={}
        for old in self.chords:
            start=cursor if packed else tick+old.start
            if start>=limit:break
            duration=min(old.duration,limit-start)
            if duration<=0:continue
            # Copy the performed music, including non-default voicings and
            # per-note dynamics. Pattern recognition must not rewrite a copy.
            c=copy.deepcopy(old);c.materialize();c.id=uid();c.start=start;c.duration=duration
            c.notes=[n for n in c.notes if n.start<duration]
            for n in c.notes:
                n.duration=min(n.duration,duration-n.start);n.id=uid()
                # Keep cross-region sustains inside this copy, with a new
                # identity independent of the source and every earlier paste.
                if n.event_id:n.event_id=event_ids.setdefault(n.event_id,uid())
            project.put_chord(c);ids.add(c.id);cursor=c.end
        return ids


def can_apply_pattern(project,chords,pattern):
    from lingfeng.music.meter import signature
    from lingfeng.music.rhythm import supports
    return (bool(chords) and all(c.recognized and not c.recognition_disabled for c in chords)
            and len({signature(project,c.start) for c in chords})==1
            and all(supports(pattern,project,c.start,c.end) for c in chords))


def set_chord_velocity(chord,value):
    """Change dynamics at chord level, retaining every performed note identity."""
    if type(value) is not int or not 1<=value<=127:raise ValueError(tr('MIDI 力度必须为 1–127。'))
    chord.velocity=value
    if chord.notes is not None:
        for n in chord.notes:n.velocity=value
    return chord


def change_chords(project, ids, command, *, generation=None):
    selected=[c for c in project.chords if c.id in ids]
    if command.startswith('degree_chord:'):
        _, degree, size = command.split(':')
        degree, size = int(degree), int(size)
        if degree not in range(1, 8) or size not in (3, 4):
            raise ValueError(tr('和弦音级快捷键参数无效。'))
        replacements = {c.id: chord_for_degree(project, c, degree, size, generation) for c in selected}
        project.chords = [replacements.get(c.id, c) for c in project.chords]
        return
    if command.startswith('recognition_source:'):
        value=command.split(':',1)[1]
        sources={'default':None,'1':True,'0':False}
        if value not in sources:raise ValueError(tr('和弦识别参数无效。'))
        for c in selected:c.include_instrument_in_recognition=sources[value]
        project.rescan_instrument_recognition(selected)
        return
    if command.startswith('velocity:'):
        value=int(command.split(':',1)[1])
        for c in selected:set_chord_velocity(c,value)
        return
    if command.startswith('recognition:'):
        from lingfeng.music.recognition import set_recognition_disabled
        disabled=command.split(':',1)[1]=='1'
        for c in selected:set_recognition_disabled(c,disabled,project)
        return
    if command.startswith('pattern:'):
        from lingfeng.music.rhythm import regenerate, Rhythm
        pattern=command.split(':',1)[1]
        if not can_apply_pattern(project,selected,pattern):
            raise ValueError(tr('更改节奏型要求所选和弦均可识别、拍号相同，且支持该节奏型。'))
        replacements={}
        for old in selected:
            c=copy.deepcopy(old);c.custom_rhythm=False;c.pattern=pattern
            replacements[c.id]=regenerate(c,c.start,c.end,project,Rhythm(pattern,tuple(c.pitches),c.gate),explicit=True)
        for c in selected:
            result=replacements[c.id]
            c.custom_rhythm=False;c.pattern='block';c.bar_aligned=False;c.notes=result.notes
        return
    if command=='delete':project.chords=[c for c in project.chords if c.id not in ids];return
    if command.startswith('custom:'):
        enabled=command.split(':')[1]=='1'
        for c in selected:
            if enabled:c.materialize()
            c.custom_rhythm=enabled
        return
    if command.startswith('diatonic:'):
        replacements={c.id:diatonic_chord(c,project.context_at(c.start),int(command.split(':')[1]),project) for c in selected}
        project.chords=[replacements.get(c.id,c) for c in project.chords];return
    if command.startswith('root_step:'):
        if not selected:raise ValueError(tr('更换根音要求所选和弦属性均可识别。'))
        replacements={}
        step=int(command.split(':')[1])
        for c in selected:
            symbol, voicing = chord_edit_state(c,project)
            if not voicing:raise ValueError(tr('更换根音要求所选和弦属性均可识别。'))
            result=copy.deepcopy(c)
            _change_root(result,(symbol.root+step)%12,symbol,voicing)
            if any(not 21<=n.pitch<=108 for n in result.render_notes()):raise ValueError(tr('变换后的音符超出 88 键范围。'))
            replacements[c.id]=result
        project.chords=[replacements.get(c.id,c) for c in project.chords];return
    if command.startswith('transpose:'):
        delta=int(command.split(':')[1])
        if any(not 21<=n.pitch+delta<=108 for c in selected for n in c.render_notes()):raise ValueError('移调后的音符超出 88 键范围。')
        for c in selected:
            c.materialize()
            c.pattern='block';c.bar_aligned=False;c.custom_rhythm=False
            for n in c.notes:n.pitch+=delta
            if not c.marked:
                if delta%12:c.root_accidental=None
                c.root=48+(c.root+delta)%12
                if c.bass is not None:c.bass=(c.bass+delta)%12
        return
    if len(selected)!=1:return
    c=selected[0]
    kind,value=command.split(':',1)
    if kind=='quality':change_quality(c,value,project,chord_start=(generation or {}).get('chord_start',60))
    elif kind=='root':
        change_root(c,int(value),project)
    elif kind=='bass':replace_bass(c,int(value),project)
    elif kind=='inversion':invert_chord(c,int(value),project)
