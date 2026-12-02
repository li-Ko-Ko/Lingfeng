"""One-bar GM drum arrangements and traditional two-bar clave rhythms.

Each row is a GM key and a sequence of pulses. Within a pulse, X is an
accent, x a normal stroke, g a ghost note, and . a rest. Triplet rows have
three subdivisions per pulse. Rows repeat or truncate at the local barline.
"""
from lingfeng.music.model import DrumHit, PPQ


STYLES = {
    'acoustic_ballad': ('原声情歌', (
        (35,'X... .... x... ....'), (37,'.... x... .... x...'),
        (70,'x... ..g. x... ...g'))),
    'soul_ballad': ('灵魂情歌', (
        (36,'X..g .... ..x. ...g'), (38,'.... x... .... X...'),
        (44,'..g. x... ..g. x...'), (54,'x... .... .... ..g.'))),
    'triplet_ballad': ('三连音情歌', (
        (35,'X.. ... x.. ..g'), (37,'... x.. ... X..'),
        (51,'Xgg xgg Xgg xgg'))),
    'arena_rock': ('体育场摇滚', (
        (36,'X... .... X.x. ....'), (38,'.... X... .... X...'),
        (39,'.... x... .... X...'), (49,'X... .... .... ....'),
        (51,'x... x... x... x.x.'))),
    'garage_rock': ('车库摇滚', (
        (35,'X.x. .... X..x ....'), (40,'.... X... .... X.g.'),
        (46,'X.g. x.x. X.x. x.x.'))),
    'uk_two_step': ('车库两步舞', (
        (36,'X..... ....x. ...x.. ......'), (39,'...... X..... ...... X.....'),
        (42,'x...x. ...x.. x...x. ....xg'), (37,'....g. ...... ...... ..g...'))),
    'trance_drive': ('Trance 四踩', (
        (36,'X... X... X... X...'), (39,'.... X... .... X...'),
        (42,'xggg xggg xggg xgxx'), (46,'..X. ..X. ..X. ..X.'))),
    'merengue': ('梅伦格刮奏', (
        (73,'X.xx x.xx X.xx x.xx'), (74,'..x. .... ..x. ....'),
        (64,'x... ..x. x... ...x'), (37,'...g X... ...g X...'))),
    'salsa_bell': ('萨尔萨牛铃', (
        (56,'X.x. x... X.x. ..x.'), (63,'.... ..gx .... ..xg'),
        (64,'...x .... ..x. ....'), (70,'x.x. x.x. x.x. x.x.'))),
    'afrobeat_pocket': ('Afrobeat 切分', (
        (36,'X... .x.. ...x ..x.'), (38,'..g. ...x .g.. X...'),
        (42,'xgx. .gxg x.xg .gx.'), (44,'.... x... .... x...'))),
    'amapiano': ('Amapiano 低鼓', (
        (36,'X... .... x... ....'), (41,'...x ..g. .... .X.x'),
        (69,'Xgxg xgxg xgxg xgxg'), (63,'..x. .... ...g ....'))),
    'bell_dialogue': ('西非钟鼓应答', (
        (56,'X.x ..x .x. x.x'), (64,'..g x.. ... ..x'),
        (66,'... ..x X.. ...'), (69,'xgx xgx xgx xgx'))),
    'pop_ballad': ('抒情流行', (
        (36,'X... .... x... ..g.'), (37,'.... x... .... x...'),
        (42,'x... .... x... ....'), (54,'..g. ..g. ..g. ..g.'))),
    'punk_drive': ('朋克快拍', (
        (36,'X.x. .... X.x. ..x.'), (38,'.... X... .... X...'),
        (46,'X.x. x.x. x.x. x.x.'), (49,'X... .... .... ....'))),
    'funk_sixteenths': ('放克十六分', (
        (36,'X..x .... ..X. ...x'), (38,'...g X..g .g.. X...'),
        (42,'Xgxg x.xg Xgxg xgx.'), (46,'.... .... .... ...x'))),
    'disco': ('迪斯科反拍', (
        (36,'X... x... X... x...'), (39,'.... X... .... X...'),
        (42,'x... x... x... x...'), (46,'..X. ..X. ..X. ..X.'),
        (54,'...g .g.. ...g .g..'))),
    'house': ('浩室律动', (
        (36,'X... X... X... X...'), (39,'.... X... .... X...'),
        (46,'..x. ..x. ..x. ..x.'), (63,'...g .... .x.. ...x'))),
    'dance_pop': ('舞曲 Dance', (
        (36,'X... x... X... x...'), (38,'.... X... .... X...'),
        (39,'.... x... .... x...'), (42,'X.x. x.x. X.x. x..g'),
        (54,'..x. .... ..x. ....'))),
    'techno': ('底特律 Techno', (
        (36,'X... X... X... X...'), (39,'.... x... .... X...'),
        (46,'..x. ..x. ..x. ..x.'), (47,'.g.. ...x .g.. ..x.'))),
    'electro': ('电子放克', (
        (36,'X..x ..x. X... .x..'), (40,'.... X... .... X...'),
        (42,'X.xg x.x. X..g xgx.'), (56,'..x. ...g .x.. ....'))),
    'drum_and_bass': ('鼓打贝斯', (
        (36,'X... .... ..X. ....'), (38,'...g X... .g.. X..g'),
        (42,'X.x. x.xg X.x. x.x.'), (51,'..x. .... .... ...g'))),
    'boom_bap': ('嘻哈 Boom Bap', (
        (36,'X..g .... .xX. ....'), (38,'.... X... ...g X...'),
        (42,'x.x. x..g x.x. x..g'))),
    'trap_hats': ('Trap 碎踩镲', (
        (36,'X....... ......x. ........ ..x....x'),
        (39,'........ ........ X....... ........'),
        (42,'X...x... X...x.x. X...x... x.x.xggx'))),
    'jazz_swing': ('爵士叮叮镲', (
        (36,'g.. ... g.. ...'), (44,'... X.. ... X..'),
        (51,'X.. x.g X.. x.g'), (38,'... ..g ... .g.'))),
    'slow_blues': ('慢蓝调三连音', (
        (36,'X.. ... X.g ...'), (38,'... X.. ... X..'),
        (51,'Xgx xgx Xgx xgx'), (45,'... ... ... ..x'))),
    'bossa': ('波萨诺瓦', (
        (36,'X..x .... x..x ....'), (37,'x... ..x. .... x...'),
        (69,'X.x. x.x. X.x. x.x.'), (44,'.... x... .... x...'))),
    'samba': ('桑巴打击乐', (
        (35,'g... X... g... X...'), (64,'..x. ...g ..X. ....'),
        (67,'X..x .... .x.. ..x.'), (69,'Xgxg xgxg Xgxg xgxg'))),
    'reggae_one_drop': ('雷鬼 One Drop', (
        (36,'.... .... X... ....'), (37,'.... .... X... ....'),
        (42,'..X. ..X. ..X. ..X.'), (70,'g... ..g. g... ..g.'))),
    'dembow': ('雷鬼顿 Dembow', (
        (36,'X... .... X... ....'), (40,'...X ..x. ...X ..x.'),
        (42,'X.x. g.x. X.x. g.x.'))),
}

