"""Creation defaults, quick chord catalogue and chord-degree shortcuts.

These preferences belong to the user, not the project. Dialogs edit copies and
the main window applies them only after confirmation.
"""

from lingfeng.music.quality_catalog import (BUILTIN_CODES, QUALITY_RELATIONS, YUE2_QUALITIES,
                                          custom_code, discard_inactive_names, project_quality_codes, restore_quality)


DEFAULT_VELOCITIES = {'melody': 92, 'instrument': 80, 'harmony': 72}
DEFAULT_QUICK_QUALITIES = YUE2_QUALITIES

_velocities = dict(DEFAULT_VELOCITIES)
_quick = list(DEFAULT_QUICK_QUALITIES)
_include_instrument = False
_degree_chord_sizes = (3,) * 7
_relative_major = True
_aliases = {}
_named_qualities = {}
_alias_codes = set()
DEFAULT_SCAN_RANGES = (24, 47, 48, 83)
_scan_ranges = DEFAULT_SCAN_RANGES


def valid_scan_ranges(values):
    if not isinstance(values, (list, tuple)) or len(values) != 4:
        return False
    if any(type(pitch) is not int or not 21 <= pitch <= 108 for pitch in values):
        return False
    a, b, c, d = values
    return a <= b and c <= d and (b < c or d < a)


def chord_scan_ranges():
    return _scan_ranges


def set_chord_scan_ranges(values):
    global _scan_ranges
    if not valid_scan_ranges(values):
        raise ValueError('低音与和弦的识别音域必须有效且互不重叠。')
    _scan_ranges = tuple(values)


def custom_aliases():
    return dict(_aliases)


def named_qualities():
    return dict(_named_qualities)


def active_quality_codes():
    return BUILTIN_CODES.union(_named_qualities.values(), _alias_codes, project_quality_codes())


def _update_alias_codes():
    _alias_codes.clear()
    for alias, code in _aliases.items():
        _alias_codes.add(restore_quality(custom_code(alias, QUALITY_RELATIONS[code])))
    discard_inactive_names(active_quality_codes())


def add_named_quality(name, degrees):
    from lingfeng.music.chord_aliases import builtin_quality, normalize
    name = normalize(name)
    degrees = tuple(degrees)
    key = custom_code(name, degrees)
    known = builtin_quality(name)
    if known is None:
        known = _named_qualities.get(name, _aliases.get(name))
    if known is not None:
        if QUALITY_RELATIONS[known] != degrees:
            raise ValueError('此和弦名称已用于不同的音级公式。')
        return known
    _named_qualities[name] = restore_quality(key)
    return key


def set_quality_aliases(quality, names):
    from lingfeng.music.chord_aliases import replace_aliases
    global _aliases
    _aliases = replace_aliases(_aliases, quality, names)
    _update_alias_codes()


def relative_major_enabled():
    return _relative_major


def set_relative_major(enabled):
    global _relative_major
    _relative_major = enabled is not False


