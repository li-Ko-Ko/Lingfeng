import unittest
from unittest.mock import patch

from lingfeng.music import quality_catalog as catalog
from lingfeng.music.chord_aliases import parse_symbol, primary
from lingfeng.music.model import Chord, Project
from lingfeng.music.progressions import resolve
from lingfeng.music.recognition import recognize
from lingfeng.platform import chord_preferences as preferences


class ChordCoordinateTests(unittest.TestCase):
    def setUp(self):
        saved = preferences.settings_dict(include_recognition=True)
        self.addCleanup(preferences.load_preferences, saved)
        self.projects = patch.object(catalog, '_project_codes', set())
        self.projects.start()
        self.addCleanup(self.projects.stop)
        preferences.load_preferences({})

    def test_root_rotations_share_a_formula_and_preserve_every_source_name(self):
        self.assertEqual(catalog.chord_coordinate([60,64,67]), (1,0,0,0,1,0,0,1,0,0,0,0))
        self.assertEqual(primary('M7'), primary('maj7'))
        self.assertNotEqual(primary('add2'), primary('add9'))
        self.assertEqual(len(catalog.FORMULA_NAMES), 87)
        for root in range(12):
            def matches(offsets):
                pitches = [60 + root + offset for offset in offsets]
                return {c.quality for c in recognize(pitches) if c.root == root}
            self.assertTrue({'add2','add9','Madd9','majadd9'} <= matches([7,14,0,4,12]))
            self.assertTrue({'7(9)','9'} <= matches([0,4,7,10,14]))
            self.assertTrue({'maj7','M7'} <= matches([0,4,11]))
            self.assertNotIn('dim', matches([0,3]))
        for name in (name for name in catalog.TSUMUGI_ALIASES if not name.startswith(':')):
            self.assertIn(name, {c.quality for c in recognize(catalog.QUALITIES[name]) if c.root == 0})

    def test_same_coordinate_different_degree_and_accidental(self):
        augmented = preferences.add_named_quality('glow', ['1','3','#4'])
        flat_fifth = preferences.add_named_quality('hollow', ['1','3','b5'])
        other = preferences.add_named_quality('raised', ['1','3','#4'])
        self.assertEqual(primary(augmented), primary(other))
        self.assertNotEqual(primary(augmented), primary(flat_fifth))
        self.assertIs(catalog.QUALITIES[augmented], catalog.QUALITIES[other])
        self.assertEqual(preferences.add_named_quality('glow', ['1','3','#4']), augmented)
        with self.assertRaises(ValueError):
            preferences.add_named_quality('glow', ['1','3','b5'])
        self.assertTrue({'Eglow','Ehollow','Eraised'} <= {c.name for c in recognize([64,68,70])})
        self.assertEqual(resolve('IVglow',0).quality, augmented)
        self.assertEqual(parse_symbol('Dbglow')[1], augmented)

    def test_file_retains_original_formula_when_another_machine_uses_the_same_suffix(self):
        first = preferences.add_named_quality('cloud', ['1','3','#4'])
        preferences.set_quality_aliases(first,['daylight'])
        score = Project(chords=[Chord(0,960,48,first)])
        payload = score.to_dict()
        settings = preferences.settings_dict(include_recognition=True)
        preferences.load_preferences({})
        self.assertNotIn('Cdaylight', {c.name for c in recognize([60,64,66])})
        second = preferences.add_named_quality('cloud', ['1','b3','b6'])
        restored = Project.from_dict(payload)
        self.assertEqual(restored.chords[0].pitches, score.chords[0].pitches)
        self.assertEqual(restored.chords[0].name,'Ccloud')
        self.assertEqual(parse_symbol('Ccloud')[1], second)
        self.assertEqual({c.quality for c in recognize([60,64,66]) if c.name=='Ccloud'}, {first})
        preferences.load_preferences(settings)
        self.assertEqual(parse_symbol('Ccloud')[1], first)
        self.assertIn('Cdaylight', {c.name for c in recognize([60,64,66])})

    def test_musicxml_displays_the_name_and_recovers_its_degrees(self):
        from xml.etree import ElementTree as ET
        from lingfeng.music.musicxml_export import _harmony
        from lingfeng.music.musicxml_import import _harmony_symbol
        code = preferences.add_named_quality('prism', ['1','3','#4','b7'])
        score = Project(chords=[Chord(0,960,48,code)])
        bar = ET.Element('measure')
        _harmony(bar, score, score.chords[0], 0, 0)
        preferences.load_preferences({})
        symbol = bar.find('harmony')
        self.assertEqual(symbol.find('kind').get('text'), 'prism')
        self.assertEqual(_harmony_symbol(symbol).quality, code)
