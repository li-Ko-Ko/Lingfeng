"""Tonic-independent Roman recipes, with an explicit tonic for each operation.

PyChord validates chord components and performs pitch-class transposition.
The progression grammar and editing policy are original Lingfeng code.
"""

import copy

import re

from lingfeng.music.model import Chord, Note, MAJOR, QUALITIES, PATTERNS, PPQ, uid
from lingfeng.music.quality_catalog import QUALITY_RELATIONS, TSUMUGI_ALIASES, written_quality
from lingfeng.music.chord_spelling import LETTERS, NATURALS, Tone, accidental, scale_tones, single_accidental_tone
from lingfeng.music.chord_aliases import parse_symbol, quality_from_suffix

from lingfeng.platform.i18n import tr
from lingfeng.platform.chord_preferences import display_context

from lingfeng.music.progression_catalog import HOOKTHEORY_RECIPES, MOOD_RECIPES, CATALOG_VERSION
from lingfeng.music.catalog_tags import unique_tags
from lingfeng.music.cycles import bar_signatures, complete_bar_range, complete_cycle, cycle_summary

DEFAULT_PRESETS=[{'name':name,'sequence':sequence} for name,sequence,_ in HOOKTHEORY_RECIPES]+[
    {'name':'vi – IV – I – V','sequence':'vi IV I V'},
    {'name':'I – V – vi – iii – IV – I – IV – V','sequence':'I V vi iii IV I IV V'},
    {'name':'ii7 – V7 – Imaj7','sequence':'ii7 V7 Imaj7'},
    {'name':'IV – V – iii7 – vi','sequence':'IV V iii7 vi'},
    {'name':'I – IV – V','sequence':'I IV V'},
]
BUILTIN_SOURCES = {(entry['name'], entry['sequence']): '伶风' for entry in DEFAULT_PRESETS}
BUILTIN_SOURCES.update({(name, sequence): 'Hooktheory' for name, sequence, _ in HOOKTHEORY_RECIPES})
BUILTIN_SOURCES.update(dict.fromkeys(MOOD_RECIPES, 'Super Simple Chords'))
DEFAULT_PRESETS.extend(dict(name=name, sequence=sequence) for name, sequence in MOOD_RECIPES)

ROMANS=('I','II','III','IV','V','VI','VII')
_ROMAN_ROOT = re.compile(r'([b#]?)([ivIV]+)')

def tokens(text):
    parts=[p for p in re.split(r'[\s;；|→–—]+|[,，](?![^()]*\))|-(?=[b#♭♯]?[ivIV])',text.strip()) if p]
    if not 1<=len(parts)<=128:raise ValueError(tr('和弦进行须包含 1–128 个罗马数字和弦。'))
    for token in parts:resolve(token,0)
    return parts

def resolve(token,tonic):
    from pychord import Chord as PyChord,QualityManager
    token=token.replace('♭','b').replace('♯','#')
    if token.count('/')>4:raise ValueError(tr('无效的罗马数字和弦：{0}',token))
    # A final numeric slash is a bass degree in the original key. It may follow
    # an applied chord: V/vi/#5 means E/G# when 1=C. V6 remains an added sixth.
    main,sep,tail=token.rpartition('/')
    bm=re.fullmatch(r'([b#]?)([1-7])',tail) if sep else None
    original_tonic=tonic
    body=main if bm else token
    base,secondary,target=body.partition('/')
    m=_ROMAN_ROOT.match(base)
    if not m or m[2].upper() not in ROMANS:raise ValueError(tr('无效的罗马数字和弦：{0}',token))
    signs,roman=m.groups()
    suffix=base[m.end():]
    degree=ROMANS.index(roman.upper());root=(MAJOR[degree]+signs.count('#')-signs.count('b'))%12
    quality={'M7':'maj7','M9':'maj9','M':'','°':'dim','°7':'dim7','ø7':'m7b5','+':'aug'}.get(suffix,suffix)
    if roman.islower():
        # Lowercase Roman roots imply a minor third for every extended quality.
        implied='mM'+quality[3:] if quality.startswith('maj') else 'm'+quality
        if 'm'+suffix in QUALITIES:quality='m'+suffix
        elif implied in QUALITIES:quality=implied
        elif quality not in QUALITIES:
            minor=quality_from_suffix('m'+suffix)
            if minor is not None:quality=minor
    if quality not in QUALITIES:
        quality=quality_from_suffix(quality)
    if quality not in QUALITIES:raise ValueError(tr('无效的罗马数字和弦：{0}',token))
    bass_pc=(original_tonic+MAJOR[int(bm[2])-1]+(-1 if bm[1]=='b' else 1 if bm[1]=='#' else 0))%12 if bm else None
    if secondary:tonic=resolve(target,tonic).root%12
    result=Chord(0,PPQ,48+(tonic+root)%12,quality,bass_pc)
    if '@' in quality:
        return result
    if quality in ('add2', '7#9b13') or quality in TSUMUGI_ALIASES:
        QualityManager().set_quality(quality, QUALITY_RELATIONS[quality])
    pc=PyChord('C'+quality);pc.transpose((tonic+root)%12)
    actual=pc.components(visible=False)
    if set(p%12 for p in actual)!={p%12 for p in result.pitches if bass_pc is None or p%12!=bass_pc} and bass_pc is None:
        raise ValueError(tr('和弦音程不受支持：{0}',token))
    return result

