"""Two independently timed, close-position voices for quick chord editing."""
from lingfeng.music.beat_groups import beat_spans
from lingfeng.music.model import Note, PPQ, QUALITIES


PULSES = {
    'sustain': '持续整个和弦',
    'beats': '每拍',
    'strong': '强拍（含次强拍）',
    'weak': '弱拍',
    'onbeat': '正拍（前半拍）',
    'offbeat': '反拍（后半拍）',
    'eighths': '每八分音符',
    'sixteenths': '每十六分音符',
}
DEFAULT_BASS_START = 36
DEFAULT_CHORD_START = 60


def valid_registers(bass_start, chord_start):
    return (all(type(p) is int and 21 <= p <= 97 for p in (bass_start, chord_start))
            and abs(bass_start - chord_start) >= 12)


def _pulses(start, end, project, pattern):
    if pattern == 'sustain':
        yield start, end
        return
    starts = project.starts
    for index in range(project.measure_at(start), project.measure_at(end - 1) + 1):
        bar = project.measures[index]
        origin, limit = starts[index:index + 2]
        if pattern in ('eighths', 'sixteenths'):
            step = PPQ // (2 if pattern == 'eighths' else 4)
            for tick in range(origin, limit, step):
                yield tick, min(tick + step, limit)
            continue
        beats = beat_spans(bar, origin)
        for i, (left, right) in enumerate(beats):
            strong = i == 0 or (len(beats) == 4 and i == 2)
            if (pattern == 'strong' and not strong) or (pattern == 'weak' and strong):
                continue
            middle = (left + right) // 2
            if pattern == 'onbeat':
                right = middle
            elif pattern == 'offbeat':
                left = middle
            if left < limit:
                yield left, min(right, limit)


def block_notes(chord, project, *, bass_start=DEFAULT_BASS_START, chord_start=DEFAULT_CHORD_START,
                bass_rhythm='sustain', chord_rhythm='sustain'):
    if not valid_registers(bass_start, chord_start):
        raise ValueError('低音与和弦音域须各占十二个半音，且不能重叠。')
    if bass_rhythm not in PULSES or chord_rhythm not in PULSES:
        raise ValueError('无效的声部节奏。')
    bass_pc = chord.root if chord.bass is None else chord.bass
    bass = bass_start + (bass_pc - bass_start) % 12
    tones = sorted({chord_start + (chord.root + interval - chord_start) % 12
                    for interval in QUALITIES[chord.quality]})
    notes = []
    end = min(chord.end, project.end) if project is not None else chord.end
    for rhythm, pitches in ((bass_rhythm, (bass,)), (chord_rhythm, tones)):
        for left, right in _pulses(chord.start, end, project, rhythm):
            release = right if rhythm == 'sustain' else left + max(1, round((right - left) * chord.gate))
            attack, release = max(left, chord.start), min(release, end)
            if attack < release:
                notes.extend(Note(attack - chord.start, release - attack, pitch, chord.velocity)
                             for pitch in pitches)
    return sorted(notes, key=lambda n: (n.start, n.pitch))
