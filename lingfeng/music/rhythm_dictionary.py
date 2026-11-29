"""Playable percussion and comping rhythms indexed by the source groove's permanent ID."""
import json
from functools import lru_cache

from lingfeng.platform.paths import resource_root


@lru_cache(maxsize=1)
def entries():
    path = resource_root() / 'assets' / 'rhythm-dictionary.json'
    return tuple(json.loads(path.read_text(encoding='utf-8')))


@lru_cache(maxsize=1)
def drum_entries():
    return tuple(entry for entry in entries() if entry['drums'])


@lru_cache(maxsize=1)
def dictionary_chord_rhythms():
    from lingfeng.music.chord_library import RhythmPreset, RhythmStroke
    from lingfeng.music.model import PPQ
    rhythms = []
    for entry in entries():
        numerator, denominator = entry['meter']
        length = entry['bars'] * PPQ * 4 * numerator // denominator
        for instrument, strokes in entry['comp'].items():
            part = instrument.title()
            rhythms.append(RhythmPreset(
                id=entry['id']+':'+instrument, name=entry['name']+' · '+part,
                tags=tuple(dict.fromkeys([*entry['tags'],part])), length=length, voices=1,
                events=tuple(RhythmStroke(tick,duration,0,velocity) for tick,duration,velocity in strokes),
                source_url='https://rhythmdictionary.com/p/'+entry['id'].removeprefix('rd:')))
    return tuple(rhythms)
