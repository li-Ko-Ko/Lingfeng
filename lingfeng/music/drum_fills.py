"""Short GM fill arrangements grouped by the length of the bar ending they replace."""
from lingfeng.music.model import DrumHit, PPQ


# A tuple describes the sticking of one pulse. A whole-bar pattern cycles through
# its pulses in the current meter. No landing crash is added to the following bar.
_FILLS = {
    'snare_four': ('Snare Sixteenths', 1, ((38, 38, 38, 38),)),
    'snare_triplet': ('Snare Triplet', 1, ((38, 38, 38),)),
    'tom_pickup': ('Descending Tom Pickup', 1, ((38, 50, 47, 43),)),
    'snare_eighths': ('Snare Eighths', 2, ((38, 38), (38, 38))),
    'snare_to_toms': ('Snare to Toms', 2, ((38, 38, 38, 38), (50, 47, 45, 43))),
    'tom_answer': ('Tom Answer', 2, ((38, 38), (47, 43))),
    'bar_snare_roll': ('Full-bar Snare Roll', 0, ((38, 38, 38, 38),)),
    'bar_tom_run': ('Around the Kit', 0, ((38, 38, 38, 38), (50, 50, 50, 50),
                                          (47, 47, 47, 47), (43, 43, 43, 43))),
    'bar_triplets': ('Descending Triplets', 0, ((38, 38, 50), (50, 47, 47),
                                                (47, 45, 45), (45, 43, 43))),
}
FILL_NAMES = {key: value[0] for key, value in _FILLS.items()}
FILL_GROUPS = {label: tuple(key for key, (_, beats, _) in _FILLS.items() if beats == length)
               for length, label in ((1, 'One-beat fills'), (2, 'Two-beat fills'), (0, 'One-bar fills'))}


def fill_phrase(key, numerator, denominator):
    """Return the replacement boundary and hits, both relative to the measure."""
    _, length, phrase = _FILLS[key]
    grouped = denominator in (8, 16) and numerator >= 6 and numerator % 3 == 0
    units = 3 if grouped else 1
    pulses = numerator // units
    pulse_ticks = PPQ * 4 * units // denominator
    fill_pulses = min(length, pulses) if length else pulses
    offset = (pulses - fill_pulses) * pulse_ticks
    hits = []
    for index in range(fill_pulses):
        strokes = phrase[index % len(phrase)]
        for step, pitch in enumerate(strokes):
            tick = offset + index * pulse_ticks + step * pulse_ticks // len(strokes)
            duration = min(PPQ // 8, pulse_ticks // len(strokes))
            hits.append(DrumHit(tick, pitch, 104 if step == 0 else 84, duration))
    return offset, hits
