import unittest

from lingfeng.music.drum_styles import LESSON_BEATS
from lingfeng.music.drums import builtin_pattern, recognize_pattern
from lingfeng.music.model import PPQ, Project


class DrumLessonTests(unittest.TestCase):
    def test_source_meter_attacks_and_cycle_lengths(self):
        # Indices count from zero. The Motown pickup and foot pedal come from
        # the lesson players; the text description omits these articulations.
        cases = {
            'money_beat': (8, 1, {42: range(8), 38: (2, 6), 36: (0, 4)}),
            'half_time_groove': (8, 1, {42: range(8), 38: (4,), 36: (0,)}),
            'four_on_the_floor': (8, 1, {42: range(8), 44: (2, 6), 38: (2, 6), 36: (0, 2, 4, 6)}),
            'disco_beat': (8, 2, {46: (1, 3, 5, 7), 38: (2, 6), 36: (0, 2, 4, 6)}),
            'motown_beat': (16, 1, {42: (0, 2, 4, 6, 7, 8, 10, 12), 46: (14,),
                                    38: (0, 4, 8, 12), 36: (0, 10)}),
            'train_beat': (8, 1, {38: (1, 2, 3, 5, 6, 7), 36: (0, 4)}),
            'one_drop': (8, 1, {42: range(8), 38: (4,), 36: (4,)}),
            'shuffle': (12, 1, {42: (0, 2, 3, 5, 6, 8, 9, 11), 38: (3, 9), 36: (0, 6)}),
            'swing_ride_pattern': (12, 1, {51: (0, 3, 5, 6, 9, 11), 44: (3, 9)}),
            'skank_beat': (8, 1, {46: range(8), 38: (1, 3, 5, 7), 36: (0, 2, 4, 6)}),
            'gallop': (16, 1, {46: (0, 4, 8, 12), 38: (4, 12),
                               36: (0, 2, 3, 4, 6, 7, 8, 10, 11, 12, 14, 15)}),
            'half_time_shuffle': (12, 2, {42: (0, 2, 3, 5, 6, 8, 9, 11),
                                          38: (1, 4, 6, 7, 10), 36: (0, 5)}),
            'blast_beat': (16, 1, {46: range(0, 16, 2), 36: range(0, 16, 2), 38: range(1, 16, 2)}),
        }
        self.assertEqual({'ssd_'+name for name in cases}, set(LESSON_BEATS))
        project = Project()
        for name, (steps, bars, lanes) in cases.items():
            with self.subTest(lesson=name):
                key = 'ssd_'+name
                pattern = builtin_pattern(key, 4, 4)
                expected = sorted(((bar * steps + step) * 4 * PPQ // steps, pitch)
                                  for bar in range(bars) for pitch, times in lanes.items() for step in times)
                self.assertEqual(pattern.bars, bars)
                self.assertEqual([(h.start, h.pitch) for h in pattern.hits], expected)
                self.assertEqual(recognize_pattern(project, 0, pattern.hits), key)
