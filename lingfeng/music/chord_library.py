"""Project chord voicings and reusable rhythms expressed as played voice events."""
from dataclasses import dataclass
from functools import lru_cache

from lingfeng.music.model import Chord, MODES, Note, PATTERNS, PPQ, QUALITIES, SHARP, uid
from lingfeng.music.quality_catalog import QUALITY_LABELS, written_quality
from lingfeng.music.chord_spelling import spell_scale


@dataclass(frozen=True)
class ChordPreset:
    id: str
    name: str
    tags: tuple
    root: int
    quality: str
    bass: int | None
    pitches: tuple
    source_url: str = ''


@dataclass(frozen=True)
class RhythmStroke:
    start: int
    duration: int
    voice: int
    velocity: int = 90


@dataclass(frozen=True)
class RhythmPreset:
    id: str
    name: str
    tags: tuple
    length: int = 0
    voices: int = 1
    events: tuple = ()
    pattern: str = ''
    source_url: str = ''


def load_library(data):
    try:
        data['chord_presets']=[ChordPreset(**dict(p,tags=tuple(p['tags']),pitches=tuple(p['pitches'])))
                               for p in data.get('chord_presets',[])]
        data['chord_rhythm_presets']=[RhythmPreset(**dict(p,tags=tuple(p['tags']),
                                      events=tuple(RhythmStroke(**e) for e in p.get('events',[]))))
                                      for p in data.get('chord_rhythm_presets',[])]
    except (TypeError,KeyError) as exc:
        raise ValueError('工程和弦预设数据无效。') from exc


def _integer(n,low,high):
    return type(n) is int and low<=n<=high


def validate_library(project):
    for rows in (project.chord_presets,project.chord_rhythm_presets):
        ids=set()
        for p in rows:
            if (not isinstance(p.id,str) or not p.id or p.id in ids or ':' in p.id
                    or not isinstance(p.name,str) or not p.name.strip() or '\n' in p.name
                    or any(not isinstance(t,str) or not t.strip() for t in p.tags)
                    or not isinstance(p.source_url,str) or (p.source_url and not p.source_url.startswith('https://'))):
                raise ValueError('工程和弦预设数据无效。')
            ids.add(p.id)
            if isinstance(p,ChordPreset):
                if (not _integer(p.root,0,11) or p.quality not in QUALITIES or not p.pitches
                        or (p.bass is not None and not _integer(p.bass,0,11))
                        or any(not _integer(n,21,108) for n in p.pitches)
                        or tuple(p.pitches)!=tuple(sorted(set(p.pitches)))):
                    raise ValueError('和弦预设音高无效。')
            elif p.pattern:
                if p.pattern not in PATTERNS or p.events:raise ValueError('和弦节奏预设数据无效。')
            elif (not _integer(p.length,1,PPQ*64*1000) or not _integer(p.voices,1,88) or not p.events
                    or any(not _integer(e.start,0,p.length-1) or not _integer(e.duration,1,p.length-e.start)
                           or not _integer(e.voice,0,p.voices-1) or not _integer(e.velocity,1,127) for e in p.events)):
                raise ValueError('和弦节奏预设数据无效。')


def save_preset(project,preset):
    rows=project.chord_presets if isinstance(preset,ChordPreset) else project.chord_rhythm_presets
    for i,old in enumerate(rows):
        if old.id==preset.id:
            rows[i]=preset
            break
    else:rows.append(preset)


def catalog_chord(key,name,tags,root,quality,bass=None,url=''):
    pitches=Chord(0,PPQ,root,quality,bass).pitches
    return ChordPreset(key,name,tuple(tags),root%12,quality,bass,tuple(pitches),url)


LIBRARY_MODES=MODES


def built_in_chords(tonic):
    from lingfeng.platform.chord_preferences import active_quality_codes
    return _library_chords(tonic, active_quality_codes())