_VELOCITY = {'X':104, 'x':82, 'g':49}

# GM interpretations of the thirteen teaching grooves at
# https://supersimpledrum.com/drum-beats . Each space separates one pulse.
_EIGHTH_HATS = (42, 'xx xx xx xx')
_BACKBEAT = (38, '. X . X')
_ROCK_KICK = (36, 'X . X .')
_FOUR_KICK = (36, 'X X X X')
_SHUFFLE_HATS = (42, 'x.x x.x x.x x.x')
LESSON_BEATS = {
    'ssd_money_beat': ('Money Beat', (_EIGHTH_HATS, _BACKBEAT, _ROCK_KICK)),
    'ssd_half_time_groove': ('Half-time Groove', (_EIGHTH_HATS, (36, 'X . . .'), (38, '. . X .'))),
    'ssd_four_on_the_floor': ('Four on the Floor', (_EIGHTH_HATS, (44, '. x . x'), _BACKBEAT, _FOUR_KICK)),
    'ssd_disco_beat': ('Disco Beat', ((46, '.x .x .x .x'), _BACKBEAT, _FOUR_KICK)),
    'ssd_motown_beat': ('Motown Beat', ((42, 'x.x. x.xx x.x. x...'), (46, '.... .... .... ..x.'),
                                      (38, 'X X X X'), (36, 'X. .. .x ..'))),
    'ssd_train_beat': ('Train Beat', ((38, '.g Xg .g Xg'), _ROCK_KICK)),
    'ssd_one_drop': ('One Drop', (_EIGHTH_HATS, (36, '. . X .'), (38, '. . X .'))),
    'ssd_shuffle': ('Shuffle', (_SHUFFLE_HATS, _BACKBEAT, _ROCK_KICK)),
    'ssd_swing_ride_pattern': ('Swing Ride Pattern', ((51, 'X.. x.x X.. x.x'), (44, '. X . X'))),
    'ssd_skank_beat': ('Skank Beat', ((46, 'xx xx xx xx'), (38, '.X .X .X .X'), _FOUR_KICK)),
    'ssd_gallop': ('Gallop', ((46, 'x x x x'), _BACKBEAT, (36, 'X.xx X.xx X.xx X.xx'))),
    'ssd_half_time_shuffle': ('Half-time Shuffle', (_SHUFFLE_HATS, (36, 'X.. ..x ... ...'),
                                                    (38, '.g. .g. Xg. .g.'))),
    'ssd_blast_beat': ('Blast Beat', ((46, 'xx xx xx xx'), (36, 'xx xx xx xx'),
                                     (38, '.X.x .X.x .X.x .X.x'))),
}
GROUPS = {'Super Simple Drum': tuple(LESSON_BEATS)}
STYLES.update(LESSON_BEATS)

