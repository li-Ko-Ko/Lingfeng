"""Supported chord degrees from PyChord's public QualityManager API.

The static table keeps model/version imports dependency-free and deterministic.
Legacy qualities lead the table so ambiguous MIDI keeps its existing labels.
PyChord 1.4.2 supplies the upstream names and aliases. Lingfeng also supports
close-position add2 and the altered dominant seventh with both #9 and b13.
See docs/THIRD_PARTY.md for upstream source and MIT licensing.
"""
from collections import defaultdict
import re
from lingfeng.music.tsumugi_qualities import build_aliases

YUE2_QUALITIES = ('', 'm', 'dim', 'aug', '7', 'maj7', 'm7', 'dim7', 'm7b5',
                  'sus4', 'sus2', '6', 'm6', '7sus4', 'mM7')

QUALITY_RELATIONS = {'': ('1', '3', '5'),
 'm': ('1', 'b3', '5'),
 '7': ('1', '3', '5', 'b7'),
 '7b5': ('1', '3', 'b5', 'b7'),
 'maj7': ('1', '3', '5', '7'),
 'm7': ('1', 'b3', '5', 'b7'),
 'mM7': ('1', 'b3', '5', '7'),
 'dim': ('1', 'b3', 'b5'),
 'm7b5': ('1', 'b3', 'b5', 'b7'),
 'aug': ('1', '3', '#5'),
 'sus2': ('1', '2', '5'),
 'sus4': ('1', '4', '5'),
 'add2': ('1', '2', '3', '5'),
 '6': ('1', '3', '5', '6'),
 'm6': ('1', 'b3', '5', '6'),
 '9': ('1', '3', '5', 'b7', '9'),
 'm9': ('1', 'b3', '5', 'b7', '9'),
 'maj9': ('1', '3', '5', '7', '9'),
 'dim7': ('1', 'b3', 'b5', 'bb7'),
 '7sus4': ('1', '4', '5', 'b7'),
 '5': ('1', '5'),
 'no5': ('1', '3'),
 'omit5': ('1', '3'),
 'm(no5)': ('1', 'b3'),
 'm(omit5)': ('1', 'b3'),
 'maj': ('1', '3', '5'),
 'min': ('1', 'b3', '5'),
 '-': ('1', 'b3', '5'),
 '(b5)': ('1', '3', 'b5'),
 'sus': ('1', '4', '5'),
 '6b5': ('1', '3', 'b5', '6'),
 '6-5': ('1', '3', 'b5', '6'),
 '7-5': ('1', '3', 'b5', 'b7'),
 '7+5': ('1', '3', '#5', 'b7'),
 '7#5': ('1', '3', '#5', 'b7'),
 'm7-5': ('1', 'b3', 'b5', 'b7'),
 'm7+5': ('1', 'b3', '#5', 'b7'),
 'm7#5': ('1', 'b3', '#5', 'b7'),
 'M7': ('1', '3', '5', '7'),
 'maj7+5': ('1', '3', '#5', '7'),
 'M7+5': ('1', '3', '#5', '7'),
 'mmaj7': ('1', 'b3', '5', '7'),
 'add4': ('1', '3', '4', '5'),
 'majadd4': ('1', '3', '4', '5'),
 'Madd4': ('1', '3', '4', '5'),
 'madd4': ('1', 'b3', '4', '5'),
 'add9': ('1', '3', '5', '9'),
 'majadd9': ('1', '3', '5', '9'),
 'Madd9': ('1', '3', '5', '9'),
 'madd9': ('1', 'b3', '5', '9'),
 'sus4add9': ('1', '4', '5', '9'),
 'sus4add2': ('1', '2', '4', '5'),
 '2': ('1', '3', '5', '9'),
 'add11': ('1', '3', '5', '11'),
 '4': ('1', '3', '5', '11'),
 'm69': ('1', 'b3', '5', '6', '9'),
 '69': ('1', '3', '5', '6', '9'),
 'M9': ('1', '3', '5', '7', '9'),
 '9sus4': ('1', '4', '5', 'b7', '9'),
 '7-9': ('1', '3', '5', 'b7', 'b9'),
 '7b9': ('1', '3', '5', 'b7', 'b9'),
 '7(b9)': ('1', '3', '5', 'b7', 'b9'),
 '7+9': ('1', '3', '5', 'b7', '#9'),
 '7#9': ('1', '3', '5', 'b7', '#9'),
 '9-5': ('1', '3', 'b5', 'b7', '9'),
 '9b5': ('1', '3', 'b5', 'b7', '9'),
 '9+5': ('1', '3', '#5', 'b7', '9'),
 '9#5': ('1', '3', '#5', 'b7', '9'),
 '7#9b5': ('1', '3', 'b5', 'b7', '#9'),
 '7#9#5': ('1', '3', '#5', 'b7', '#9'),
 'm7b9b5': ('1', 'b3', 'b5', 'b7', 'b9'),
 '7b9b5': ('1', '3', 'b5', 'b7', 'b9'),
 '7b9#5': ('1', '3', '#5', 'b7', 'b9'),
 '7+11': ('1', '3', '5', 'b7', '#11'),
 '7#11': ('1', '3', '5', 'b7', '#11'),
 'maj7+11': ('1', '3', '5', '7', '#11'),
 'M7+11': ('1', '3', '5', '7', '#11'),
 'maj7#11': ('1', '3', '5', '7', '#11'),
 'M7#11': ('1', '3', '5', '7', '#11'),
 '7-13': ('1', '3', '5', 'b7', 'b13'),
 '7b13': ('1', '3', '5', 'b7', 'b13'),
 'm7add11': ('1', 'b3', '5', 'b7', '11'),
 'maj7add11': ('1', '3', '5', '7', '11'),
 'M7add11': ('1', '3', '5', '7', '11'),
 'mmaj7add11': ('1', 'b3', '5', '7', '11'),
 'mM7add11': ('1', 'b3', '5', '7', '11'),
 'maj7add13': ('1', '3', '5', '7', '13'),
 'M7add13': ('1', '3', '5', '7', '13'),
 '7b9#9': ('1', '3', '5', 'b7', 'b9', '#9'),
 '7b9#11': ('1', '3', '5', 'b7', 'b9', '#11'),
 '7#9#11': ('1', '3', '5', 'b7', '#9', '#11'),
 '9+11': ('1', '3', '5', 'b7', '9', '#11'),
 '9#11': ('1', '3', '5', 'b7', '9', '#11'),
 '11': ('1', '3', '5', 'b7', '9', '11'),
 'm11': ('1', 'b3', '5', 'b7', '9', '11'),
 '7b9b13': ('1', '3', '5', 'b7', 'b9', '11', 'b13'),
 '13': ('1', '3', '5', 'b7', '9', '11', '13'),
 '13-9': ('1', '3', '5', 'b7', 'b9', '11', '13'),
 '13b9': ('1', '3', '5', 'b7', 'b9', '11', '13'),
 '13+9': ('1', '3', '5', 'b7', '#9', '11', '13'),
 '13#9': ('1', '3', '5', 'b7', '#9', '11', '13'),
 '13+11': ('1', '3', '5', 'b7', '9', '#11', '13'),
 '13#11': ('1', '3', '5', 'b7', '9', '#11', '13'),
 'maj13': ('1', '3', '5', '7', '9', '11', '13'),
 'M13': ('1', '3', '5', '7', '9', '11', '13'),
 '7#9b13': ('1', '3', '5', 'b7', '#9', 'b13')}

