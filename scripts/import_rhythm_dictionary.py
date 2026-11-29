"""Compile the public Rhythm Dictionary pattern pages into Lingfeng's rhythm-only catalog.

Pass the saved /__data.json index, a directory of /p/<id>/__data.json pages
named <id>.json, and an output path. No network access is needed at build time.
"""
import argparse
import json
from functools import lru_cache
from pathlib import Path


PPQ = 960
GM = {'kick':36, 'snare':38, 'rim':37, 'clap':39, 'hat':42, 'hat-open':46,
      'pedal-hat':44, 'ride':51, 'tom-lo':45, 'tom-hi':50, 'conga-lo':64,
      'conga-hi':63, 'shaker':70, 'bell':56, 'clave':75}


def page(path):
    values = json.loads(path.read_bytes())['nodes'][-1]['data']

    @lru_cache(maxsize=None)
    def unpack(index):
        if index < 0:
            return None
        value = values[index]
        if isinstance(value, list):
            return [unpack(item) for item in value]
        if isinstance(value, dict):
            return {key:unpack(item) for key,item in value.items()}
        return value

    return unpack(0)


def convert(pattern, family):
    upper, lower = pattern['meter'].split('/')
    meter = [sum(map(int, upper.split('+'))), int(lower)]
    cycle = PPQ * 4 * meter[0] // meter[1] * pattern['bars']
    tags = ['Rhythm Dictionary', family, pattern['style'], pattern['feel'],
            *pattern.get('cells', []), pattern['meter']]
    parts = pattern['parts']
    instruments = [part for part in ('piano','guitar','bass','drums','clave') if part in parts]
    tags.extend('Source: '+part.title() for part in instruments)
    drums = {}
    for part in ('drums','clave'):
        for event in parts.get(part, {}).get('events', []):
            tick = round(event['at'] * PPQ)
            pitch = GM[event.get('voice', part)]
            if not 0 <= tick < cycle:
                raise ValueError(f"Drum attack outside the cycle in {pattern['id']}")
            key = (tick, pitch)
            drums[key] = max(drums.get(key, 0), 108 if event.get('accent') else 84)
    comp = {}
    for part in ('piano','guitar'):
        strokes = {}
        for event in parts.get(part, {}).get('events', []):
            tick = round(event['at'] * PPQ)
            duration = min(cycle - tick, max(1, round((event['at']+event['dur']) * PPQ)-tick))
            if not 0 <= tick < cycle:
                raise ValueError(f"Comp attack outside the cycle in {pattern['id']}")
            # Reduce simultaneous notes to one chord attack. Discard the source pitches.
            old_duration, old_velocity = strokes.get(tick, (0, 0))
            strokes[tick] = max(duration, old_duration), max(108 if event.get('accent') else 84, old_velocity)
        if strokes:
            comp[part] = [[tick, *stroke] for tick,stroke in sorted(strokes.items())]
    return dict(id='rd:'+pattern['id'], name=pattern['name'], family=family, instruments=instruments,
                tags=list(dict.fromkeys(tags)), meter=meter, bars=pattern['bars'],
                bpm=pattern['bpm']['default'], comp=comp,
                drums=[[tick, pitch, velocity, min(PPQ//8, cycle-tick)]
                       for (tick,pitch),velocity in sorted(drums.items())])


def compile_catalog(index, directory, target):
    catalog = page(index)
    entries = []
    for shelf in catalog['shelves']:
        for card in shelf['cards']:
            pattern = page(directory/(card['id']+'.json'))['pattern']
            if pattern['id'] != card['id']:
                raise ValueError(f"Pattern page differs from index for {card['id']}")
            entry = convert(pattern, shelf['label'])
            if not entry['drums'] and not entry['comp']:
                raise ValueError(f"No playable rhythm for {entry['id']}")
            entries.append(entry)
    if len({entry['id'] for entry in entries}) != len(entries) or len(entries) != catalog['count']:
        raise ValueError('The source index and compiled catalog have different inventories.')
    lines = [json.dumps(entry, ensure_ascii=False, separators=(',',':')) for entry in entries]
    target.write_text('[\n'+',\n'.join(lines)+'\n]\n', encoding='utf-8')
    print(f"{len(entries)} grooves, {sum(bool(e['drums']) for e in entries)} drum patterns, "
          f"{sum(len(e['comp']) for e in entries)} instrument comping rhythms")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('index','directory','output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    compile_catalog(args.index, args.directory, args.output)