def progression_label(text):
    return ' – '.join(tokens(text))

def progression_key(text):
    """Lexicographic musical degrees; equal prefixes put shorter recipes first."""
    result=[]
    for token in tokens(text):
        normalized=token.replace('♭','b').replace('♯','#')
        match=_ROMAN_ROOT.match(normalized)
        chord=resolve(token,0)
        result.append((ROMANS.index(match[2].upper()),match[1].count('#')-match[1].count('b'),
                       tuple(QUALITIES).index(chord.quality),normalized.partition('/')[2]))
    return tuple(result)

def preset_label(entry):
    sequence=progression_label(entry['sequence'])
    return sequence if entry['name']==sequence else entry['name']+': '+sequence

def make_preset(sequence,name='',tags=(),*,cycle=None,meters=(),user_created=False):
    parts=tokens(sequence);name=name.strip()[:120]
    from lingfeng.platform.chord_preferences import custom_aliases
    aliases=custom_aliases()
    if aliases:
        def stored_suffix(match):
            accidental,roman,suffix=match.groups()
            if suffix not in aliases:return match[0]
            quality=resolve(match[0],0).quality
            roman=roman.lower() if 'b3' in QUALITY_RELATIONS[quality] else roman.upper()
            return accidental+roman+quality
        parts=[re.sub(r'([b#♭♯]?)([ivIV]+)([^/]*)',stored_suffix,part) for part in parts]
    if not name:name=' – '.join(parts)
    else:
        try:
            if tokens(name)==parts:name=' – '.join(parts)
        except ValueError:pass
    entry=dict(name=name,sequence=' '.join(parts))
    if user_created and (name,entry['sequence']) in BUILTIN_SOURCES:
        entry['source']='user'
    from lingfeng.music.texture_catalog import ALL_METERS
    if isinstance(meters,(tuple,list,set)):
        valid = {tuple(m) for m in meters if isinstance(m,(list,tuple)) and len(m)==2
                 and all(type(v) is int for v in m) and tuple(m) in ALL_METERS}
        if valid:entry['meters']=[list(m) for m in sorted(valid)]
    if isinstance(cycle,dict):
        bars, repeats, chords = (cycle.get(key) for key in ('bars','repeats','chords'))
        if (all(type(n) is int and n>0 for n in (bars,repeats,chords))
                and chords*repeats==len(parts) and parts[:chords]*repeats==parts):
            entry['cycle']=dict(bars=bars,repeats=repeats,chords=chords)
    if isinstance(tags,(list,tuple)):
        labels=unique_tags(t.strip()[:60] for t in tags if isinstance(t,str))
        if labels:entry['tags']=labels[:32]
    return entry


def recipe_summary(entry):
    cycle=entry.get('cycle')
    parts=entry['sequence'].split()
    if cycle:
        text=cycle_summary(cycle['bars'],cycle['repeats'])
        period,repeats=cycle['chords'],cycle['repeats']
    else:
        period,repeats=complete_cycle(parts)
        text=tr('共 {0} 个和弦，完整序列 {1} 个和弦 × {2}。',len(parts),period,repeats)
    if repeats>1:text+='  '+' – '.join(parts[:period])+f' × {repeats}'
    return text


