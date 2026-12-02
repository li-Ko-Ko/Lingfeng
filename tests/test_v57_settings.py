"""User-wide rhythm recognition controls, persistence and every chord surface."""
import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QEvent, QPoint
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from lingfeng.audio import velocity
from lingfeng.audio.midi import event_list
from lingfeng.music.model import Chord, PATTERNS, Project
from lingfeng.music.rhythm import analyze, label
from lingfeng.platform import chord_preferences, context_menu_preferences, i18n, rhythm_preferences
from lingfeng.platform.preferences import load_preferences, save_preferences
from lingfeng.ui import theme
from lingfeng.ui.dialogs import ChordDialog
from lingfeng.ui.main_window import MainWindow
from lingfeng.ui.piano_roll import PianoRoll

APP = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parents[1]


def song():
    project = Project()
    project.chords = [Chord(i * 3840, 3840, pattern='quarters') for i in range(3)]
    for chord in project.chords:
        chord.materialize()
    project.chords[1].custom_rhythm = True
    project.chords[2].recognition_disabled = True
    return project


class RecordingPainter:
    """Capture the actual card strings while drawing to a real Qt device."""
    def __init__(self, painter):
        self.painter = painter
        self.texts = []

    def __getattr__(self, name):
        return getattr(self.painter, name)

    def drawText(self, *args):
        self.texts.append(args[-1])
        return self.painter.drawText(*args)


class RhythmSettingsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=ROOT / 'tmp')
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        environment = patch.dict(os.environ, {
            'LINGFENG_USER_DATA': str(self.folder / 'user-data'),
            'LINGFENG_SYNTH_CACHE': str(self.folder / 'synth-index.json'),
        })
        environment.start(); self.addCleanup(environment.stop)
        self.user_data = self.folder / 'user-data'
        self.addCleanup(rhythm_preferences.load_preferences, rhythm_preferences.settings_dict())
        self.addCleanup(chord_preferences.set_preferences, chord_preferences.settings_dict())
        self.addCleanup(context_menu_preferences.set_preferences, context_menu_preferences.settings_dict())
        self.addCleanup(velocity.set_options, velocity.options())
        self.addCleanup(i18n.set_language, i18n.LANGUAGE)
        self.addCleanup(theme.apply_theme, theme.is_dark())
        self.addCleanup(theme.set_roll_palettes, copy.deepcopy(theme.CUSTOM_PALETTES))
        self.addCleanup(theme.set_roll_coloring, copy.deepcopy(theme.ROLL_COLORING))
        self.addCleanup(theme.set_note_degrees, theme.SHOW_NOTE_DEGREES)
        self.addCleanup(theme.set_accidental_preference, theme.ACCIDENTAL_PREFERENCE)
        rhythm_preferences.load_preferences({})
        i18n.set_language('zh')
        self.windows = []
        self.addCleanup(self.close_windows)

    def close_windows(self):
        for window in self.windows:
            window.dirty = False; window.close(); window.deleteLater()
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def window(self, project=None):
        window = MainWindow(project or song())
        window.timer.stop(); window.autosave.stop()
        self.windows.append(window)
        return window

    def menu(self, lane, chord):
        lane.editor.selected_chords = {chord.id}
        menu = lane.context_menu(QPoint(round(lane.x_at(chord.start + 100)), 18), preserve=True)
        self.addCleanup(menu.close)
        return menu

    def test_default_and_malformed_preferences_keep_existing_recognition_enabled(self):
        for values in (None, {}, {'rhythm_recognition': None}, {'rhythm_recognition': 0},
                       {'rhythm_recognition': 'false'}, {'rhythm_recognition': []}):
            with self.subTest(values=values):
                rhythm_preferences.set_enabled(False)
                rhythm_preferences.load_preferences(values)
                self.assertTrue(rhythm_preferences.enabled())
        rhythm_preferences.load_preferences({'rhythm_recognition': False})
        self.assertEqual(rhythm_preferences.settings_dict(), {'rhythm_recognition': False})

    def test_legacy_analysis_preference_survives_restart_and_language_switch(self):
        save_preferences(self.user_data, {
            'language': 'zh', 'rhythm_recognition': False, 'unknown_future_option': {'kept': True},
        })
        window = self.window()
        before = copy.deepcopy(window.project.to_dict())
        midi = event_list(window.project)
        self.assertFalse(rhythm_preferences.enabled())
        window.change_language('en')
        self.assertFalse(rhythm_preferences.enabled())
        window.save_preferences()
        saved = load_preferences(self.user_data)
        self.assertIs(saved['rhythm_recognition'], False)
        self.assertEqual(saved['unknown_future_option'], {'kept': True})
        self.assertEqual(window.project.to_dict(), before)
        self.assertEqual(event_list(window.project), midi)
        self.assertFalse(window.undo_history or window.redo_history or window.dirty)
        reopened = self.window(Project.from_dict(before))
        self.assertFalse(rhythm_preferences.enabled())
        self.assertIsNone(analyze(reopened.project.chords[0], reopened.project))
        self.assertEqual(reopened.project.to_dict(), before)

    def test_all_lanes_separate_explicit_patterns_from_recognition_state(self):
        window = self.window()
        before = copy.deepcopy(window.project.to_dict())
        lanes = (window.chord_lane, window.roll.lane, window.harmony_window.top_lane)
        for enabled in (False, True):
            rhythm_preferences.set_enabled(enabled)
            for lane in lanes:
                for chord in window.project.chords:
                    with self.subTest(lane=lanes.index(lane), chord=chord.start, enabled=enabled):
                        menu = self.menu(lane, chord)
                        self.assertTrue(menu.recognition_action.isEnabled())
                        self.assertEqual(menu.recognition_action.isChecked(), chord.recognition_disabled)
                        actions = menu.pattern_menu.actions()
                        self.assertEqual([action.text() for action in actions],
                                         [i18n.tr(name) for name in PATTERNS.values()])
                        self.assertFalse(any(action.isCheckable() for action in actions))
                        if not enabled:
                            self.assertEqual(label(chord, window.project), '')
                        elif chord.recognition_disabled:
                            self.assertEqual(label(chord, window.project), i18n.tr('禁用节奏型识别'))
                        elif chord.custom_rhythm:
                            self.assertEqual(label(chord, window.project), i18n.tr('自定义（锁定）'))
                        else:
                            self.assertEqual(analyze(chord, window.project).pattern, 'quarters')
        self.assertEqual(window.project.to_dict(), before)

    def test_quick_edit_uses_independent_pulses_instead_of_inferring_a_saved_texture(self):
        project = song()
        chord = project.chords[0]
        before = copy.deepcopy(project.to_dict())
        for enabled in (False, True):
            rhythm_preferences.set_enabled(enabled)
            with patch('lingfeng.music.rhythm.analyze', side_effect=AssertionError('unexpected inference')):
                dialog = ChordDialog(chord, project)
                self.addCleanup(dialog.close)
                self.assertEqual(dialog.bass_rhythm.currentData(), 'sustain')
                self.assertEqual(dialog.chord_rhythm.currentData(), 'sustain')
                dialog.regenerate.setChecked(False)
                self.assertEqual(dialog.value().notes, chord.notes)
                dialog.reject()
        self.assertEqual(project.to_dict(), before)

    def test_legacy_compact_dialog_without_rebuild_preserves_actual_notes_when_off(self):
        rhythm_preferences.set_enabled(False)
        for edit_symbol in (False, True):
            with self.subTest(edit_symbol=edit_symbol):
                project = Project()
                chord = Chord(0, 1920, pattern='up', gate=.43, velocity=49)
                project.chords = [chord]
                self.assertIsNone(chord.notes)
                before = copy.deepcopy(chord)
                expected = copy.deepcopy(chord); expected.materialize()
                if edit_symbol:
                    from lingfeng.music.chord_operations import change_root, change_quality
                    change_root(expected, 7, project, regenerate_notes=False)
                    change_quality(expected, 'm', project, regenerate_notes=False)
                signature = lambda c: [(n.id, n.event_id, n.start, n.duration, n.pitch, n.velocity)
                                        for n in c.render_notes()]
                expected_notes = signature(expected)
                dialog = ChordDialog(chord, project)
                self.addCleanup(dialog.close)
                dialog.regenerate.setChecked(False)
                dialog.duration.setValue(6)
                dialog.gate.setValue(97); dialog.velocity.setValue(111)
                dialog.chord_register.setCurrentText('C5')
                dialog.regenerate.setChecked(False)
                if edit_symbol:
                    dialog.root.setCurrentIndex(dialog.root.findData(7))
                    dialog.quality.setCurrentIndex(dialog.quality.findData('m'))
                self.assertFalse(dialog.regenerate.isChecked())
                edited = dialog.value()
                self.assertIsNotNone(edited.notes)
                self.assertEqual(signature(edited), expected_notes)
                self.assertEqual((edited.duration, edited.gate, edited.octave, edited.velocity),
                                 (5760, .97, chord.octave, 111))
                project.put_chord(edited)
                result = next(c for c in project.chords if c.id == chord.id)
                self.assertEqual(signature(result), expected_notes)
                self.assertEqual(chord, before)
                self.assertFalse(result.custom_rhythm)
                self.assertEqual(result.root % 12, 7 if edit_symbol else 0)
                self.assertEqual(result.quality, 'm' if edit_symbol else '')

    def test_floating_harmony_summary_ignores_algorithm_setting_and_preserves_view(self):
        window = self.window()
        harmony = window.harmony_window
        harmony.setFloating(True); harmony.show(); APP.processEvents()
        harmony.sync.setChecked(False)
        self.assertFalse(window.rolls_linked())
        chord = window.project.chords[0]
        harmony.select_chord(chord.id, locate=False)
        summary = harmony.summary.toolTip()
        self.assertIn(chord.name, summary)
        self.assertNotIn(i18n.tr(PATTERNS['quarters']), summary)
        roll = harmony.roll
        window.set_loop_range((960, 4800))
        roll.selection = [[100, 200]]
        roll.update_ranges()
        roll.horizontalScrollBar().setValue(270)
        roll.verticalScrollBar().setValue(500)
        before = (copy.deepcopy(roll.selection), roll.horizontalScrollBar().value(),
                  roll.verticalScrollBar().value(), copy.deepcopy(window.loop_range),
                  window.loop.isChecked(), harmony.current_id, roll.selected_chord)
        for enabled in (False, True):
            rhythm_preferences.set_enabled(enabled)
            harmony.repaint()
            APP.processEvents()
            self.assertEqual(rhythm_preferences.enabled(), enabled)
            self.assertEqual((roll.selection, roll.horizontalScrollBar().value(),
                              roll.verticalScrollBar().value(), window.loop_range,
                              window.loop.isChecked(), harmony.current_id, roll.selected_chord), before)
            self.assertEqual(harmony.summary.toolTip(), summary)
            self.assertFalse(harmony.summary.toolTip().endswith(' · '))

    def test_card_text_and_cached_paint_ignore_algorithm_setting(self):
        project = song(); roll = PianoRoll(project)
        self.addCleanup(roll.close)
        roll.resize(1000, 500); roll.show(); APP.processEvents()
        lane = roll.lane
        chord = project.chords[0]
        def card_text():
            image = QImage(lane.size(), QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(0)
            painter = QPainter(image); recording = RecordingPainter(painter)
            try:
                lane.paint_card(recording, chord, chord)
            finally:
                painter.end()
            return recording.texts
        for enabled in (True, False, True):
            rhythm_preferences.set_enabled(enabled)
            self.assertEqual(card_text(), ['I', 'C'])
            first = lane.grab().toImage()
            renders = lane.cache_renders
            self.assertEqual(lane.grab().toImage(), first)
            self.assertEqual(lane.cache_renders, renders)


if __name__ == '__main__':
    unittest.main()
