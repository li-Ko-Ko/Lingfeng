import unittest
from unittest.mock import patch

from lingfeng.music import recognition
from lingfeng.music.chord_operations import contextual_chord_name, roman_label
from lingfeng.music.meter import rescan_chord
from lingfeng.music.model import Chord, Note, Project
from lingfeng.platform import chord_preferences as preferences


class BlockRecognitionTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(preferences.set_chord_scan_ranges, preferences.chord_scan_ranges())
        preferences.set_chord_scan_ranges(preferences.DEFAULT_SCAN_RANGES)

    def test_bass_and_alternating_fifths(self):
        for bass, label in [([38], 'Dm'), ([38, 45], 'Dm'), ([33, 38], 'Dm'),
                            ([41], 'Dm/F'), ([36], 'Dm/C'), ([36, 38], 'Dm/?'),
                            ([38, 41, 45], 'Dm/?'), ([], 'Dm/?')]:
            with self.subTest(bass=bass):
                candidate = recognition.recognize_block([62, 65, 69, *bass])[0]
                self.assertEqual(candidate.name, label)

    def test_only_additional_bass_classes_trigger_second_lookup(self):
        for bass, calls in [(38, 1), (36, 2)]:
            with patch.object(recognition, 'recognize', wraps=recognition.recognize) as lookup:
                result = recognition.recognize_block([bass, 62, 65, 69])
                self.assertEqual(lookup.call_count, calls)
                self.assertEqual((result[0].root, result[0].quality), (2, 'm'))
                if calls == 2:
                    self.assertIn('Dm7/C', [candidate.name for candidate in result])

    def test_custom_ranges_endpoints_and_ignored_notes(self):
        preferences.set_chord_scan_ranges((60, 71, 36, 47))
        candidate = recognition.recognize_block([35, 38, 41, 45, 48, 60, 72])[0]
        self.assertEqual(candidate.name, 'Dm/C')
        self.assertEqual(recognition.recognize_block([60, 67]), [])
        for ranges in [(36, 48, 48, 60), (49, 48, 60, 80)]:
            with self.assertRaises(ValueError):
                preferences.set_chord_scan_ranges(ranges)

    def test_unknown_bass_survives_save_and_rescan_with_same_chord_classes(self):
        chord = Chord(0, 960, 50, 'm', notes=[Note(0, 960, p) for p in (38, 41, 62, 65, 69)])
        project = Project(chords=[chord])
        rescan_chord(project, chord)
        self.assertEqual(chord.name, 'Dm/?')
        restored = Project.from_dict(project.to_dict())
        self.assertEqual(contextual_chord_name(restored, restored.chords[0]), 'Dm/?')
        self.assertEqual(roman_label(restored, restored.chords[0]), 'ii/?')
        chord.notes.pop(1)
        rescan_chord(project, chord)
        self.assertEqual(chord.name, 'Dm')
