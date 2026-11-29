"""Periods and bar boundaries shared by performance-template capture."""
from bisect import bisect_left

from lingfeng.platform.i18n import tr


def complete_cycle(signatures):
    """Return the shortest whole period and its exact number of repetitions."""
    if not signatures:
        return 0, 0
    prefix = [0] * len(signatures)
    for i in range(1, len(signatures)):
        matched = prefix[i-1]
        while matched and signatures[i] != signatures[matched]:
            matched = prefix[matched-1]
        if signatures[i] == signatures[matched]:
            matched += 1
        prefix[i] = matched
    period = len(signatures) - prefix[-1]
    if len(signatures) % period:
        return len(signatures), 1
    return period, len(signatures) // period


def complete_bar_range(project, start, end):
    """Map an exact half-open project-tick interval to whole bars."""
    starts = project.starts
    a, b = bisect_left(starts, start), bisect_left(starts, end)
    if a >= b or b >= len(starts) or starts[a] != start or starts[b] != end:
        raise ValueError(tr('选区的起点和终点都须位于小节线上，请选择完整小节。'))
    return a, b


def cycle_summary(period, repetitions):
    return tr('选区共 {0} 小节，完整循环 {1} 小节 × {2}。', period * repetitions, period, repetitions)


def bar_signatures(project, first, end, events):
    """Describe both attacks and continuations. Empty bars and meter remain significant.

    Each event is (absolute onset, absolute release, musical identity). A cut
    tie and a new attack at a barline are distinct, even with identical pitch.
    """
    starts = project.starts
    rows = [[] for _ in range(end-first)]
    for onset, release, identity in events:
        lower, upper = max(onset, starts[first]), min(release, starts[end])
        if lower >= upper:
            continue
        index = max(first, bisect_left(starts, lower+1)-1)
        while index < end and starts[index] < upper:
            left, right = starts[index:index+2]
            rows[index-first].append((max(0,lower-left), min(right,upper)-left,
                                      onset >= left, release <= right, identity))
            index += 1
    return [(bar.numerator, bar.denominator, tuple(sorted(row)))
            for bar, row in zip(project.measures[first:end], rows)]
