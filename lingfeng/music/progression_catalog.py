"""Harmonic recipes from Hooktheory and the Super Simple Chords Playground.

Only short identifying titles and harmonic facts are included. No player code,
song transcriptions, MIDI examples or graphics are distributed. See
docs/PROGRESSIONS.md for the source, date and figured-bass conversions.
"""
CATALOG_VERSION=2
SOURCE_URL='https://www.hooktheory.com/theorytab/popular-chord-progressions'
SOURCE_DATE='2026-10-28'
# title, Lingfeng Roman recipe, original public Trends path
HOOKTHEORY_RECIPES=(
    ('The most popular progression','I V vi IV','1.5.6.4'),
    ("Pachelbel's progression",'I V vi iii IV','1.5.6.3'),
    ('Effective in all genres','vi V IV V','6.5.4.5'),
    ('Those magic changes','I vi IV V','1.6.4.5'),
    ('Gaining popularity','I IV vi V','1.4.6.5'),
    ('Timeless','I V IV V','1.5.4.5'),
    ('The cadential 6/4','IV ii I/5 V I','164.5'),
    ('Stepwise bass down','I V/7 vi V','1.56.6'),
    ('Stepwise bass up','I ii7 I/3 IV','1.27.16'),
    ('The newcomer','I iii/7 vi IV','1.364.6'),
    ('I6 as a precadence','IV I/3 V','4.16.5'),
    ('Simple yet powerful','IV I/3 ii','4.16.2'),
    ('The chord that pleased the Lord','IV V V/vi/#5 vi','5.56/6.6'),
    ('Expanding with V/vi','I V/vi vi','1.5/6'),
    ('vi 4/2 as a passing chord','vi vi7/5 IV','6.642.4'),
    ('Secondary dominant','I V7/IV IV','57/4.4'),
    ('Applied vii°','V viidim/vi vi','7/6.6'),
    ('Cadencing in style','IV iv I','4.b4.1'),
    ('A mixolydian cadence','I bVII IV I','b7.4.1'),
    ('Using the bVI to set up a V','I bVI V','b6.5'),
    ('Cadencing via bVII','I V IV bVII I','b7.1'),
)

# Complete list in the Super Simple Chords Playground's mood selector.
# The shared harmonic recipes are independent of the chosen piano style/meter.
MOOD_RECIPES = (
    ('Happy', 'I V vi IV'),
    ('Dreamy', 'vi IV I V'),
    ('Sweet', 'I vi IV V'),
    ('Hopeful', 'IV V iii vi'),
    ('Brave', 'I bVII IV I'),
    ('Gentle', 'I IV I V'),
    ('Wistful', 'i bVI bIII bVII'),
    ('Mysterious', 'i bVII bVI V7'),
    ('Bluesy', 'I7 IV7 I7 I7 IV7 IV7 I7 I7 V7 IV7 I7 V7'),
)
