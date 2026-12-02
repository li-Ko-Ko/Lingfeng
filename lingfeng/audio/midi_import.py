"""Read Standard MIDI Files and map source tracks to editable project music."""
from dataclasses import dataclass,field,replace
from collections import defaultdict,deque
from bisect import bisect_left,bisect_right
from pathlib import Path
import struct,copy
from lingfeng.music.model import Note, Chord, Context, Measure, Project, PPQ, uid
from lingfeng.music.note_operations import overwrite_note
from lingfeng.music.tempo import playback_tempo


def first_tempo(data):
    if not data.tempos:
        return 120
    bpm = data.tempos[0][1]
    nearest = round(bpm)
    # MIDI rounds microseconds per quarter to an integer. Recover a written
    # whole-number BPM only when it would encode to exactly the same value.
    if nearest > 0 and round(60_000_000 / nearest) == round(60_000_000 / bpm):
        return nearest
    return bpm


@dataclass
class MidiTrack:
    name:str
    notes:list=field(default_factory=list)
    end:int=0
    percussion:bool=False


@dataclass
class MidiData:
    tracks:list
    tempos:list
    meters:list
    def notes_for(self,indices):return [copy.deepcopy(n) for i in indices for n in self.tracks[i].notes]
    def end_for(self,indices):return max((self.tracks[i].end for i in indices),default=0)

    def default_mapping(self):
        usable=[i for i,track in enumerate(self.tracks) if track.notes]
        mapping={'melody':[],'instrument':[],'chords':[]}
        aliases=(('chords',('chord','harmony','和弦','伴奏')),
                 ('melody',('vocal','voice','人声')),
                 ('instrument',('instrument','ins ','lead','乐器','旋律2','旋律 2','旋律卷帘 2')),
                 ('melody',('melody','旋律')))
        unnamed=[]
        for i in usable:
            if self.tracks[i].percussion:
                mapping.setdefault('drums',[]).append(i)
                continue
            label=self.tracks[i].name.casefold().strip()
            for role,words in aliases:
                if (role=='instrument' and label=='ins') or any(word in label for word in words):
                    mapping[role].append(i);break
            else:unnamed.append(i)
        if unnamed and not mapping['melody']:mapping['melody'].append(unnamed[0])
        return mapping


