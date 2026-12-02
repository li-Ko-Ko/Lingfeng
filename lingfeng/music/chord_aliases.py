"""Case-sensitive chord suffixes shared by ABC, Roman input and catalogue search."""
import re

from lingfeng.music.quality_catalog import (BUILTIN_CODES, EXPLICIT_SUFFIXES, FORMULA_NAMES,
                                          QUALITY_RELATIONS, TSUMUGI_ALIASES, project_quality_codes, written_quality)
from lingfeng.platform.i18n import tr

_LEGACY = {'maj': '', 'M': '', 'min': 'm', '°': 'dim', '°7': 'dim7',
           'ø': 'm7b5', 'ø7': 'm7b5', '+': 'aug', 'm(maj7)': 'mM7', 'mMaj7': 'mM7'}
_BUILTINS = {**TSUMUGI_ALIASES, **{code: code for code in QUALITY_RELATIONS if code in BUILTIN_CODES}, **_LEGACY}
_BUILTINS.update((name, code) for code, name in EXPLICIT_SUFFIXES.items())

_LETTERS = dict(zip('CDEFGAB', (0, 2, 4, 5, 7, 9, 11)))
_SYMBOL = re.compile(r'([A-Ga-g])([#b]{0,2})([^/]*)(?:/([A-Ga-g][#b]{0,2}|[b#]?[1-7]))?')
NO_CHORD = frozenset(('N.C.', 'N.C', 'NC', 'N', 'X', '?'))


def normalize(alias):
    return alias.strip().replace('♭', 'b').replace('♯', '#')


def primary(code):
    return FORMULA_NAMES.get(QUALITY_RELATIONS[code], (code,))[0]


def builtin_quality(alias):
    if alias in _BUILTINS:
        return _BUILTINS[alias]
    match = re.fullmatch(r'(7|m7|maj7|M7)\(\s*([b#]?(?:9|11|13)(?:\s*,\s*[b#]?(?:9|11|13))*)\s*\)', alias)
    if match:
        # Alternate input order for a known tension list is a parser convenience.
        tensions = tuple(sorted((item.strip() for item in match[2].split(',')),
                                key=lambda d:(int(d.lstrip('#b')),d.count('#')-d.count('b'))))
        names = FORMULA_NAMES.get(QUALITY_RELATIONS[match[1]] + tensions)
        return names[0] if names else None
    return None


def quality_from_suffix(alias):
    from lingfeng.platform.chord_preferences import custom_aliases, named_qualities
    alias = normalize(alias)
    builtin = builtin_quality(alias)
    if builtin is not None:
        return builtin
    names = {**custom_aliases(), **named_qualities()}
    if alias in names:
        return names[alias]
    matches = [code for code in project_quality_codes() if written_quality(code) == alias]
    return matches[0] if len(matches) == 1 else None


def aliases_for(code, *, custom=None):
    code = primary(code)
    if custom is None:
        from lingfeng.platform.chord_preferences import named_qualities
        source = {**_BUILTINS, **named_qualities()}
    else:
        source = custom
    return [name for name, target in source.items() if name and name != written_quality(code) and primary(target) == code]


def replace_aliases(current, quality, names):
    """Validate the complete edit before replacing this quality's custom aliases."""
    code = primary(quality)
    result = {alias: target for alias, target in current.items() if primary(target) != code}
    for name in names:
        alias = normalize(name)
        if alias.upper() in NO_CHORD or alias.startswith(('b','#','i','I','v','V')):
            raise ValueError(tr('别名 {0} 与根音、罗马级数或无和弦记号冲突。', name))
        if not re.fullmatch(r'[\w+°øΔ-][\w+°øΔ#-]*(?:\([#b*]?\d+(?:,[#b*]?\d+)*\))?', alias) or len(alias)>48:
            raise ValueError(tr('和弦别名无效：{0}', name))
        if re.search('-(?=[b#]?[ivIVA-G])',alias):
            raise ValueError(tr('和弦别名无效：{0}', name))
        from lingfeng.platform.chord_preferences import named_qualities
        known = builtin_quality(alias)
        if known is None:
            known = named_qualities().get(alias)
        if known is None:
            known = result.get(alias)
        if known is not None and primary(known) != code:
            raise ValueError(tr('别名 {0} 已用于 {1}，请选择其他写法。', alias, 'C'+known))
        if builtin_quality(alias) is None:
            result[alias] = code
    return result


def parse_symbol(text):
    """Return (root pitch class, stored quality, bass pitch class, flat root)."""
    match = _SYMBOL.fullmatch(normalize(text))
    if not match:
        return None
    letter, accidental, suffix, bass = match.groups()
    quality = quality_from_suffix(suffix)
    if quality is None:
        return None
    root = (_LETTERS[letter.upper()] + accidental.count('#') - accidental.count('b')) % 12
    bass_pc = None
    if bass:
        if bass[-1].isdigit():
            if not suffix.startswith(':'):
                return None
            degree = int(bass[-1]) - 1
            bass_pc = root + (0, 2, 4, 5, 7, 9, 11)[degree]
            bass_pc = (bass_pc + bass.count('#') - bass.count('b')) % 12
        else:
            bass_pc = (_LETTERS[bass[0].upper()] + bass[1:].count('#') - bass[1:].count('b')) % 12
    return root, quality, bass_pc, 'b' in accidental