def display_context(context):
    """Return the degree reference for creation views without changing the score."""
    from lingfeng.music.model import IONIAN_AUGMENTED, MODE_MAJOR_OFFSETS, VARIANT_BASE_MODES
    if not _relative_major or context.mode in ('Ionian', IONIAN_AUGMENTED):
        return context
    from dataclasses import replace
    mode = IONIAN_AUGMENTED if context.mode in VARIANT_BASE_MODES else 'Ionian'
    pc = (context.tonic-MODE_MAJOR_OFFSETS[context.mode]) % 12
    tonic = (context.tonic//12)*12 + pc
    if tonic < 21:tonic += 12
    if tonic > 108:tonic -= 12
    return replace(context, tonic=tonic, mode=mode)


def normalize_velocities(values):
    values = values if isinstance(values, dict) else {}
    result = {role: values[role] if type(values.get(role)) is int and 1 <= values[role] <= 127 else default
              for role, default in DEFAULT_VELOCITIES.items()}
    if 'instrument' not in values and result['melody'] != DEFAULT_VELOCITIES['melody']:
        # Preserve a customized shared melody value from older settings.
        result['instrument'] = result['melody']
    return result


def normalize_qualities(values, fallback=DEFAULT_QUICK_QUALITIES):
    from lingfeng.music.model import QUALITIES
    if not isinstance(values, (list, tuple)):
        values = fallback
    return list(dict.fromkeys(code for code in values if isinstance(code, str) and code in QUALITIES))


def load_preferences(values):
    global _velocities, _quick, _aliases
    values = values if isinstance(values, dict) else {}
    _velocities = normalize_velocities(values.get('default_velocities'))
    ranges = values.get('chord_scan_ranges')
    set_chord_scan_ranges(ranges if valid_scan_ranges(ranges) else DEFAULT_SCAN_RANGES)
    _aliases = {}
    _named_qualities.clear()
    definitions = values.get('named_chord_qualities', {})
    if isinstance(definitions, dict):
        for name, degrees in definitions.items():
            if isinstance(name,str) and isinstance(degrees,(list,tuple)):
                try:
                    add_named_quality(name, degrees)
                except ValueError:
                    continue
    raw = values.get('chord_quality_aliases')
    if isinstance(raw, dict):
        from lingfeng.music.chord_aliases import replace_aliases
        from lingfeng.music.quality_catalog import QUALITIES
        for alias, code in raw.items():
            if isinstance(alias, str) and isinstance(code, str):
                try:
                    if restore_quality(code) in QUALITIES:
                        _aliases.update(replace_aliases(_aliases, code, [alias]))
                except ValueError:
                    continue
    _update_alias_codes()
    set_relative_major(values.get('relative_major_display'))
    set_include_instrument_in_recognition(values.get('include_instrument_in_recognition'))
    set_degree_chord_sizes(values.get('degree_chord_sizes'))
    if isinstance(values.get('quick_chord_qualities'), list):
        _quick = normalize_qualities(values['quick_chord_qualities'])
    else:
        # Old preferences described ordering, never selection. Retain that order
        # among the original quick choices, then append any missing old choices.
        legacy = values.get('chord_order')
        legacy = legacy if isinstance(legacy, list) else []
        legacy = ['add2' if code == 'add9' else code for code in legacy if isinstance(code, str)]
        ordered = [code for code in legacy if code in DEFAULT_QUICK_QUALITIES]
        _quick = normalize_qualities(ordered + list(DEFAULT_QUICK_QUALITIES))


def set_preferences(values):
    values = values if isinstance(values, dict) else {}
    load_preferences({'include_instrument_in_recognition': _include_instrument,
                      'chord_quality_aliases': _aliases, 'chord_scan_ranges': _scan_ranges,
                      'named_chord_qualities': {name:QUALITY_RELATIONS[code] for name,code in _named_qualities.items()},
                      'degree_chord_sizes': _degree_chord_sizes, 'relative_major_display': _relative_major, **values})


def set_degree_chord_sizes(values):
    global _degree_chord_sizes
    values = values if isinstance(values, (list, tuple)) else ()
    _degree_chord_sizes = tuple(4 if i < len(values) and type(values[i]) is int and values[i] == 4 else 3
                                for i in range(7))


def degree_chord_sizes():
    return _degree_chord_sizes


def default_velocity(role):
    return _velocities.get('harmony' if role == 'chords' else role, DEFAULT_VELOCITIES['melody'])


def quick_qualities():
    return list(_quick)


def include_instrument_in_recognition():
    return _include_instrument


def set_include_instrument_in_recognition(enabled):
    global _include_instrument
    _include_instrument = enabled is True


def settings_dict(*, include_recognition=False):
    settings = {'default_velocities': dict(_velocities), 'quick_chord_qualities': list(_quick)}
    if _aliases or include_recognition:
        settings['chord_quality_aliases'] = custom_aliases()
    if _named_qualities or include_recognition:
        settings['named_chord_qualities'] = {name:list(QUALITY_RELATIONS[code]) for name,code in _named_qualities.items()}
    if include_recognition:
        settings['chord_scan_ranges'] = list(_scan_ranges)
        settings['relative_major_display'] = _relative_major
        settings['include_instrument_in_recognition'] = _include_instrument
    return settings