def progression_source(entry):
    if entry.get('source')=='user':return '用户自定义'
    return BUILTIN_SOURCES.get((entry['name'],entry['sequence']), '用户自定义')


def progression_tags(entry):
    result=list(entry.get('tags',()))
    if any(entry['name']==name and entry['sequence']==sequence for name,sequence,_ in HOOKTHEORY_RECIPES):
        result.append('Hooktheory')
    parts=entry['sequence'].split()
    if any(re.search(r'/[b#]?[1-7]$',p) for p in parts):result.append(tr('指定低音'))
    if any(re.search(r'/[b#♭♯]?[ivIV]',p) for p in parts):result.append(tr('副属和弦'))
    if any('7' in p.split('/')[0] for p in parts):result.append(tr('七和弦'))
    return list(dict.fromkeys(result))

def presets(values):
    if not isinstance(values,list):values=DEFAULT_PRESETS
    if not values:return []
    valid=[]
    for entry in values:
        try:
            if not isinstance(entry,dict) or not isinstance(entry.get('name',''),str) or not isinstance(entry.get('sequence'),str):continue
            valid.append(make_preset(entry['sequence'],entry.get('name',''),entry.get('tags',()),
                                     cycle=entry.get('cycle'),meters=entry.get('meters',())))
            if entry.get('source')=='user':valid[-1]['source']='user'
        except (ValueError,KeyError,TypeError):continue
    return sorted(valid,key=lambda x:(progression_key(x['sequence']),x['name'].casefold())) if valid else presets(DEFAULT_PRESETS)

def load_library(values,version=0):
    """Add this catalogue once; retain custom names, edits and later deletions."""
    version=version if type(version) is int else 0
    library=presets(None if values==[] and version<1 else values)
    if version>=CATALOG_VERSION:return library
    for name,sequence,_ in (HOOKTHEORY_RECIPES if version<1 else ()):
        entry=make_preset(sequence,name)
        matches=[i for i,x in enumerate(library) if x['sequence']==entry['sequence']]
        anonymous=next((i for i in matches if library[i]['name']==progression_label(sequence) and 'cycle' not in library[i]),None)
        if anonymous is not None:
            library[anonymous]=make_preset(sequence,name,library[anonymous].get('tags',()))
        elif not any(library[i]['name']==entry['name'] for i in matches):library.append(entry)
    existing={(entry['name'],entry['sequence']) for entry in library}
    library.extend(make_preset(seq,name) for name,seq in MOOD_RECIPES if (name,seq) not in existing)
    return presets(library)

def root_identity(token):
    """Spelled root, not pitch class: #II and bIII remain distinct.

    Qualities and numeric bass slashes are ignored. Applied roots resolve to
    the original key, so V/vi matches III and viidim/vi matches #V.
    """
    normalized=token.replace('♭','b').replace('♯','#')
    main,sep,bass=normalized.rpartition('/')
    if sep and re.fullmatch(r'[b#]?[1-7]',bass):normalized=main
    base,sep,target=normalized.partition('/')
    match=_ROMAN_ROOT.match(base)
    degree=ROMANS.index(match[2].upper());alter=match[1].count('#')-match[1].count('b')
    if not sep:return degree,alter
    td,ta=root_identity(target);pc=(MAJOR[degree]+alter+MAJOR[td]+ta)%12
    degree=(degree+td)%7;alter=(pc-MAJOR[degree]+6)%12-6
    return degree,alter

def root_match_rank(sequence, wanted, *, enharmonic=True):
    """Return the best ordered root match, or None when no alignment fits."""
    roots = [root_identity(t) for t in tokens(sequence)]
    if not wanted:
        return (0, 0, 0, 0)
    if len(wanted) > len(roots):
        return None
    wanted_pitches = [(MAJOR[degree] + alter) % 12 for degree, alter in wanted]
    # At each prefix length keep (substitutions, -start). For any future end,
    # fewer substitutions win, then the latest start gives the tightest span.
    prefixes = [None] * len(wanted)
    best = None
    for end, root in enumerate(roots):
        degree, alter = root
        pitch = (MAJOR[degree] + alter) % 12
        # Walk backwards so one chord cannot satisfy two query positions.
        for step in range(min(end + 1, len(wanted)), 0, -1):
            substitute = root != wanted[step - 1]
            if substitute and (not enharmonic or abs(alter) > 1 or abs(wanted[step - 1][1]) > 1
                               or pitch != wanted_pitches[step - 1]):
                continue
            previous = (0, -end) if step == 1 else prefixes[step - 1]
            if previous is None:
                continue
            substitutions, neg_start = previous
            prefix = (substitutions + substitute, neg_start)
            if step == len(wanted):
                start = -neg_start
                skipped = end - start + 1 - len(wanted)
                rank = (prefix[0], skipped, len(roots), start)
                if best is None or rank < best:
                    best = rank
            elif prefixes[step] is None or prefix < prefixes[step]:
                prefixes[step] = prefix
    return best


