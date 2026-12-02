"""Written meter groups and their positions on the project tick axis."""
from itertools import accumulate
from fractions import Fraction

from lingfeng.music.model import PPQ


def default_groups(numerator, denominator):
    if numerator >= 6 and numerator % 3 == 0:
        return (3,) * (numerator // 3)
    if denominator >= 8 and numerator in (5, 7):
        return (2,) * ((numerator - 3) // 2) + (3,)
    return (1,) * numerator


def beat_groups(measure):
    return measure.beat_groups or default_groups(measure.numerator, measure.denominator)


def validate_groups(groups, numerator):
    if not isinstance(groups, (list, tuple)) or (groups and (
            any(type(size) is not int or size < 1 for size in groups) or sum(groups) != numerator)):
        raise ValueError('拍组之和必须等于拍号分子。')


def beat_spans(measure, start=0, *, units=False):
    """Nominal pulse bounds, excluding pulses which begin past a partial bar."""
    unit = PPQ * 4 // measure.denominator
    groups = (1,) * measure.numerator if units else beat_groups(measure)
    edges = tuple(accumulate((count * unit for count in groups), initial=start))
    return tuple((a, b) for a, b in zip(edges, edges[1:]) if a < start + measure.ticks)


def meter_label(measure, parentheses=False):
    numerator = str(measure.numerator)
    if measure.beat_groups:
        numerator = '+'.join(map(str, measure.beat_groups))
        if parentheses:
            numerator = '(' + numerator + ')'
    return f'{numerator}/{measure.denominator}'


def ruler_spans(project, bar, start):
    return beat_spans(project.measures[bar], start, units=project.notation.get('beat_lines') == 'units')


def beat_line_ticks(project, bar, start):
    if project.notation.get('beat_lines') == 'off':
        return ()
    return tuple(tick for tick, _ in ruler_spans(project, bar, start)[1:])


def beat_label(bar, spans, tick):
    for index, (left, right) in enumerate(spans, 1):
        if left <= tick < right:
            fraction = Fraction(tick - left, right - left)
            return f'{bar + 1}.{index}' + (f'+{fraction}' if fraction else '')
    return ''
