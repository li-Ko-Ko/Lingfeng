import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication

from lingfeng.music.chord_library import apply_preset, built_in_rhythms
from lingfeng.music.model import Chord, Context, Measure, Project
from lingfeng.music.rhythm import analyze, supported_patterns
from lingfeng.music.texture_catalog import ALL_METERS, TEXTURES
from lingfeng.ui.chord_library import ChordLibraryDialog
from lingfeng.ui.main_window import MainWindow

APP = QApplication.instance() or QApplication([])


def project_for(n, d, groups=()):
    bar = Measure(n, d, beat_groups=groups)
    return Project(measures=[bar], contexts=[Context(0, bar.ticks)], chords=[Chord(0, bar.ticks)])


class TextureCatalogTests(unittest.TestCase):
    def test_every_meter_maps_in_both_directions_and_every_source_opens_a_reference(self):
        presets = {p.pattern: p for p in built_in_rhythms()}
        for key, texture in TEXTURES.items():
            self.assertIn(texture.source.publisher, presets[key].tags)
            self.assertTrue(presets[key].source_url.startswith('https://'))
        for n, d in ALL_METERS:
            project = project_for(n, d)
            allowed = set(supported_patterns(project, 0))
            for key, preset in presets.items():
                self.assertEqual(key in allowed, (n, d) in TEXTURES[key].meters)
                project.chords = [Chord(0, project.end)]
                chord = project.chords[0]
                if key in allowed:
                    apply_preset(project, chord.id, preset)
                    from lingfeng.music.rhythm import Rhythm, clipped_bar_events, bar_grid
                    generator=Rhythm(key,tuple(chord.pitches),chord.gate)
                    expected=clipped_bar_events(generator,chord.duration,bar_grid(0,chord.end,project))
                    self.assertEqual(sorted((e.start,e.duration,e.pitch) for e in chord.notes),sorted(expected))
                    self.assertEqual(chord.pattern,'block')
                else:
                    with self.assertRaises(ValueError):apply_preset(project, chord.id, preset)
                    self.assertIsNone(chord.notes)

    def test_played_onsets_follow_groups_and_pop_syncopations(self):
        presets = {p.pattern: p for p in built_in_rhythms()}
        for n, d, groups, key, onsets in [
            (5, 8, (2, 3), 'group_chords', [0, 960]),
            (5, 8, (3, 2), 'group_chords', [0, 1440]),
            (6, 8, (), 'group_chords', [0, 1440]),
            (4, 4, (), 'pop_stabs', [0, 1440, 2880]),
            (4, 4, (), 'late_entry', [960, 1920, 2880]),
        ]:
            project = project_for(n, d, groups)
            chord = project.chords[0]
            apply_preset(project, chord.id, presets[key])
            self.assertEqual(sorted({note.start for note in chord.notes}), onsets)
            chord.pattern = 'block'
            self.assertEqual(analyze(chord, project).pattern, key)

    def test_meter_change_at_end_is_excluded_and_inside_target_disables_the_pattern(self):
        from lingfeng.music.chord_operations import can_apply_pattern
        from lingfeng.music.progressions import common_patterns
        project = project_for(4, 4)
        chord = project.chords[0]
        project.measures.append(Measure(5, 8))
        preset = next(p for p in built_in_rhythms() if p.pattern == 'pop_stabs')
        self.assertTrue(can_apply_pattern(project, [chord], preset.pattern))
        self.assertIn(preset.pattern, common_patterns(project, [chord]))
        chord.duration += 1
        self.assertFalse(can_apply_pattern(project, [chord], preset.pattern))
        self.assertNotIn(preset.pattern, common_patterns(project, [chord]))
        with self.assertRaises(ValueError):
            apply_preset(project, chord.id, preset)
        self.assertIsNone(chord.notes)

    def test_old_alberti_generated_performance_survives_reload(self):
        data = project_for(4, 4).to_dict()
        data.pop('chord_texture_version')
        data['chords'][0]['pattern'] = 'alberti'
        restored = Project.from_dict(data)
        self.assertEqual([n.pitch for n in restored.chords[0].notes][:4], [36, 55, 48, 55])
        self.assertEqual(Project.from_dict(restored.to_dict()).to_dict(), restored.to_dict())
        fresh = project_for(4, 4)
        apply_preset(fresh, fresh.chords[0].id, next(p for p in built_in_rhythms() if p.pattern=='alberti'))
        self.assertEqual([n.pitch for n in fresh.chords[0].notes][:4], [36, 55, 52, 55])

    def test_foreign_meter_preview_and_target_filter_agree_with_application(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, LINGFENG_USER_DATA=folder):
            window = MainWindow(project_for(5, 8, (3, 2)))
            dialog = ChordLibraryDialog(window, 'rhythms')
            try:
                dialog.refresh(selected_id='native:waltz_bass')
                self.assertFalse(dialog.apply_button.isEnabled())
                self.assertIn('3/4', dialog.preview_caption.text())
                dialog.meter_filter.setCurrentIndex(dialog.meter_filter.findData('target'))
                ids = {row[0] for row in dialog.index.rows}
                self.assertIn('native:group_chords', ids)
                self.assertNotIn('native:waltz_bass', ids)
                dialog.refresh(selected_id='native:group_chords')
                self.assertTrue(dialog.apply_button.isEnabled())
                self.assertEqual(sorted({n.start for n in dialog.note_preview.notes}), [0, 1440])
                dialog.meter_filter.setCurrentIndex(dialog.meter_filter.findText('3/4'))
                ids = {row[0] for row in dialog.index.rows}
                self.assertIn('native:waltz_bass', ids)
                self.assertNotIn('native:pop_stabs', ids)
            finally:
                dialog.reject()
                window.close()
