"""Integer-tick MIDI import quantization and local triplet recognition."""
from bisect import bisect_left, bisect_right
import copy

from lingfeng.music.model import PPQ


GRID_DENOMINATORS = (1, 2, 4, 8, 16, 32, 64, 128)
DEFAULT_TRIPLET_DENOMINATORS = (2, 4, 8, 16)


def normalize_triplet_denominators(value):
    if not isinstance(value, (list, tuple, set, frozenset)):
        return DEFAULT_TRIPLET_DENOMINATORS
    enabled = {item for item in value if type(item) is int}
    return tuple(d for d in GRID_DENOMINATORS if d in enabled)


def nearest(tick, grid, origin=0):
    return origin + ((int(tick) - origin + grid // 2) // grid) * grid


def _triplet_grids(onsets, grid, base, denominators):
    """Find evidence for both interior pulses of a three-part time span.

    Only attacks close to a supported pulse (or its binary subdivision) use
    the local grid. Other voices can continue on a straight grid alongside it.
    """
    matches = {}

    def nearby(tick, tolerance):
        return onsets[bisect_left(onsets, tick - tolerance):bisect_right(onsets, tick + tolerance)]

    for denominator in denominators:
        pulse = 8 * PPQ // (3 * denominator)
        # A long group can start on any beat, including beat two of 4/4.
        stride = min(PPQ // 4, 3 * pulse // 2)
        tolerance = max(1, round(min(grid, pulse, stride) * .18))
        regular = min(grid, 3 * pulse // 4)
        windows = set()
        for t in onsets:
            start = nearest(t - pulse, stride, base)
            if start >= base and abs(t - start - pulse) <= tolerance:
                windows.add(start)

        for start in sorted(windows):
            first = nearby(start + pulse, tolerance)
            second = nearby(start + 2 * pulse, tolerance)
            if not first or not second:
                continue
            internal = (min(first, key=lambda t: abs(t - start - pulse)),
                        min(second, key=lambda t: abs(t - start - 2 * pulse)))
            straight_error = sum(abs(t - nearest(t, regular, base)) for t in internal)
            triplet_error = sum(abs(t - target) for t, target in zip(internal, (start + pulse, start + 2 * pulse)))
            if triplet_error >= .6 * straight_error:
                continue

            parts = [start + i * pulse for i in range(3)]
            split = [pulse >= 40 and bool(nearby(part + pulse // 2, tolerance // 2)) for part in parts]
            if all(split):
                # Six even attacks provide evidence for the smaller triplets.
                continue
            for part, divided in zip(parts, split):
                step = pulse // 2 if divided else pulse
                for target in range(part, part + pulse, step):
                    for t in nearby(target, min(tolerance, round(step * .18))):
                        error = abs(t - target)
                        previous = matches.get(t)
                        if previous is None or (error, step) < previous[:2]:
                            matches[t] = (error, step, target)
    return {t: (step, target) for t, (_, step, target) in matches.items()}


def quantize_notes(notes, grid=240, protect_triplets=False, origin=0, starts=None, triplet_denominators=None):
    if not grid:
        return copy.deepcopy(notes)
    if grid < 20:
        raise ValueError('量化格点过小。')
    source = sorted(notes, key=lambda n: (n.start, n.pitch))
    onsets = sorted({n.start for n in source})
    anchors = sorted(set([origin, *(starts or [])]))
    local = {}
    if protect_triplets:
        enabled = normalize_triplet_denominators(triplet_denominators)
        for index, base in enumerate(anchors):
            left = bisect_left(onsets, base)
            right = bisect_left(onsets, anchors[index + 1]) if index + 1 < len(anchors) else len(onsets)
            local.update(_triplet_grids(onsets[left:right], grid, base, enabled))

    def timing(t):
        if t in local:
            return local[t]
        index = bisect_right(anchors, t)
        return grid, anchors[index - 1] if index else origin

    result = []
    for old in source:
        note = copy.deepcopy(old)
        step, base = timing(old.start)
        note.start = max(origin, nearest(old.start, step, base))
        end = nearest(old.end, step, base)
        if old.start in local:
            # A simultaneous straight-grid voice can release before the next
            # triplet pulse, especially with half- and whole-note triplets.
            straight_base = anchors[max(0, bisect_right(anchors, old.end) - 1)]
            straight_end = nearest(old.end, grid, straight_base)
            if straight_end > note.start and abs(old.end - straight_end) < abs(old.end - end):
                end = straight_end
        index = bisect_right(onsets, old.start)
        if index < len(onsets) and abs(old.end - onsets[index]) <= step * .18:
            following = onsets[index]
            end = nearest(following, *timing(following))
        note.duration = end - note.start if end > note.start else min(grid, step)
        result.append(note)
    return result