# Traditional five-stroke timelines. Each index denotes an eighth note in
# the indicated half of a two-measure cycle. Rumba delays the last stroke
# of the three side by an eighth. The audible track is GM 75 (Claves).
CLAVES = {
    'son_clave_32': ('颂乐响棒 Son Clave 3–2', ((0,3,6), (2,4))),
    'son_clave_23': ('颂乐响棒 Son Clave 2–3', ((2,4), (0,3,6))),
    'rumba_clave_32': ('伦巴响棒 Rumba Clave 3–2', ((0,3,7), (2,4))),
    'rumba_clave_23': ('伦巴响棒 Rumba Clave 2–3', ((2,4), (0,3,7))),
}
CLAVE_METERS = {(4,4), (2,2)}
TWO_BAR_PATTERNS = frozenset(CLAVES) | {'ssd_disco_beat', 'ssd_half_time_shuffle'}


def clave_hits(key):
    return [DrumHit((8*bar+eighth)*PPQ//2,75,96 if i==0 else 86)
            for bar,side in enumerate(CLAVES[key][1]) for i,eighth in enumerate(side)]


def legacy_style_hits(key, numerator, denominator):
    unit = PPQ * 4 // denominator
    compound = denominator in (8,16) and numerator >= 6 and numerator % 3 == 0
    pulses = numerator // 3 if compound else numerator
    pulse_ticks = unit * 3 if compound else unit
    result = []
    for pitch, row in STYLES[key][1]:
        cells = row.split()
        for pulse in range(pulses):
            cell = cells[pulse % len(cells)]
            # Keep a half-time backbeat in a two-pulse (e.g. 6/8) bar.
            if pulses < 3 and pulse == pulses-1:
                if key=='trap_hats' and pitch==39 or key=='reggae_one_drop' and pitch in (36,37):
                    cell=cells[2]
            for step, stroke in enumerate(cell):
                if stroke == '.':continue
                # On a compound pulse, place the offbeat on the third written
                # eighth. Sixteenth pickups remain between adjacent eighths.
                if compound and len(cell)==4:
                    offset = (0,2,4,5)[step] * pulse_ticks // 6
                else:
                    offset = step * pulse_ticks // len(cell)
                tick = pulse*pulse_ticks+offset
                duration = min(PPQ//8, pulse_ticks//len(cell), numerator*unit-tick)
                result.append(DrumHit(tick,pitch,_VELOCITY[stroke],duration))
    return sorted(result,key=lambda h:(h.start,h.pitch))


# Reference pages describe the groove or the instrumental roles. Except for
# the named teaching exercises and traditional claves, these are Lingfeng GM
# arrangements. The subdivisions, fills and velocities are authored here.
_NI = ('Native Instruments', 'https://www.native-instruments.com/blogs/blog/drum-patterns')
_LUM = 'https://lumbeat.com/drum-machine/patterns/'
_PLASTIC = 'https://plastic.audio/drum-patterns/'
SOURCES = {key: ('Super Simple Drum', 'https://supersimpledrum.com/drum-beats/'+key[4:].replace('_','-'))
           for key in LESSON_BEATS}
for keys, source in (
    ('rock half_time arena_rock garage_rock acoustic_ballad pop_ballad', ('Lumbeat', _LUM+'rock-pop/')),
    ('jazz_swing funk_sixteenths boom_bap house trap_hats drum_and_bass', _NI),
    ('soul_ballad', ('Lumbeat', _LUM+'funk-soul/')),
    ('four_floor disco dance_pop', ('Plastic', _PLASTIC+'disco/')),
    ('punk_drive', ('Plastic', _PLASTIC+'punk/')),
    ('slow_blues shuffle triplet_ballad bell_dialogue', ('Plastic', _PLASTIC+'six-eight/')),
    ('uk_two_step', ('Plastic', _PLASTIC+'uk-garage/')),
    ('electro', ('Lumbeat', _LUM+'electro-miami-bass/')),
    ('techno', ('Lumbeat', _LUM+'techno/')),
    ('trance_drive', ('Native Instruments','https://www.native-instruments.com/blogs/blog/electronic-music')),
    ('bossa samba son_clave_32 son_clave_23 rumba_clave_32 rumba_clave_23', ('Lumbeat', _LUM+'latin/')),
    ('salsa_bell merengue', ('Plastic', _PLASTIC+'latin/')),
    ('reggae_one_drop', ('Super Simple Drum','https://supersimpledrum.com/drum-beats/one-drop')),
    ('dembow', ('Plastic', _PLASTIC+'reggaeton/')),
    ('afrobeat_pocket', ('Joe the Drummer','https://joethedrummer.com/how-to-play-afrobeat-on-drums-youtube-video/')),
    ('amapiano', ('Native Instruments','https://www.native-instruments.com/blogs/blog/amapiano-music')),
):
    SOURCES.update(dict.fromkeys(keys.split(),source))

ALL_METERS = frozenset((n,d) for n in range(1,17) for d in (2,4,8,16))
DRUM_METERS = dict.fromkeys(SOURCES, frozenset({(4,4)}))
for key in ('rock','shuffle','half_time'):
    DRUM_METERS[key] = ALL_METERS  # Locally arranged using the project's beat groups.
for key in ('acoustic_ballad','pop_ballad','triplet_ballad','slow_blues','jazz_swing','bell_dialogue'):
    DRUM_METERS[key] = frozenset({(3,4),(4,4),(6,8),(9,8),(12,8)})
for key in ('bossa','samba','merengue','salsa_bell'):
    DRUM_METERS[key] = frozenset({(2,4),(2,2),(4,4)})
for key in CLAVES:
    DRUM_METERS[key] = frozenset(CLAVE_METERS)

# The other offered meters are Lingfeng arrangements of the reference feel.
REFERENCE_METERS = dict.fromkeys(SOURCES, (4,4))
REFERENCE_METERS.update(merengue=(2,4), bell_dialogue=(12,8), slow_blues=(12,8),
                        triplet_ballad=(6,8))

# Per-voice replacements for the independent style arrangements. Kept apart
# from the legacy rows so that opening an older project can recover its MIDI.
_REVOICED = {
    'acoustic_ballad': (70, 'x... ..g. x.g. ..g.'), 'pop_ballad': (54, '.... ..x. .... ..g.'),
    'soul_ballad': (36, 'X... ..g. x..x ....'), 'triplet_ballad': (51, 'Xgx xgx Xgg xgx'),
    'arena_rock': (36, 'X... ..g. X.x. ...x'), 'garage_rock': (35, 'X.x. .... X... ..x.'),
    'punk_drive': (36, 'X.x. ..x. X.x. ....'), 'funk_sixteenths': (36, 'X.x. .... .x.. ...x'),
    'disco': (54, '.... ..g. .... ..x.'), 'house': (63, '.... ...g ..x. ....'),
    'dance_pop': (42, 'X.x. x.x. X.x. x.xx'), 'techno': (47, '...g ..x. .... ..x.'),
    'electro': (56, '..x. .... .x.. ...g'), 'drum_and_bass': (36, 'X... .... ..X. ...g'),
    'uk_two_step': (36, 'X..... ....x. ...... ..x...'), 'trance_drive': (42, 'x.g. xgxg x.g. xgxx'),
    'boom_bap': (36, 'X... ...g .xX. ....'), 'trap_hats': (42, 'X...x... x...x.x. X...x... x...xggx'),
    'jazz_swing': (38, '... ..g .g. ...'), 'slow_blues': (45, '... ..g ... ..x'),
    'bossa': (36, 'X..g .... x..g ..x.'), 'samba': (35, 'x..g X... x..g X...'),
    'merengue': (73, 'X.xx x.x. X.xx x.x.'), 'salsa_bell': (56, 'X.x. x... X.x. x.x.'),
    'reggae_one_drop': (70, 'g... .... g... ..g.'), 'dembow': (40, '...X ..x. .... ..X.'),
    'afrobeat_pocket': (36, 'X... ..x. ...g ..x.'), 'amapiano': (41, '.... ..x. ...g .X.x'),
    'bell_dialogue': (56, 'X.x .x. x.x .xx'),
}


def style_hits(key, groups, denominator):
    unit = PPQ*4//denominator
    if key in LESSON_BEATS:
        # The source counts four quarter-note beats even if a conductor marks two.
        return legacy_style_hits(key,4,4)
    rows = dict(STYLES[key][1])
    pitch, accents = _REVOICED[key]
    rows[pitch] = accents
    result = []
    for pitch, row in rows.items():
        cells = row.split()
        tick = 0
        for index, size in enumerate(groups):
            span = size*unit
            cell = cells[index % len(cells)]
            for step, stroke in enumerate(cell):
                if stroke == '.':continue
                offset = (0,2,4,5)[step]*span//6 if size==3 and len(cell)==4 else step*span//len(cell)
                result.append(DrumHit(tick+offset,pitch,_VELOCITY[stroke],min(PPQ//8,span//len(cell),span-offset)))
            tick += span
    return sorted(result,key=lambda h:(h.start,h.pitch))
