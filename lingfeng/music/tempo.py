"""Convert written metronome marks to the quarter-note clock used by MIDI."""
from fractions import Fraction
from lingfeng.platform.i18n import tr


QUARTER = '1/4'
# Four quarter notes per minute still fit the SMF 24-bit microsecond field.
MIN_QPM, MAX_QPM = 4, 2400
COMMON_UNITS = ('1', '3/4', '1/2', '3/8', QUARTER, '3/16', '1/8', '3/32', '1/16', '1/32')
XML_BEATS = {name: Fraction(1, 2**power) for power, name in enumerate(
    ('whole', 'half', 'quarter', 'eighth', '16th', '32nd', '64th', '128th', '256th', '512th', '1024th'))}
XML_BEATS.update(breve=Fraction(2), long=Fraction(4), maxima=Fraction(8))


def quarter_beats(unit):
    return float(Fraction(unit) * 4)


def playback_tempo(value):
    if not MIN_QPM <= value <= MAX_QPM:
        raise ValueError(tr('实际播放速度须为每分钟 {0} 至 {1} 个四分音符。', MIN_QPM, MAX_QPM))
    return float(value)


def valid_unit(unit):
    if not isinstance(unit, str) or not unit or len(unit) > 24:
        return False
    try:
        length = Fraction(unit)
    except (ValueError, ZeroDivisionError):
        return False
    return length > 0 and str(length) == unit


def dotted_length(length, dots):
    return length * (2 - Fraction(1, 2**dots))


def xml_beat(unit):
    length = Fraction(unit)
    for name, base in XML_BEATS.items():
        if base <= length < 2 * base:
            for dots in range(9):
                if dotted_length(base, dots) == length:
                    return name, dots
    return None


def rate_text(value):
    return f'{value:.12f}'.rstrip('0').rstrip('.')