def matches_roots(sequence, query, *, enharmonic=True):
    if not query.strip():
        return True
    wanted = [root_identity(t) for t in tokens(query)]
    return root_match_rank(sequence, wanted, enharmonic=enharmonic) is not None

def targets(project,cid,count):
    ordered=sorted(project.chords,key=lambda c:c.start)
    index=next((i for i,c in enumerate(ordered) if c.id==cid),None)
    return [] if index is None else ordered[index:index+count]

def common_patterns(project,chords):
    from lingfeng.music.rhythm import meters_in_span
    from lingfeng.music.texture_catalog import PATTERN_METERS
    meters=set().union(*(meters_in_span(project,c.start,c.end) for c in chords))
    return [key for key in PATTERNS if meters.issubset(PATTERN_METERS[key])]

def apply(project,cid,text,keep_rhythm=False,pattern='block',velocity=None,gate=None,tonic=None,tonic_name=None):
    from lingfeng.music.rhythm import Rhythm, regenerate
    from lingfeng.platform.chord_preferences import default_velocity
    velocity=default_velocity('harmony') if velocity is None else velocity
    sequence=tokens(text);destinations=targets(project,cid,len(sequence))
    if not destinations:raise ValueError(tr('请选择起始和弦。'))
    reference=display_context(project.context_at(destinations[0].start))
    if tonic is None:tonic=reference.tonic
    if tonic_name is None:
        mode=reference.mode if reference.tonic%12==tonic%12 else 'Ionian'
        tonic_name=scale_tones(tonic%12,mode)[0].name
    if pattern not in common_patterns(project,destinations):raise ValueError(tr('节奏型必须适用于所有目标拍号。'))
    ids=[]
    for old,token in zip(destinations,sequence):
        semantic=resolve(token,tonic)
        c=copy.deepcopy(old);c.root=semantic.root;c.quality=semantic.quality;c.bass=semantic.bass;c.recognized=True;c.custom_rhythm=False
        tone=_recipe_tone(c.root,root_identity(token)[0],tonic_name)
        c.root_accidental=tone.alteration
        c.instrument_symbol_preference=None
        c.recognition_disabled=False;c.marked=False
        c.pattern=pattern;c.gate=gate if gate is not None else old.gate
        c.bass_unknown=False
        c.velocity=velocity
        generated=regenerate(c,c.start,c.end,project,Rhythm(c.pattern,tuple(c.pitches),c.gate),explicit=True)
        if generated is None:raise ValueError(tr('无法生成该拍号的和弦节奏型。'))
        # Replacement terminates crossing events in this region, as any explicit chord edit does.
        project.put_chord(generated);ids.append(c.id)
    return ids

def capture(project,ids,tonic=None,*,context_tick=None):
    """Keep qualities and explicit bass degrees, including inversions."""
    ordered=sorted((c for c in project.chords if c.id in ids),key=lambda c:c.start)
    if not ordered or any(c.empty or c.display_symbol is None for c in ordered):
        raise ValueError(tr('只有名称可识别的和弦可以加入和弦进行。'))
    context=project.context_at(ordered[0].start if context_tick is None else context_tick)
    reference=display_context(context)
    tonic=reference.tonic if tonic is None else tonic
    if tonic%12==reference.tonic%12:mode=reference.mode
    elif tonic%12==context.tonic%12:mode=context.mode
    else:mode='Ionian'
    return ' '.join(c.roman(tonic,c.flat,mode,root_context=context).removesuffix('/?').replace('♭','b').replace('♯','#')
                    for c in ordered)