TSUMUGI_ALIASES, TSUMUGI_ADDITIONS = build_aliases(QUALITY_RELATIONS)
QUALITY_RELATIONS.update(TSUMUGI_ADDITIONS)
# SheetSage2-Refined publishes the same 62 suffixes as Tsumugi-Chords.
# Register the conventional spellings as selectable names; Harte is an input syntax.
for _name, _base in TSUMUGI_ALIASES.items():
    if not _name.startswith(':'):
        QUALITY_RELATIONS.setdefault(_name, QUALITY_RELATIONS[_base])

# PyChord's stored quality includes a natural 11. Spell it in symbols to
# distinguish it from Tsumugi's six-note 7(b9,b13).
EXPLICIT_SUFFIXES = {'7b9b13': '7(b9,11,b13)'}


def written_quality(code):
    return EXPLICIT_SUFFIXES.get(code, code.partition('@')[0])

_MAJOR=(0,2,4,5,7,9,11)
def _pitch(degree):
    value=int(degree.lstrip('b#'))-1
    return _MAJOR[value%7]+12*(value//7)+degree.count('#')-degree.count('b')

def chord_coordinate(pitches):
    """C, C#/Db, D, ..., B. Octaves, repetitions and spelling fold together."""
    coordinate = [0] * 12
    for pitch in pitches:
        coordinate[pitch % 12] = 1
    return tuple(coordinate)


class _QualityTable(dict):
    """An open chord can still read its embedded formula after a user removes its alias."""

    def __init__(self, value, entries=()):
        super().__init__(entries)
        self.value = value

    def __missing__(self, code):
        if not isinstance(code,str) or '@' not in code:
            raise KeyError(code)
        name, formula = code.split('@',1)
        degrees = tuple(formula.split('.'))
        try:
            custom_code(name,degrees)
        except ValueError:
            raise KeyError(code) from None
        return self.value(name,degrees)

    def __contains__(self, code):
        if super().__contains__(code):
            return True
        try:
            self.__missing__(code)
        except KeyError:
            return False
        return True


QUALITY_RELATIONS = _QualityTable(lambda name,degrees:degrees, QUALITY_RELATIONS)
QUALITIES = _QualityTable(lambda name,degrees:tuple(map(_pitch,degrees)))
QUALITY_DEGREES = _QualityTable(lambda name,degrees:tuple(int(d.lstrip('b#')) for d in degrees))
FORMULA_NAMES = defaultdict(list)
COORDINATE_INDEX = defaultdict(list)
QUALITY_ORDER_INDEX = {}


def _register(code, degrees):
    names = FORMULA_NAMES[degrees]
    if not names:
        tones = tuple(map(_pitch, degrees))
        # Keep the formula in the index so a later alias immediately appears on all roots.
        for root in range(12):
            complete = chord_coordinate(root + n for n in tones)
            COORDINATE_INDEX[complete].append((root, degrees, False))
            if '5' in degrees:
                reduced = chord_coordinate(root + n for n, degree in zip(tones, degrees) if degree != '5')
                if reduced != complete and sum(reduced) >= 2:
                    COORDINATE_INDEX[reduced].append((root, degrees, True))
        numbers = tuple(int(d.lstrip('b#')) for d in degrees)
    else:
        tones = QUALITIES[names[0]]
        numbers = QUALITY_DEGREES[names[0]]
    names.append(code)
    QUALITY_ORDER_INDEX[code] = max(QUALITY_ORDER_INDEX.values(),default=-1) + 1
    QUALITIES[code] = tones
    QUALITY_DEGREES[code] = numbers
    QUALITY_RELATIONS[code] = degrees


for _code, _formula in QUALITY_RELATIONS.items():
    _register(_code, _formula)

BUILTIN_CODES = frozenset(QUALITIES)
_project_codes = set()


def custom_code(name, degrees):
    """An immutable project key includes the written formula to prevent cross-project collisions."""
    if (not isinstance(name, str) or len(name) > 48 or
            not re.fullmatch(r'[\w+°øΔ-][\w+°øΔ#-]*(?:\([#b*]?\d+(?:,[#b*]?\d+)*\))?', name)
            or name.startswith(('b','#','i','I','v','V')) or name.upper() in ('N','X','NC')
            or re.search(r'-(?=[b#]?[ivIVA-G])',name)):
        raise ValueError('和弦性质名称无效。')
    if (not isinstance(degrees, (list,tuple)) or not 2 <= len(degrees) <= 16
            or degrees[0] != '1' or any(not isinstance(d,str) or not re.fullmatch(
                r'(?:bb|##|b|#)?(?:[1-9]|1[0-5])',d) for d in degrees)
            or len(set(degrees)) != len(degrees)):
        raise ValueError('音级须以 1 开头，可使用 b、#、bb、## 和 1–15 的音级，每项只写一次。')
    return name + '@' + '.'.join(degrees)


def restore_quality(code, *, from_project=False):
    """Decode an LFS quality without replacing a definition already used by another score."""
    if isinstance(code,str) and '@' in code and code not in QUALITIES.keys():
        name, formula = code.split('@',1)
        degrees = tuple(formula.split('.'))
        if custom_code(name,degrees) != code:
            raise ValueError('和弦性质定义无效。')
        _register(code,degrees)
        QUALITY_LABELS[code] = _LABELS_BY_DEGREES.get(degrees, name)
    if from_project and isinstance(code,str) and code in QUALITIES and code not in BUILTIN_CODES:
        _project_codes.add(code)
    return code


def project_quality_codes():
    return frozenset(_project_codes)


def discard_inactive_names(active):
    for code in set(QUALITIES) - active:
        degrees = QUALITY_RELATIONS.pop(code)
        names = FORMULA_NAMES[degrees]
        names.remove(code)
        if not names:
            del FORMULA_NAMES[degrees]
            for coordinate, matches in list(COORDINATE_INDEX.items()):
                matches[:] = [match for match in matches if match[1] != degrees]
                if not matches:
                    del COORDINATE_INDEX[coordinate]
        del QUALITIES[code], QUALITY_DEGREES[code], QUALITY_LABELS[code], QUALITY_ORDER_INDEX[code]

_YUE2_BY_PITCH_SET = {
    frozenset(pitch % 12 for pitch in QUALITIES[code]): code for code in YUE2_QUALITIES
}


def yue2_lossless_quality(quality):
    """Return the YuE2 quality with the same root-relative pitch classes."""
    if quality in YUE2_QUALITIES:
        return quality
    return _YUE2_BY_PITCH_SET.get(frozenset(pitch % 12 for pitch in QUALITIES[quality]))


# Display names are shared by editing, context menus and the complete catalogue.
_BASE_LABELS={
    '7(13)':'属七加十三和弦',
    '7(9,13)':'属七加九与十三和弦',
    '7(9,b13)':'属七加九降十三和弦',
    '7(b9,13)':'属七降九加十三和弦',
    '7(b9,b13)':'属七加降九与降十三和弦（六音）',
    '7(#9,13)':'属七升九加十三和弦',
    '7(#11,13)':'属七升十一加十三和弦',
    '7(9,#11,b13)':'属九升十一降十三和弦',
    'M7(b9)':'大七降九和弦',
    'M7(9,13)':'大九加十三和弦',
    'M7(9,#11)':'大九升十一和弦',
    'M7(9,#11,13)':'大十三升十一和弦',
    'm7(13)':'小七加十三和弦',
    'm7(b9)':'小七降九和弦',
    'm7(9,13)':'小九加十三和弦',
    'mM7(9)':'小大七加九和弦',
    'mM7(13)':'小大七加十三和弦',
    '7-5(b13)':'属七降五降十三和弦',
    'augM7(#9)':'增大七升九和弦',
    'add9(#11)':'加九升十一和弦',
    '':'大三和弦','m':'小三和弦','7':'属七和弦','7b5':'属七降五和弦','maj7':'大七和弦',
    'm7':'小七和弦','mM7':'小大七和弦','dim':'减三和弦','m7b5':'半减七和弦','aug':'增三和弦',
    'sus2':'挂二和弦','sus4':'挂四和弦','add2':'加二和弦','6':'大六和弦','m6':'小六和弦',
    '9':'属九和弦','m9':'小九和弦','maj9':'大九和弦','dim7':'减七和弦','7sus4':'挂四属七和弦',
    '5':'五和弦','no5':'省五大和弦','m(no5)':'省五小和弦','(b5)':'大三降五和弦',
    '6b5':'大六降五和弦','7#5':'属七升五和弦','m7#5':'小七升五和弦','maj7+5':'大七升五和弦',
    'add4':'加四和弦','madd4':'小加四和弦','add9':'加九和弦','madd9':'小加九和弦',
    'sus4add9':'挂四加九和弦','sus4add2':'挂四加二和弦','add11':'加十一和弦',
    'm69':'小六九和弦','69':'大六九和弦','9sus4':'挂四属九和弦','7b9':'属七降九和弦',
    '7#9':'属七升九和弦','9b5':'属九降五和弦','9#5':'属九升五和弦',
    '7#9b5':'属七升九降五和弦','7#9#5':'属七升九升五和弦','m7b9b5':'小七降九降五和弦',
    '7b9b5':'属七降九降五和弦','7b9#5':'属七降九升五和弦','7#11':'属七升十一和弦',
    'maj7#11':'大七升十一和弦','7b13':'属七降十三和弦','m7add11':'小七加十一和弦',
    'maj7add11':'大七加十一和弦','mM7add11':'小大七加十一和弦','maj7add13':'大七加十三和弦',
    '7b9#9':'属七降九升九和弦','7b9#11':'属七降九升十一和弦','7#9#11':'属七升九升十一和弦',
    '7#9b13':'属七升九降十三和弦',
    '9#11':'属九升十一和弦','11':'属十一和弦','m11':'小十一和弦','7b9b13':'属七降九降十三和弦（含自然十一音）',
    '13':'属十三和弦','13b9':'属十三降九和弦','13#9':'属十三升九和弦',
    '13#11':'属十三升十一和弦','maj13':'大十三和弦',
}
# Alias labels follow the same written degrees, not merely pitch-class equality
# (dim7's bb7 must remain a seventh and add9 must not turn into add2).
_LABELS_BY_DEGREES={QUALITY_RELATIONS[code]:label for code,label in _BASE_LABELS.items() if code in QUALITY_RELATIONS}
QUALITY_LABELS = _QualityTable(lambda name,degrees:_LABELS_BY_DEGREES.get(degrees,name),
    {code:_BASE_LABELS.get(code,_LABELS_BY_DEGREES.get(degrees,code+' 和弦')) for code,degrees in QUALITY_RELATIONS.items()})


def quality_label(code):
    return QUALITY_LABELS[code]


def degree_formula(code):
    return ' '.join(QUALITY_RELATIONS[code])
