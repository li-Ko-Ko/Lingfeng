import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication

from lingfeng.music.model import Chord, DrumBlock, DrumHit, Project
from lingfeng.platform.i18n import set_language
from lingfeng.ui.main_window import MainWindow

APP=QApplication.instance() or QApplication([])


class TrackHighlightTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        env=patch.dict(os.environ,LINGFENG_USER_DATA=tmp.name);env.start();self.addCleanup(env.stop)
        self.project=Project(chords=[Chord(0,3840,60,'')],drum_blocks=[DrumBlock(0,3840,'',hits=[DrumHit(960,36),DrumHit(2880,38)])])
        self.w=MainWindow(self.project);self.w.resize(1160,780);self.w.show()
        self.w.timer.stop();self.w.autosave.stop();APP.processEvents()
        self.addCleanup(set_language,self.w.language)
        self.addCleanup(self.close,self.w)

    def close(self,w):
        w.dirty=False;w.close();w.deleteLater();APP.processEvents()

    def test_enabled_policy_obeys_track_and_never_overrides_disabled_guide(self):
        w=self.w;r=w.roll
        flags=lambda:(r.show_chord_highlight,r.show_rhythm_highlight)
        image=lambda:r.viewport().grab().toImage()
        self.assertEqual(flags(),(True,True))
        w.highlight_policy_actions['follow'].trigger()
        self.assertEqual(flags(),(True,False));chord_image=image()
        self.assertEqual(r.category(60,960),'both')
        w.visibility_actions['drums'].setChecked(True);w.notify_arrangement_track('drums')
        self.assertEqual(flags(),(False,True))
        self.assertEqual(r.category(60,960),'scale')
        self.assertNotEqual(chord_image,image())
        drum_image=image();w.rhythm_highlight_action.setChecked(False)
        self.assertNotEqual(drum_image,image())
        self.assertFalse(w.rhythm_guide_actions['enabled'].isChecked())
        w.chord_highlight_action.setChecked(False)
        for track in ('chords','drums'):
            w.notify_arrangement_track(track);self.assertEqual(flags(),(False,False))
        w.highlight_policy_actions['always'].trigger();self.assertEqual(flags(),(False,False))
        w.rhythm_guide_actions['enabled'].setChecked(True);self.assertEqual(flags(),(False,True))
        self.assertTrue(w.rhythm_highlight_action.isChecked())
        w.highlight_policy_actions['follow'].trigger()
        for key in ('chords','drums'):w.visibility_actions[key].setChecked(False)
        self.assertEqual(flags(),(False,False))

    def test_playback_follows_thumbnail_selection_and_remembers_it_when_disabled(self):
        w = self.w
        pitches = (35, 36, 37, 38, 40, 42, 49)
        block = DrumBlock(0, 3840, '', hits=[DrumHit(240 * i, p) for i, p in enumerate(pitches)])
        w.replace_project(Project(drum_blocks=[block]))
        before = w.project.to_dict()
        w.populate_thumbnail_menu()
        pieces = {a.data(): a for a in w.thumbnail_menu.actions()}
        self.assertEqual(set(pieces), set(pitches))
        self.assertEqual({p for p, a in pieces.items() if a.isChecked()}, {35, 36, 37, 38, 40})
        self.assertTrue(w.follow_drum_thumbnail_action.isChecked())
        self.assertEqual(w.transport.hidden_drum_pitches, w.thumbnail_hidden_pitches)
        pieces[42].setChecked(True)
        pieces[38].setChecked(False)
        chosen = {35, 36, 37, 40, 42}
        self.assertEqual(set(pitches) - w.transport.hidden_drum_pitches, chosen)
        w.follow_drum_thumbnail_action.setChecked(False)
        self.assertFalse(w.transport.hidden_drum_pitches)
        self.assertEqual(set(w.drum_lane.thumbnails().visible_pitches(w.thumbnail_hidden_pitches)), chosen)
        self.assertEqual(w.project.to_dict(), before)

        w.change_language('en', persist=False)
        other = MainWindow(w.project)
        self.addCleanup(self.close, other)
        self.assertFalse(other.follow_drum_thumbnail_action.isChecked())
        self.assertFalse(other.transport.hidden_drum_pitches)
        other.follow_drum_thumbnail_action.setChecked(True)
        self.assertEqual(set(pitches) - other.transport.hidden_drum_pitches, chosen)
        other.replace_project(Project(drum_blocks=[DrumBlock(0, 3840, '', hits=[DrumHit(200, 49)])]))
        other.populate_thumbnail_menu()
        self.assertEqual([(a.data(), a.isChecked()) for a in other.thumbnail_menu.actions()], [(49, False)])

    def test_legacy_thumbnail_selection_applies_to_playback(self):
        path = self.folder / 'preferences.json'
        path.write_text(json.dumps({'thumbnail_hidden_pitches': [38]}), encoding='utf8')
        restored = MainWindow(self.project)
        self.addCleanup(self.close, restored)
        self.assertTrue(restored.follow_drum_thumbnail_action.isChecked())
        self.assertEqual(restored.thumbnail_hidden_pitches, {38})
        self.assertEqual(restored.transport.hidden_drum_pitches, {38})

    def test_floating_views_follow_local_lane_and_keep_disabled_policy_after_restart(self):
        w=self.w
        w.highlight_policy_actions['follow'].trigger()
        w.visibility_actions['drums'].setChecked(True);w.notify_arrangement_track('drums')
        w.visibility_actions['harmony'].setChecked(True)
        pane=w.harmony_window;pane.setFloating(True);pane.show();APP.processEvents()
        for key in ('drums','chords'):pane.view_controls.panel_actions[key].setChecked(True)
        pane.roll.activate_track('chords')
        self.assertFalse(pane.roll.show_rhythm_highlight)
        self.assertTrue(w.roll.show_rhythm_highlight)
        pane.roll.activate_track('drums');self.assertTrue(pane.roll.show_rhythm_highlight)
        w.rhythm_highlight_action.setChecked(False);self.assertFalse(pane.roll.show_rhythm_highlight)
        w.change_language('en',persist=False)
        other=MainWindow(self.project);self.addCleanup(self.close,other)
        self.assertEqual(other.highlight_policy,'follow')
        self.assertFalse(other.rhythm_highlight_action.isChecked())
        self.assertFalse(other.rhythm_guide_actions['enabled'].isChecked())

    def test_compact_tab_controls_have_clickable_space_above_roll(self):
        w=self.w
        for width in (840,1200):
            w.resize(width,760);APP.processEvents()
            for button in (w.melody_float,w.melody_hide,w.harmony_window.float_button,w.harmony_window.hide_button,
                           w.score_float,w.score_close):
                self.assertLess(button.width(),w.play_button.width())
                self.assertLess(button.height(),w.play_button.height())
            self.assertFalse(w.melody_float.geometry().intersects(w.melody_hide.geometry()))
            button=w.melody_hide
            self.assertLess(button.mapToGlobal(button.rect().bottomLeft()).y(),
                            w.roll.viewport().mapToGlobal(w.roll.viewport().rect().topLeft()).y())
