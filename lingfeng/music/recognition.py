"""Match twelve-pitch-class coordinates to transposed, written chord formulas.

Upper voices take precedence in MIDI blocks. Within each lookup, complete
formulas rank ahead of their omitted-fifth forms, followed by key spelling,
the preferred symbol and bass position. See docs/THIRD_PARTY.md for sources.
"""
from dataclasses import dataclass, replace
from lingfeng.music.model import QUALITIES, Chord
from lingfeng.music.chord_spelling import NATURALS, fallback, scale_tones, single_accidental_tone, tone_for, tone_with_accidental

from lingfeng.music.quality_catalog import COORDINATE_INDEX, FORMULA_NAMES, QUALITY_ORDER_INDEX, chord_coordinate


@dataclass(frozen=True)
class Candidate:
    root: int
    quality: str
    bass: int | None
    root_accidental: int | None = None
    bass_unknown: bool = False

    @property
    def name(self):
        return Chord(0,960,self.root,self.quality,self.bass,root_accidental=self.root_accidental,bass_unknown=self.bass_unknown).name

    @property
    def inversion(self):
        """Chord-tone index of the bass; None for a non-chord slash bass."""
        if self.bass_unknown:return None
        interval=0 if self.bass is None else (self.bass-self.root)%12
        tones=[x%12 for x in QUALITIES[self.quality]]
        return tones.index(interval) if interval in tones else None


@dataclass(frozen=True)
class InstrumentAnalysis:
    pitch_classes: frozenset[int]
    candidates: tuple[Candidate, ...]
    selected: Candidate | None = None

    @property
    def symbol(self):
        return self.selected or (self.candidates[0] if self.candidates else None)


def _split_voices(pitches):
    from lingfeng.platform.chord_preferences import chord_scan_ranges
    bass_low, bass_high, chord_low, chord_high = chord_scan_ranges()
    bass, body = set(), set()
    for pitch in pitches:
        if bass_low <= pitch <= bass_high:
            bass.add(pitch)
        elif chord_low <= pitch <= chord_high:
            body.add(pitch)
    return bass, body


def recognize_block(pitches, preferred=None, *, context=None, flat=False):
    """Read the upper voices first. A distinct bass can supply missing chord tones."""
    bass_notes, body = _split_voices(pitches)
    if not body:
        return []
    bass_pcs = {pitch % 12 for pitch in bass_notes}
    bass = None
    if len(bass_pcs) == 1:
        bass = next(iter(bass_pcs))
    elif len(bass_pcs) == 2:
        bass = next((pc for pc in bass_pcs if (pc + 7) % 12 in bass_pcs), None)
    searches = [body]
    if bass_pcs - {pitch % 12 for pitch in body}:
        searches.append(body | bass_notes)
    candidates = []
    for notes in searches:
        for candidate in recognize(notes, preferred, context=context, flat=flat, bass_hint=bass):
            candidate = replace(candidate, bass=None if bass == candidate.root else bass,
                                bass_unknown=bass is None)
            candidates.append(candidate)
    return list(dict.fromkeys(candidates))


def apply_instrument_recognition(project, chords):
    """Derive the chord track's display without altering either roll's notes."""
    from lingfeng.platform.chord_preferences import include_instrument_in_recognition

    inherited = include_instrument_in_recognition()
    eligible = []
    for chord in chords:
        if hasattr(chord, '_instrument_analysis'):
            del chord._instrument_analysis
        override = chord.include_instrument_in_recognition
        if not chord.recognition_disabled and (inherited if override is None else override):
            eligible.append(chord)
    if not eligible or not project.instrument_notes:
        return

    notes = iter(sorted(project.instrument_notes, key=lambda note: note.start))
    incoming = next(notes, None)
    sounding = []
    for chord in sorted(eligible, key=lambda chord: chord.start):
        sounding = [note for note in sounding if note.end > chord.start]
        while incoming is not None and incoming.start < chord.end:
            if incoming.end > chord.start:
                sounding.append(incoming)
            incoming = next(notes, None)
        if not sounding:
            continue

        performed = {note.pitch for note in chord.render_notes()}
        pitches = performed | {note.pitch for note in sounding}
        pitch_classes = frozenset(pitch % 12 for pitch in pitches)
        if _split_voices(performed) == _split_voices(pitches):
            continue
        preferred = chord.instrument_symbol_preference or (chord.root % 12, chord.quality)
        choices=recognize_block(pitches, preferred, context=project.context_at(chord.start),flat=chord.flat)
        selected=None
        if chord.instrument_symbol_preference:
            # Older projects stored only the first two parts of this choice.
            selected=next((c for c in choices if (c.root,c.quality,c.root_accidental)[:len(preferred)]==preferred),None)
        chord._instrument_analysis = InstrumentAnalysis(pitch_classes, tuple(choices),selected)


def chord_candidates(chord,project=None):
    """Return exact names from the recognition source currently in use."""
    if chord.recognition_disabled:
        return ()
    analysis = chord.instrument_analysis
    if analysis is not None:
        return analysis.candidates
    return tuple(recognize_block((note.pitch for note in chord.render_notes()),preferred=(chord.root % 12, chord.quality,chord.root_accidental),
                           context=project.context_at(chord.start) if project is not None else None,flat=chord.flat))