def capture_preset(project,ids,tonic=None,*,context_tick=None,bounds=None):
    """Capture a contiguous bar selection or the precise range of a section."""
    selected=sorted((c for c in project.chords if c.id in ids),key=lambda c:c.start)
    named=[c for c in selected if not c.empty]
    if not named or any(c.display_symbol is None for c in named):
        raise ValueError(tr('只有名称可识别的和弦可以加入和弦进行。'))
    section_bounds=bounds is not None
    if bounds is None:
        if any(a.end!=b.start for a,b in zip(selected,selected[1:])):
            raise ValueError(tr('请选择连续的和弦块。需要保留的休止也请一并选中。'))
        bounds=selected[0].start,selected[-1].end
    ids={c.id for c in named}
    rendered=capture(project,ids,tonic,context_tick=context_tick)
    from lingfeng.music.rhythm import meters_in_span
    meters=meters_in_span(project,*bounds)
    if section_bounds:
        starts=project.starts
        if not 0<=bounds[0]<bounds[1]<=starts[-1]:
            raise ValueError(tr('小节范围无效。'))
        if bounds[0] not in starts or bounds[1] not in starts:
            return make_preset(rendered,meters=meters,user_created=True)
    first,end=complete_bar_range(project,*bounds)
    cycle=performed_cycle(project,first,end,named,rendered.split(),project.harmony_notes())
    return make_preset(rendered,cycle=cycle,meters=meters,user_created=True)


def performed_cycle(project,first,end,named,parts,played):
    starts=project.starts
    events=[(chord.start,chord.end,('chord',token)) for chord,token in zip(named,parts)]
    # A performed MIDI note can be represented by linked fragments in adjacent
    # chord blocks. The playback stream distinguishes that tie from two attacks.
    events.extend((n.start,n.end,('note',n.pitch,n.velocity)) for n in played
                  if n.start<starts[end] and n.end>starts[first])
    period,count=complete_cycle(bar_signatures(project,first,end,events))
    cut=starts[first+period]
    prefix=sum(c.start<cut for c in named)
    if parts[:prefix]*count!=parts:
        period,count,prefix=end-first,1,len(parts)
    return dict(bars=period,repeats=count,chords=prefix)

def selection_root_query(project,ids,tonic=None):
    """Chronological roots against one tonic; bass is never a root."""
    try:sequence=capture(project,ids,tonic)
    except ValueError:raise ValueError(tr('请选择名称可识别的和弦进行检索。')) from None
    result=[]
    for token in tokens(sequence):
        degree,alter=root_identity(token)
        result.append(('b'*(-alter) if alter<0 else '#' * alter)+ROMANS[degree])
    return ' '.join(result)

def _recipe_tone(pitch, degree, tonic_name):
    letter = (LETTERS.index(tonic_name[0]) + degree) % 7
    return single_accidental_tone(Tone(letter, accidental(pitch % 12, NATURALS[letter])))

def recipe_chord_name(token, tonic, tonic_name):
    """Spell the root and numeric slash bass on the recipe's written degrees."""
    chord = resolve(token, tonic)
    degree, _ = root_identity(token)
    name = _recipe_tone(chord.root, degree, tonic_name).name + written_quality(chord.quality)
    if chord.bass is not None:
        name += '/' + _recipe_tone(chord.bass, int(token[-1]) - 1, tonic_name).name
    return name

def search_recipe(query,tonic,tonic_name=None):
    """Accept Roman relations or literal chord names interpreted at this tonic."""
    try:return ' '.join(tokens(query))
    except ValueError as roman_error:
        parts=[p for p in re.split(r'[\s;；|→–—]+|[,，](?![^()]*\))|-(?=[A-G])',query.strip()) if p]
        if not 1<=len(parts)<=128:raise roman_error
        tonic_name = tonic_name or scale_tones(tonic % 12, 'Ionian')[0].name
        result=[]
        for part in parts:
            chord=parse_symbol(part)
            if chord is None:raise roman_error from None
            root = chord[0]
            degree = (LETTERS.index(part[0].upper()) - LETTERS.index(tonic_name[0])) % 7
            alter = accidental((root - tonic) % 12, MAJOR[degree])
            if abs(alter)>1 or re.match(r'^[A-Ga-g][#b♯♭]{2}',part):
                raise ValueError(tr('根音音名和相对所选主音的级数都最多只能带一个升降号。'))
            result.append('#' * alter + 'b' * -alter + ROMANS[degree])
        return ' '.join(result)
