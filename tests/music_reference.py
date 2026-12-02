"""Reference timing: render complete legacy bars and independently intersect."""
import copy
from lingfeng.music.beat_groups import beat_groups
from lingfeng.music.model import Context, Measure, Note, PPQ, Project


def project_for_pattern(pattern):
    meter = {'waltz_bass': (3, 4), 'group_arpeggio': (6, 8)}.get(pattern, (4, 4))
    measures = [Measure(*meter) for _ in range(8)]
    return Project(measures=measures, contexts=[Context(0, sum(m.ticks for m in measures))])

def bar_events(chord,project,start,end):
    events=[]
    for a,b,measure in zip(project.starts,project.starts[1:],project.measures):
        if a>=end or b<=start:continue
        full=copy.deepcopy(chord);full.start=a;full.duration=b-a;full.notes=None
        unit = 4*PPQ//measure.denominator
        counts = beat_groups(measure)
        if chord.pattern=='sustained_bass_beats':
            played=[Note(a,b-a,full.pitches[0])]
            tick = a
            for count in counts:
                played.extend(Note(tick, count*unit, pitch) for pitch in full.pitches[1:])
                tick += count*unit
        elif chord.pattern in ('group_chords', 'group_arpeggio', 'waltz_bass'):
            played = []
            tick = a
            for index, count in enumerate(counts):
                if chord.pattern == 'waltz_bass':
                    pitches = full.pitches[:1] if index % 3 == 0 else full.pitches[1:]
                    played.extend(Note(tick, round(count*unit*chord.gate), p) for p in pitches)
                elif chord.pattern == 'group_chords' or count == 1:
                    played.extend(Note(tick, round(count*unit*chord.gate), p) for p in full.pitches)
                else:
                    played.append(Note(tick, round(unit*chord.gate), full.pitches[0]))
                    upper = full.pitches[1:]
                    for part in range(count - 1):
                        first = part*len(upper)//(count-1)
                        after = (part+1)*len(upper)//(count-1)
                        for pitch in upper[first:max(first+1,after)]:
                            played.append(Note(tick+(part+1)*unit, round(unit*chord.gate), pitch))
                tick += count*unit
        elif chord.pattern.startswith('alternating_'):
            bass, *upper = full.pitches
            fifth = next((pitch for pitch in upper if (pitch-upper[0])%12 in (6,7,8)), upper[0])-12
            played = []
            tick = a
            for i, count in enumerate(counts):
                length = count*unit
                played.append(Note(tick, round(length*chord.gate), bass if i%2==0 else fifth))
                if chord.pattern == 'alternating_offbeat':
                    offbeat = unit if count > 1 else unit//2
                    played.extend(Note(tick+length-offbeat, round(offbeat*chord.gate), p) for p in upper)
                tick += length
            if chord.pattern != 'alternating_offbeat':
                step = PPQ if chord.pattern == 'alternating_quarters' else PPQ//2
                played.extend(Note(t, min(b-t,round(step*chord.gate)), p) for t in range(a,b,step) for p in upper)
        else:played=full.render_notes()
        for n in played:
            left=max(start,n.start);right=min(end,n.end)
            if left<right:events.append((left,right-left,n.pitch,chord.velocity))
    return sorted(events)
