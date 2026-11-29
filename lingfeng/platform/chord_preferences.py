"""Creation defaults, quick chord catalogue and chord-degree shortcuts.

These preferences belong to the user, not the project. Dialogs edit copies and
the main window applies them only after confirmation.
"""

from lingfeng.music.quality_catalog import YUE2_QUALITIES, yue2_lossless_quality


DEFAULT_VELOCITIES = {'melody': 92, 'instrument': 80, 'harmony': 72}
DEFAULT_QUICK_QUALITIES = YUE2_QUALITIES

_velocities = dict(DEFAULT_VELOCITIES)
_quick = list(DEFAULT_QUICK_QUALITIES)
_include_instrument = False
_degree_chord_sizes = (3,) * 7
_relative_major = True
_aliases = {}


def custom_aliases():
    return dict(_aliases)


def set_quality_aliases(quality, names):
    from lingfeng.music.chord_aliases import replace_aliases
    global _aliases
    _aliases = replace_aliases(_aliases, quality, names)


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
    _aliases = {}
    raw = values.get('chord_quality_aliases')
    if isinstance(raw, dict):
        from lingfeng.music.chord_aliases import replace_aliases
        from lingfeng.music.quality_catalog import QUALITIES
        for alias, code in raw.items():
            if isinstance(alias, str) and isinstance(code, str) and code in QUALITIES:
                try:
                    _aliases.update(replace_aliases(_aliases, code, [alias]))
                except ValueError:
                    continue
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
                      'chord_quality_aliases': _aliases,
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
    return [code for code in _quick if yue2_lossless_quality(code) is not None]


def include_instrument_in_recognition():
    return _include_instrument


def set_include_instrument_in_recognition(enabled):
    global _include_instrument
    _include_instrument = enabled is True


def settings_dict(*, include_recognition=False):
    settings = {'default_velocities': dict(_velocities), 'quick_chord_qualities': list(_quick)}
    if _aliases or include_recognition:
        settings['chord_quality_aliases'] = custom_aliases()
    if include_recognition:
        settings['relative_major_display'] = _relative_major
        settings['include_instrument_in_recognition'] = _include_instrument
    return settings