def current_chord_candidate(project,chord):
    symbol=chord.display_symbol
    if symbol is None:return None
    tone=tone_for(symbol.root,project.context_at(chord.start),chord)
    return Candidate(symbol.root%12,symbol.quality,symbol.bass,tone.alteration,symbol.bass_unknown)


def candidate_label(project, chord, candidate):
    from lingfeng.music.chord_operations import contextual_chord_name, roman_label

    preview = replace(chord, root=48+candidate.root, quality=candidate.quality, bass=candidate.bass,root_accidental=candidate.root_accidental,
                      recognized=True, marked=True,bass_unknown=candidate.bass_unknown)
    return roman_label(project, preview, preview.flat, roll=True) + ' · ' + contextual_chord_name(project, preview)


def choose_chord_candidate(project, chord, candidate):
    """Adopt an exact recognition name while retaining all performed notes."""
    if candidate not in chord_candidates(chord,project):
        raise ValueError('此和弦名称已不匹配当前识别结果。')
    if chord.instrument_analysis is not None:
        chord.instrument_symbol_preference = (candidate.root, candidate.quality,candidate.root_accidental)
        project.rescan_instrument_recognition([chord])
    else:
        if (candidate.root,candidate.quality,candidate.bass)!=(chord.root%12,chord.quality,chord.bass):
            chord.materialize()
        update_symbol(chord, (candidate,))
        chord.root_accidental=candidate.root_accidental


def chord_inversion(chord):
    """Verify the existing symbol and its actual voicing before moving it."""
    if chord.recognition_disabled or not chord.recognized:return None
    pitches=chord.pitches if chord.notes is None else [n.pitch for n in chord.notes]
    candidate=next((c for c in recognize_block(pitches) if (c.root,c.quality)==(chord.root%12,chord.quality)),None)
    return candidate.inversion if candidate else None


def recognize(pitches, preferred=None, *, context=None, flat=False, bass_hint=None):
    pitches=tuple(pitches)
    if not pitches:return []
    bass=min(pitches)%12 if bass_hint is None else bass_hint%12
    diatonic={}
    if context is not None:
        for tone in scale_tones(context.tonic%12,context.mode):
            tone=single_accidental_tone(tone)
            diatonic[(NATURALS[tone.letter]+tone.alteration)%12]=tone.alteration
    previous=preferred[:2] if preferred else None
    from lingfeng.platform.chord_preferences import active_quality_codes
    active = active_quality_codes()
    ranked=[]
    for root, formula, omitted_fifth in COORDINATE_INDEX.get(chord_coordinate(pitches), ()):
        alterations=[alter for alter in (0,1,-1) if tone_with_accidental(root,alter) is not None]
        for quality in FORMULA_NAMES[formula]:
            if quality not in active and (root,quality) != previous:
                continue
            for alter in alterations:
                candidate=Candidate(root,quality,None if bass==root else bass,alter)
                rank=(omitted_fifth, diatonic.get(root)!=alter, (root,quality)!=previous,
                      root!=bass, len(formula), root, QUALITY_ORDER_INDEX[quality],
                      alter!=fallback(root,flat).alteration)
                ranked.append((rank,candidate))
    ranked.sort(key=lambda item:item[0])
    return [candidate for _,candidate in ranked]


def update_symbol(chord, candidates):
    if chord.recognition_disabled:return
    chord.recognized=bool(candidates)
    chord.bass_unknown=bool(candidates and candidates[0].bass_unknown)
    if candidates:
        c=candidates[0]
        if chord.root%12!=c.root:chord.root_accidental=None
        chord.root=48+c.root;chord.quality=c.quality;chord.bass=c.bass


def set_recognition_disabled(chord, disabled, project=None):
    """Pause automatic labels, or remove the manual label and rescan the MIDI."""
    if type(disabled) is not bool:raise ValueError('和弦识别参数无效。')
    chord.materialize()
    if disabled:
        chord.recognition_disabled=True
        chord.recognized=chord.marked
    else:
        chord.recognition_disabled=False;chord.marked=False
        chord.instrument_symbol_preference=None
        chord.root_accidental=None
        context=project.context_at(chord.start) if project is not None else None
        update_symbol(chord,recognize_block([n.pitch for n in chord.render_notes()],context=context))
        if project is not None:project.rescan_instrument_recognition([chord])
    return chord


def set_marker(chord, root, quality, bass=None):
    """Attach a symbol to the performed notes without replacing a single event."""
    if type(root) is not int or not 0<=root<=127 or quality not in QUALITIES:
        raise ValueError('和弦标记参数无效。')
    if bass is not None and (type(bass) is not int or bass not in range(12)):
        raise ValueError('和弦标记低音无效。')
    chord.materialize()
    if chord.root%12!=root%12:chord.root_accidental=None
    chord.root=48+root%12;chord.quality=quality;chord.bass=bass;chord.bass_unknown=False
    chord.recognition_disabled=True;chord.marked=True;chord.recognized=True
    return chord