def read_midi(path):
    data=Path(path).read_bytes()
    if len(data)>32*1024*1024:raise ValueError('MIDI 文件过大。')
    if len(data)<14 or data[:4]!=b'MThd':raise ValueError('不是有效的标准 MIDI 文件。')
    header=struct.unpack('>I',data[4:8])[0]
    if header<6 or header+8>len(data):raise ValueError('MIDI 文件头不完整。')
    kind,count,division=struct.unpack('>HHH',data[8:14])
    if kind not in (0,1) or division==0 or division&0x8000:raise ValueError('仅支持基于 PPQ 的 MIDI Type 0／1 文件。')
    pos=8+header;tracks=[];percussion_tracks=[];tempos={};meters={};total=0
    def tick(value):return (value*PPQ+division//2)//division
    for index in range(count):
        if pos+8>len(data) or data[pos:pos+4]!=b'MTrk':raise ValueError('MIDI 音轨数据不完整。')
        size=int.from_bytes(data[pos+4:pos+8],'big');pos+=8;end=pos+size
        if end>len(data):raise ValueError('MIDI 音轨数据不完整。')
        track=MidiTrack(f'Track {index+1}');drums=[];active=defaultdict(deque);clock=0;running=None;lyrics={}
        def byte():
            nonlocal pos
            if pos>=end:raise ValueError('MIDI 事件不完整。')
            value=data[pos];pos+=1;return value
        def vlq():
            value=0
            for _ in range(4):
                part=byte();value=(value<<7)|(part&127)
                if not part&128:return value
            raise ValueError('MIDI 可变长度数值无效。')
        def finish(key,stop):
            if not active[key]:return
            start,velocity=active[key].popleft();a,b=tick(start),tick(stop)
            if key[0]==9:drums.append(Note(a,max(1,b-a),key[1],velocity))
            elif b>a:track.notes.append(Note(a,b-a,key[1],velocity))
        while pos<end:
            clock+=vlq();status=byte()
            if status<128:
                if running is None:raise ValueError('MIDI running status 无效。')
                pos-=1;status=running
            if status==0xff:
                meta=byte();length=vlq()
                if pos+length>end:raise ValueError('MIDI 元事件不完整。')
                payload=data[pos:pos+length];pos+=length
                if meta==3:track.name=payload.decode('utf-8',errors='replace')
                elif meta==5:lyrics[tick(clock)]=payload.decode('utf-8',errors='replace')
                elif meta==0x51 and length==3:
                    value=int.from_bytes(payload,'big')
                    if value:tempos[tick(clock)]=60_000_000/value
                elif meta==0x58 and length>=2:
                    if payload[1]>7:raise ValueError('MIDI 拍号无效。')
                    meters[tick(clock)]=(payload[0],2**payload[1])
                elif meta==0x2f:break
            elif status in (0xf0,0xf7):
                length=vlq();pos+=length;running=None
                if pos>end:raise ValueError('MIDI SysEx 事件不完整。')
            elif 0x80<=status<=0xef:
                running=status;kind=status&0xf0;channel=status&15;a=byte();b=byte() if kind not in (0xc0,0xd0) else 0
                if a>127 or b>127:raise ValueError('MIDI 数据字节无效。')
                if kind==0x90 and b:active[channel,a].append((clock,b))
                elif kind==0x80 or kind==0x90:finish((channel,a),clock)
            else:raise ValueError('MIDI 事件类型无效。')
        for key in active:
            while active[key]:finish(key,clock)
        track.end=max(tick(clock),max((n.end for n in track.notes),default=0))
        for n in track.notes:
            if n.start in lyrics:n.lyric=lyrics.pop(n.start)
        total+=len(track.notes)+len(drums)
        if total>100000:raise ValueError('MIDI 音符数量过多。')
        if drums:
            drum_end=max(track.end,max(n.end for n in drums))
            if track.notes:
                # Preserve original SMF track indices, including Type 0 files.
                percussion_tracks.append(MidiTrack(track.name+' · GM 10',drums,drum_end,True))
            else:
                track.notes=drums;track.end=drum_end;track.percussion=True
        tracks.append(track);pos=end
    tracks.extend(percussion_tracks)
    if not any(t.notes for t in tracks):raise ValueError('MIDI 文件没有可导入的音符。')
    return MidiData(tracks,sorted(tempos.items()),sorted((t,*v) for t,v in meters.items()))


from lingfeng.music.project_extent import extend_project


def _fragment_measures(data,length,import_meter,meter):
    changes={0:(4,4) if import_meter else meter}
    if import_meter:changes.update({tick:(n,d) for tick,n,d in data.meters if tick<length})
    boundaries=[]
    for tick in sorted(changes):
        if not boundaries or changes[tick]!=changes[boundaries[-1]]:boundaries.append(tick)
    measures=[];tick=index=0
    while tick<length:
        if len(measures)>=1000:raise ValueError('导入后超过 1000 小节。')
        if index+1<len(boundaries) and boundaries[index+1]==tick:index+=1
        n,d=changes[boundaries[index]]
        if n not in range(1,17) or d not in (2,4,8,16):
            raise ValueError('MIDI 拍号超出支持范围：分子 1–16，分母 2／4／8／16。')
        measure=Measure(n,d);tick+=measure.ticks
        if index+1<len(boundaries) and boundaries[index+1]<tick:
            raise ValueError('MIDI 拍号变化不在小节边界，请取消导入拍号后重试。')
        measures.append(measure)
    return measures


def _mapped_notes(data,indices,quantization):
    from lingfeng.music.quantization import quantize_notes
    notes=data.notes_for(indices)
    if any(not 21<=note.pitch<=108 for note in notes):
        raise ValueError('选中音轨含 88 键范围之外的音符，请先在 DAW 中调整音域或选择其它音轨。')
    if quantization:notes=quantize_notes(notes,**quantization)
    rows=defaultdict(list)
    for note in sorted(notes,key=lambda n:(n.start,n.pitch)):
        note.id=uid();note.event_id='';note.lyric=''
        row=rows[note.pitch]
        if row and row[-1].end>note.start:
            first=bisect_right(row,note.start,key=lambda event:event.end)
            last=bisect_left(row,note.end,key=lambda event:event.start)
            row[first:last]=overwrite_note(note,row[first:last])
        else:row.append(note)
    return sorted((note for row in rows.values() for note in row),key=lambda n:(n.start,n.pitch))


def _write_drum_notes(project, notes, start, end):
    """Recognize complete cycles and keep the performed hits, gates and velocities."""
    from lingfeng.music.drums import DrumBlock, DrumHit, outside_interval, recognize_pattern
    from lingfeng.music.drum_styles import DRUM_METERS, TWO_BAR_PATTERNS
    from lingfeng.music.beat_groups import beat_groups
    starts=project.starts
    bars=defaultdict(dict)
    for note in notes:
        bar=bisect_right(starts,note.start)-1
        hit=DrumHit(note.start-starts[bar],note.pitch,note.velocity,note.duration)
        key=(hit.start,hit.pitch)
        previous=bars[bar].get(key)
        if previous is None or hit.velocity>previous.velocity:bars[bar][key]=hit
    blocks=outside_interval(project,project.drum_blocks,start,end)
    lengths=defaultdict(set)
    for key in TWO_BAR_PATTERNS:
        for signature in DRUM_METERS[key]:lengths[signature].add(2)
    for pattern in project.drum_patterns:
        if pattern.bars>1:lengths[pattern.numerator,pattern.denominator].add(pattern.bars)
    bar=bisect_right(starts,start)-1
    while bar<len(project.measures) and starts[bar]<end:
        a,b=starts[bar:bar+2]
        measure=project.measures[bar]
        hits=sorted(bars[bar].values(),key=lambda h:(h.start,h.pitch))
        name=None
        count=1
        signature=measure.numerator,measure.denominator
        for size in sorted(lengths[signature],reverse=True):
            finish=bar+size
            if finish>len(project.measures) or starts[finish-1]>=end:continue
            if any((m.numerator,m.denominator)!=signature or beat_groups(m)!=beat_groups(measure)
                   for m in project.measures[bar+1:finish]):continue
            cycle=[replace(h,start=h.start+(index-bar)*measure.ticks) for index in range(bar,finish)
                   for h in bars[index].values()]
            name=recognize_pattern(project,a,cycle,bars=size)
            if name:
                hits=sorted(cycle,key=lambda h:(h.start,h.pitch))
                count=size
                b=starts[finish]
                break
        if hits and not name:name=recognize_pattern(project,a,hits,bars=1)
        block_start=max(start,a)
        if hits:blocks.append(DrumBlock(block_start,min(end,b)-block_start,name or 'custom',hits=hits,bars=count))
        bar+=count
    project.drum_blocks=sorted(blocks,key=lambda block:block.start)


def project_from_midi(data,mapping,*,import_meter=False,meter=(4,4),quantization=None,context=None,import_tempo=False):
    """Create music at tick zero for the shared insert-at-bar operation."""
    tracks={};length=0
    for role in ('melody','instrument','chords','drums'):
        indices=tuple(mapping.get(role,()))
        if any(type(i) is not int or not 0<=i<len(data.tracks) or not data.tracks[i].notes for i in indices):
            raise ValueError('请选择包含音符的 MIDI 音轨。')
        indices=sorted(set(indices))
        if role=='drums':
            notes=data.notes_for(indices)
            if notes and quantization:
                from lingfeng.music.quantization import quantize_notes
                notes=quantize_notes(notes,**quantization)
        else:notes=_mapped_notes(data,indices,quantization)
        length=max(length,data.end_for(indices),max((note.end for note in notes),default=0))
        tracks[role]=notes
    if not any(tracks.values()):raise ValueError('请选择包含音符的 MIDI 音轨。')
    measures=_fragment_measures(data,length,import_meter,meter)
    bpm=playback_tempo(first_tempo(data)) if import_tempo else 120
    end=sum(measure.ticks for measure in measures)
    key=Context(0,end) if context is None else Context(0,end,context.tonic,context.mode,context.low,context.high)
    project=Project(bpm=bpm,measures=measures,contexts=[key],notes=tracks['melody'],instrument_notes=tracks['instrument'])
    if tracks['chords']:
        project.fill_chord_gaps()
        starts=project.starts
        for note in tracks['chords']:
            index=bisect_right(starts,note.start)-1
            while index<len(project.chords) and project.chords[index].start<note.end:
                chord=project.chords[index]
                a,b=max(chord.start,note.start),min(chord.end,note.end)
                chord.notes.append(Note(a-chord.start,b-a,note.pitch,note.velocity,id=note.id+'@'+chord.id,event_id=note.id))
                index+=1
        project.rescan_harmony()
    if tracks['drums']:_write_drum_notes(project,tracks['drums'],0,end)
    project.validate()
    return project


def _meters(project,data,start,end):
    if start not in project.starts:raise ValueError('覆盖拍号时，请将导入起点放在小节开头。')
    imported={start:(4,4)}
    imported.update({start+t:(n,d) for t,n,d in data.meters if t<end-start})
    changes=sorted(imported);meter_end=start;index=0
    for _ in range(1000):
        if meter_end>=end:break
        while index+1<len(changes) and changes[index+1]<=meter_end:index+=1
        n,d=imported[changes[index]]
        if n not in range(1,17) or d not in (2,4,8,16):raise ValueError('MIDI 拍号超出支持范围：分子 1–16，分母 2／4／8／16。')
        stop=meter_end+PPQ*4*n//d
        if index+1<len(changes) and changes[index+1]<stop:raise ValueError('拍号变化不在新小节边界，请取消覆盖拍号后导入。')
        meter_end=stop
    if meter_end<end:raise ValueError('导入后超过 1000 小节。')
    old=project.starts;events={0:(project.measures[0].numerator,project.measures[0].denominator)}
    for i,m in enumerate(project.measures):
        if i==0 or (m.numerator,m.denominator)!=(project.measures[i-1].numerator,project.measures[i-1].denominator):
            if not start<=old[i]<meter_end:events[old[i]]=(m.numerator,m.denominator)
    events.update(imported)
    restored=project.measures[project.measure_at(meter_end)]
    events[meter_end]=(restored.numerator,restored.denominator)
    changes=sorted(events);goal=max(project.end,end);measures=[];t=0;i=0
    while t<goal:
        while i+1<len(changes) and changes[i+1]<=t:i+=1
        n,d=events[changes[i]]
        if n not in range(1,17) or d not in (2,4,8,16):raise ValueError('MIDI 拍号超出支持范围：分子 1–16，分母 2／4／8／16。')
        stop=t+PPQ*4*n//d
        if i+1<len(changes) and changes[i+1]<stop:raise ValueError('拍号变化不在新小节边界，请取消覆盖拍号后导入。')
        section=project.measures[old.index(t)].section if t in old[:-1] else ''
        measures.append(Measure(n,d,section));t=stop
        if len(measures)>1000:raise ValueError('导入后超过 1000 小节。')
    previous_measures=project.measures
    project.measures=measures
    from lingfeng.music.drums import conform_meter
    def previous_ticks(index,tick):
        bar=min(len(old)-2,bisect_right(old,tick)-1)
        return old[bar+1]-old[bar]
    def previous_measure(index,tick):
        return previous_measures[min(len(old)-2,bisect_right(old,tick)-1)]
    project.drum_blocks=conform_meter(project,project.drum_blocks,previous_ticks,previous_measure)
    last=project.contexts[-1]
    if project.end>last.end:project.contexts.append(Context(last.end,project.end,last.tonic,last.mode))
    # Bar-index layout directives no longer refer to the same measures.
    for key in ('compressions','forced_rows','forced_row_fonts'):project.notation[key]=[]
    project.marks=[0]


def apply_midi(project,data,indices,target,start,overwrite_meter=False,overwrite_tempo=False,quantization=None):
    """Caller uses a transaction; note positions in the other track never shift."""
    indices=sorted(set(indices));notes=data.notes_for(indices);length=data.end_for(indices)
    if not notes or not length:raise ValueError('请选择包含音符的 MIDI 音轨。')
    if target!='drums' and any(not 21<=n.pitch<=108 for n in notes):raise ValueError('选中音轨含 88 键范围之外的音符，请先在 DAW 中调整音域或选择其它音轨。')
    from lingfeng.engraving.lyrics import detach, edit_lyric_track
    track=int(target=='instrument')
    if target!='drums':edit_lyric_track(project,track,detach)
    for n in notes:n.lyric=''
    if quantization:
        from lingfeng.music.quantization import quantize_notes
        notes=quantize_notes(notes,**quantization)
        length=max(length,max(n.end for n in notes))
    end=start+length
    if overwrite_meter:_meters(project,data,start,end)
    else:extend_project(project,end)
    if overwrite_tempo:
        bpm=playback_tempo(first_tempo(data))
        project.bpm=bpm
        project.tempo_unit='1/4'
        project.printed_tempo=None
    if target=='drums':
        for n in notes:n.start+=start
        _write_drum_notes(project,notes,start,end)
        if overwrite_meter:
            from lingfeng.music.meter import splice_chords
            splice_chords(project,0,0)
        project.validate()
        return start,end
    merged=[]
    for n in sorted(notes,key=lambda n:(n.start,n.pitch)):
        # Preserve rearticulation, including slightly overlapping legato notes.
        # A union erased these onsets and could misidentify the whole region as block.
        n.start+=start;n.id=uid();merged=overwrite_note(n,merged)
    if target!='chords':
        remaining=[]
        for n in project.melody_notes(track):
            if n.end<=start or n.start>=end:remaining.append(n);continue
            for a,b in ((n.start,min(n.end,start)),(max(n.start,end),n.end)):
                if b>a:piece=copy.deepcopy(n);piece.start=a;piece.duration=b-a;piece.id=uid();remaining.append(piece)
        project.set_melody_notes(track,sorted(remaining+merged,key=lambda n:(n.start,n.pitch)))
    else:
        remaining=[]
        for c in project.chords:
            if c.end<=start or c.start>=end:remaining.append(c);continue
            if c.start<start:remaining.append(c.clip(c.start,start))
            if c.end>end:remaining.append(c.clip(end,c.end))
        from lingfeng.music.recognition import recognize_block, update_symbol
        cuts=[start]+[t for t in project.starts if start<t<end and not any(n.start<t<n.end for n in merged)]+[end]
        for a,b in zip(cuts,cuts[1:]):
            local=[Note(n.start-a,n.duration,n.pitch,n.velocity) for n in merged if a<=n.start<b]
            if not local:continue
            chord=Chord(a,b-a,notes=local)
            update_symbol(chord,recognize_block([n.pitch for n in local],context=project.context_at(a)))
            remaining.append(chord)
        project.chords=sorted(remaining,key=lambda c:c.start)
    if overwrite_meter or target=='chords':
        from lingfeng.music.meter import splice_chords
        actual=project.harmony_notes()
        splice_chords(project,0,0)
        if target=='chords':project.set_harmony_notes(actual)
    if target=='chords':project.fill_chord_gaps()
    project.validate()
    return start,end
