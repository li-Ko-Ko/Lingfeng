"""Meter compatibility and teaching references for the accompaniment generators."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Source:
    publisher: str
    year: int | None
    url: str


CHORDS = Source('Piano & Synth Magazine', 2025,
                'https://pianoandsynth.com/tutorial-piano-accompaniment-and-harmony-techniques-for-chord-progressions/')
FLOW = Source('Yamaha', 2022, 'https://hub.yamaha.com/keyboards/k-how-to/how-to-create-flowing-keyboard-accompaniments/')
STRIDE = Source('Yamaha', 2022, 'https://hub.yamaha.com/keyboards/k-how-to/the-basics-of-stride-piano/')
SYNCOPATION = Source('Yamaha', 2024, 'https://hub.yamaha.com/keyboards/k-how-to/mastering-syncopation/')
ALBERTI = Source('My Music Theory', 2023, 'https://mymusictheory.com/keyboard-reconstruction-abrsm-grade-8/writing-alberti-bass/')

ALL_METERS = frozenset((n, d) for n in range(1, 17) for d in (2, 4, 8, 16))
QUARTER_METERS = frozenset((n, d) for n, d in ALL_METERS if d in (2, 4))
EIGHTH_METERS = frozenset((n, d) for n, d in ALL_METERS if (8*n) % d == 0)
QUARTER_PAIRS = frozenset((n, d) for n, d in QUARTER_METERS if (4*n) % (2*d) == 0)
EVEN_METERS = frozenset((n, d) for n, d in ALL_METERS if n % 2 == 0)
WALTZ_METERS = frozenset(((3, 4), (3, 8)))
GROUP_METERS = frozenset((n, d) for n, d in ALL_METERS if n >= 5 and d in (8, 16))


@dataclass(frozen=True)
class Texture:
    name: str
    source: Source
    meters: frozenset
    style: str = 'Pop'
    # (onset, nominal gate) in eighth notes, for chart-based 4/4 grooves.
    strokes: tuple = ()


def pop_texture(name, slug, strokes, style='Pop'):
    source = Source('Super Simple Chords', None, 'https://supersimplechords.com/patterns/' + slug)
    return Texture(name, source, frozenset({(4, 4)}), style, strokes)


# These are original, transposable arrangements of the techniques in the
# references. Meter variants are implemented here; they are not source scores.
TEXTURES = {
    'block': Texture('Sustained block', CHORDS, ALL_METERS),
    'quarters': Texture('Quarter-note block', CHORDS, QUARTER_METERS),
    'eighths': Texture('Eighth-note block', Source('Super Simple Chords', None,
                      'https://supersimplechords.com/patterns/pumping-chords'), EIGHTH_METERS, 'Pop rock'),
    'sustained_bass_beats': Texture('Sustained bass + beat chords', STRIDE, ALL_METERS),
    'up': Texture('Ascending arpeggio', FLOW, EIGHTH_METERS, 'Ballad'),
    'down': Texture('Descending arpeggio', FLOW, EIGHTH_METERS, 'Ballad'),
    'alberti': Texture('Alberti bass', ALBERTI, QUARTER_PAIRS, 'Classical'),
    'bass_chord': Texture('Bass + chord', STRIDE, QUARTER_PAIRS),
    'offbeat': Texture('Offbeat chords', SYNCOPATION, QUARTER_METERS),
    'alternating_quarters': Texture('Alternating bass · Quarter blocks', STRIDE, EVEN_METERS),
    'alternating_eighths': Texture('Alternating bass · Eighth blocks', STRIDE, EVEN_METERS),
    'alternating_offbeat': Texture('Alternating bass · Offbeat blocks', STRIDE, EVEN_METERS),
    'waltz_bass': Texture('Waltz bass', STRIDE, WALTZ_METERS, 'Waltz'),
    'group_chords': Texture('Block chords on group accents', CHORDS, ALL_METERS),
    'group_arpeggio': Texture('Broken chord on each group', FLOW, GROUP_METERS, 'Ballad'),
    'pop_stabs': pop_texture('Tresillo chord stabs · 3–3–2', 'pop-stabs', ((0, 1), (3, 1), (6, 1))),
    'charleston_push': pop_texture('Charleston push', 'heartbeat-chords', ((0, 3), (3, 1), (4, 2))),
    'rock_push': pop_texture('Rock push', 'push-chords', ((0, 1), (1, 1), (3, 2)), 'Pop rock'),
    'late_entry': pop_texture('Rest on one', 'wait-a-beat-chords', ((2, 2), (4, 2), (6, 2))),
    'run_up': pop_texture('Eighth-note pickup', 'run-up-chords', ((0, 2), (2, 2), (4, 2), (6, 1), (7, 1))),
    'spring_chords': pop_texture('Downbeat double hit', 'springy-chords', ((0, 1), (1, 1), (2, 2), (4, 2), (6, 2))),
}

PATTERNS = {key: texture.name for key, texture in TEXTURES.items()}
PATTERN_METERS = {key: texture.meters for key, texture in TEXTURES.items()}


def preview_meter(pattern):
    meters = PATTERN_METERS[pattern]
    return next(meter for meter in ((4, 4), (3, 4), (6, 8)) if meter in meters)
