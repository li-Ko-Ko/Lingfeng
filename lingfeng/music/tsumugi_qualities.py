"""Written quality names published in Tsumugi-Chords' tsumugi_chords/theory.py.

Only chord nomenclature is used here. A parenthesized tension adds the written
degree; a thirteenth alone does not imply a ninth or eleventh.
"""

# Symbol base, Lingfeng quality, Harte base and Harte additions/omissions.
_BASES = (
    ('5', '5', '5', ''), ('', '', 'maj', ''), ('-5', '(b5)', 'maj', '*5,b5'),
    ('m', 'm', 'min', ''), ('dim', 'dim', 'dim', ''), ('aug', 'aug', 'aug', ''),
    ('sus2', 'sus2', 'sus2', ''), ('sus4', 'sus4', 'sus4', ''),
    ('6', '6', 'maj6', ''), ('7', '7', '7', ''), ('M7', 'maj7', 'maj7', ''),
    ('m6', 'm6', 'min6', ''), ('m7', 'm7', 'min7', ''), ('mM7', 'mM7', 'minmaj7', ''),
    ('7-5', '7b5', '7', '*5,b5'), ('m7-5', 'm7b5', 'hdim7', ''),
    ('aug7', '7#5', 'aug', 'b7'), ('augM7', 'maj7+5', 'aug', '7'),
    ('7sus4', '7sus4', 'sus4', 'b7'), ('dim7', 'dim7', 'dim7', ''),
    ('add9', 'add9', 'maj', '9'), ('madd9', 'madd9', 'min', '9'),
    ('69', '69', 'maj6', '9'), ('m69', 'm69', 'min6', '9'),
)
_TENSIONS = {
    '7': '9 13 b9 #9 #11 b13 9,13 9,b13 9,#11 b9,#9 b9,13 b9,b13 b9,#11 #9,13 #9,b13 #11,13 9,#11,13 9,#11,b13',
    '7-5': 'b13', 'M7': '9 b9 13 #11 9,13 9,#11 9,#11,13',
    'm7': '9 11 13 b9 9,11 9,13', 'mM7': '9 13', 'aug7': '9',
    'augM7': '#9', 'add9': '#11', 'm7-5': 'b9',
}


def build_aliases(relations):
    """Add only missing formulas and return both external spellings per quality."""
    aliases, additions = {}, {}
    for symbol, base, shorthand, alterations in _BASES:
        for tensions in ['', *_TENSIONS.get(symbol, '').split()]:
            name = symbol + (f'({tensions})' if tensions else '')
            formula = relations[base] + (tuple(tensions.split(',')) if tensions else ())
            code = next((code for code, degrees in relations.items() if degrees == formula), None)
            if code is None:
                code = name
                additions[code] = formula
            extra = ','.join(filter(None, (alterations, tensions)))
            harte = ':' + shorthand + (f'({extra})' if extra else '')
            aliases[name] = aliases[harte] = code
    return aliases, additions