@lru_cache(maxsize=12)
def _library_chords(tonic, active):
    """Stack thirds on each scale degree and transpose the result to the requested tonic."""
    rows=[]
    for mode,scale in LIBRARY_MODES.items():
        names=spell_scale(tonic,scale)
        for degree,offset in enumerate(scale):
            root=(tonic+offset)%12
            for size in (3,4):
                intervals=tuple(scale[(degree+2*i)%7]+12*((degree+2*i)//7)-offset for i in range(size))
                q=next(q for q,tones in QUALITIES.items() if intervals==tones)
                numeral=Chord(0,PPQ,root,q).roman(tonic,mode=mode)
                name=f'{mode} · {numeral} · {names[degree].name}{q}'
                tags=[mode,'调内和弦','三和弦' if size==3 else '七和弦']
                if mode=='Ionian' and size==3 and degree in (0,3,4,5):tags.append('流行与舞曲')
                if mode=='Ionian' and size==4 and degree in (0,1,4):tags.append('爵士常用')
                if mode=='Mixolydian' and size==3 and degree in (0,3,6):tags.append('摇滚常用')
                url={'Ionian':'https://www.hooktheory.com/cheat-sheet/key/C/major',
                     'Dorian':'https://www.hooktheory.com/cheat-sheet/key/d/dorian'}.get(mode,'')
                rows.append(catalog_chord(f'mode:{mode}:{degree}:{size}',name,tags,root,q,url=url))
    for symbol,quality in [('II · V/V',''),('II7 · V7/V','7')]:
        root=(tonic+2)%12
        name=spell_scale(tonic,MODES['Ionian'])[1].name
        rows.append(catalog_chord('color:'+symbol,f'Ionian · {symbol} · {name}{quality}',
                                  ('Ionian','副属和弦','色彩和弦'),root,quality,
                                  url='https://api.hooktheory.com/support/musicreference?concept=music-concepts-secondary-chord'))
    for quality in QUALITIES:
        if quality not in active:continue
        tags=['和弦性质']
        if quality in ('5','sus2','sus4'):tags.append('摇滚常用')
        if quality in ('m7','7','maj7','m7b5','9','13'):tags.append('爵士常用')
        rows.append(catalog_chord('quality:'+quality,SHARP[tonic]+written_quality(quality)+' · '+QUALITY_LABELS[quality],
                                  tags,tonic,quality))
    return tuple(rows)


def built_in_rhythms():
    from lingfeng.music.texture_catalog import TEXTURES
    return tuple(RhythmPreset('native:'+key, texture.name,
                              ('内置节奏型', texture.style, texture.source.publisher),
                              pattern=key, source_url=texture.source.url)
                 for key, texture in TEXTURES.items())


def capture_chord(chord,name,tags=()):
    pitches=tuple(sorted({n.pitch for n in chord.render_notes()}))
    if not pitches:raise ValueError('请先选择带音符的和弦块。')
    return ChordPreset(uid(),name,tuple(tags),chord.root%12,chord.quality,chord.bass,pitches)


def capture_rhythm(chord,name,tags=()):
    notes=chord.render_notes()
    if not notes:raise ValueError('请先选择带音符的和弦块。')
    pitches=sorted({n.pitch for n in notes})
    events=tuple(RhythmStroke(n.start-chord.start,n.duration,pitches.index(n.pitch),n.velocity) for n in notes)
    return RhythmPreset(uid(),name,tuple(tags),chord.duration,len(pitches),events)


def capture_bar_rhythm(project,chord,name,tags=()):
    """Make a reusable whole-bar template; retain any incomplete repetition in full."""
    from lingfeng.music.cycles import bar_signatures, complete_bar_range, complete_cycle
    from dataclasses import replace
    first,end=complete_bar_range(project,chord.start,chord.end)
    rhythm=capture_rhythm(chord,name,tags)
    events=[(chord.start+e.start,chord.start+e.start+e.duration,(e.voice,e.velocity)) for e in rhythm.events]
    period,count=complete_cycle(bar_signatures(project,first,end,events))
    length=project.starts[first+period]-chord.start
    # RhythmPreset represents gates inside one cycle. Keep the full phrase if
    # shortening would truncate a held voice at a repetition boundary.
    if count>1 and any(e.start<length<e.start+e.duration for e in rhythm.events):
        period,count,length=end-first,1,chord.duration
    kept=tuple(replace(e,duration=min(e.duration,length-e.start)) for e in rhythm.events if e.start<length)
    return replace(rhythm,length=length,events=kept),period,count


def render_rhythm(preset,pitches,duration):
    """Map source voice ranks to the target voicing; repeat and trim at its right edge."""
    targets=[[] for _ in range(preset.voices)]
    for i,pitch in enumerate(pitches):
        rank=round(i*(preset.voices-1)/max(1,len(pitches)-1))
        targets[rank].append(pitch)
    for rank,row in enumerate(targets):
        if not row:row.append(pitches[round(rank*(len(pitches)-1)/max(1,preset.voices-1))])
    attacks={}
    for base in range(0,duration,preset.length):
        for e in preset.events:
            tick=base+e.start
            if tick>=duration:continue
            length=min(e.duration,duration-tick)
            for pitch in targets[e.voice]:
                old=attacks.get((tick,pitch))
                if old:
                    old.duration=max(old.duration,length)
                    old.velocity=max(old.velocity,e.velocity)
                else:attacks[tick,pitch]=Note(tick,length,pitch,e.velocity)
    notes=sorted(attacks.values(),key=lambda n:(n.start,n.pitch))
    previous={}
    for n in notes:
        old=previous.get(n.pitch)
        if old and old.end>n.start:old.duration=n.start-old.start
        previous[n.pitch]=n
    return notes


def apply_preset(project,chord_id,preset):
    chord=next((c for c in project.chords if c.id==chord_id),None)
    if chord is None:raise ValueError('请选择目标和弦块。')
    if isinstance(preset,ChordPreset):
        old=capture_rhythm(chord,'') if chord.render_notes() else None
        chord.root=48+preset.root
        chord.root_accidental=None
        chord.quality=preset.quality
        chord.bass=preset.bass
        chord.octave=0
        chord.marked=chord.recognition_disabled=False
        chord.recognized=True
        chord.instrument_symbol_preference=None
        chord.notes=(render_rhythm(old,preset.pitches,chord.duration) if old else
                     [Note(0,chord.duration,p,chord.velocity) for p in preset.pitches])
    else:
        if not chord.render_notes():raise ValueError('请先选择带音符的和弦块。')
        pitches=sorted({n.pitch for n in chord.render_notes()})
        if preset.pattern:
            from lingfeng.music.rhythm import Rhythm,bar_grid,clipped_bar_events,supports
            if not supports(preset.pattern,project,chord.start,chord.end):raise ValueError('该节奏型不支持目标小节的拍号。')
            events=clipped_bar_events(Rhythm(preset.pattern,tuple(pitches),chord.gate),chord.duration,
                                      bar_grid(chord.start,chord.end,project))
            chord.notes=[Note(t,d,p,chord.velocity_for_pitch(p,pitches)) for t,d,p in events]
            chord.pattern='block'
            chord.bar_aligned=False
            chord.custom_rhythm=False
        elif preset.events:
            chord.notes=render_rhythm(preset,pitches,chord.duration)
            chord.custom_rhythm=True
        else:raise ValueError('该条目仅提供来源资料。')
