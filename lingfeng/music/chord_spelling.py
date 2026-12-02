"""Context-aware chord spelling, separate from the configurable creation-grid spelling."""
from dataclasses import dataclass
from functools import lru_cache
from lingfeng.music.model import SPELLING_SCALES, MAJOR, SHARP, QUALITIES, spelling

LETTERS='CDEFGAB'
NATURALS=(0,2,4,5,7,9,11)
FLAT=('C','Db','D','Eb','E','F','Gb','G','Ab','A','Bb','B')
# Written degrees determine spelling independently of performed register.
from lingfeng.music.quality_catalog import QUALITY_DEGREES

def accidental(pc,natural):return (pc-natural+6)%12-6

@dataclass(frozen=True)
class Tone:
    letter:int
    alteration:int
    @property
    def name(self):return LETTERS[self.letter]+('#'*self.alteration if self.alteration>0 else 'b'*-self.alteration)
    def pitch_name(self,pitch):
        # B#3 and Cb4 keep their written octaves instead of borrowing C4/B3.
        return self.name+str((pitch-NATURALS[self.letter]-self.alteration)//12-1)

@lru_cache(maxsize=72)
def scale_tones(tonic,mode):
    """Choose the ordinary seven-letter signature without needless doubles."""
    return spell_scale(tonic%12,SPELLING_SCALES[mode])


@lru_cache(maxsize=84)
def spell_scale(tonic,intervals):
    options=[]
    for letter,natural in enumerate(NATURALS):
        if abs(accidental(tonic,natural))>1:continue
        tones=tuple(Tone((letter+i)%7,accidental((tonic+offset)%12,NATURALS[(letter+i)%7])) for i,offset in enumerate(intervals))
        cost=(sum(max(0,abs(t.alteration)-1) for t in tones),sum(abs(t.alteration) for t in tones),tones[0].name!=SHARP[tonic])
        options.append((cost,tones))
    return min(options,key=lambda entry:entry[0])[1]

def fallback(pc,flat=False):
    text=(FLAT if flat else SHARP)[pc%12]
    return Tone(LETTERS.index(text[0]),text.count('#')-text.count('b'))

def single_accidental_tone(tone):
    if abs(tone.alteration)<=1:return tone
    return fallback(NATURALS[tone.letter]+tone.alteration,tone.alteration<0)

def tone_with_accidental(pitch,alteration):
    """Return the letter that spells this pitch with the requested accidental."""
    if alteration not in (-1,0,1):return None
    natural=(pitch-alteration)%12
    if natural in NATURALS:
        return Tone(NATURALS.index(natural),alteration)
    return None

def tone_for(pitch,context,chord=None):
    pcs=tuple((context.tonic+offset)%12 for offset in SPELLING_SCALES[context.mode])
    tones=scale_tones(context.tonic%12,context.mode)
    symbol=chord.display_symbol if chord is not None else None
    label_pitch=symbol is not None and pitch%12 in (symbol.root%12,symbol.bass)
    written=tone_with_accidental(symbol.root,symbol.root_accidental) if symbol is not None else None
    if written is not None and pitch%12==symbol.root%12:return written
    if pitch%12 in pcs:
        tone=tones[pcs.index(pitch%12)]
        return single_accidental_tone(tone) if label_pitch else tone
    if symbol is not None:
        root=written or (tone_for(symbol.root,context) if symbol.root%12 in pcs else fallback(symbol.root,chord.flat))
        interval=(pitch-symbol.root)%12
        for offset,degree in zip(QUALITIES[symbol.quality],QUALITY_DEGREES[symbol.quality]):
            if offset%12==interval:
                letter=(root.letter+degree-1)%7
                tone=Tone(letter,accidental(pitch%12,NATURALS[letter]))
                return single_accidental_tone(tone) if label_pitch else tone
    return fallback(pitch,chord.flat if chord is not None else False)

def degree_for(pitch,context,chord=None):
    tone=tone_for(pitch,context,chord);tonic=scale_tones(context.tonic%12,context.mode)[0]
    degree=(tone.letter-tonic.letter)%7
    change=accidental((pitch-context.tonic)%12,MAJOR[degree])
    symbol=chord.display_symbol if chord is not None else None
    if symbol is not None and pitch%12 in (symbol.root%12,symbol.bass) and abs(change)>1:
        return spelling(pitch,context.tonic,change<0,context.mode)[:2]
    return degree+1,change

def degree_label(pitch,context,chord=None,unicode=True):
    degree,change=degree_for(pitch,context,chord)
    sharp,flat=('♯','♭') if unicode else ('#','b')
    return (sharp*change if change>0 else flat*-change)+str(degree)
