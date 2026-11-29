"""Separate, editable chord and rhythm rows on every melody/harmony roll."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from lingfeng.music.model import Chord, DrumBlock, Project
from lingfeng.ui.drum_block_dialog import DrumBlockDialog
from lingfeng.ui.main_window import MainWindow

APP=QApplication.instance() or QApplication([])
LEFT=Qt.MouseButton.LeftButton
BAR=3840


class RollArrangementTests(unittest.TestCase):
    def setUp(self):
        self.save=patch.object(MainWindow,'save_preferences');self.save.start();self.addCleanup(self.save.stop)
        self.p=Project(chords=[Chord(0,BAR),Chord(BAR,BAR,55)],
                       drum_blocks=[DrumBlock(0,BAR,'bossa'),DrumBlock(BAR,BAR,'rock')])
        self.w=MainWindow(self.p)
        self.w.resize(1200,820);self.w.show();self.w.timer.stop();self.w.autosave.stop()
        self.audition=patch.object(self.w.transport,'audition_drum_blocks');self.audition.start();self.addCleanup(self.audition.stop)
        self.chords=patch.object(self.w,'audition_chord');self.chords.start();self.addCleanup(self.chords.stop)
        APP.processEvents()

    def tearDown(self):
        self.w.dirty=False;self.w.close();self.w.deleteLater();APP.processEvents()

    def test_both_tracks_show_and_edit_independently_in_primary_and_detached_melody_windows(self):
        w=self.w
        w.melody_window.setFloating(True)
        w.set_melody_floating(1,True)
        for roll,controls,options in ((w.roll,w.view_controls,w.melody_options),
                                      (w.melody_floats[1].roll,w.melody_floats[1].view_controls,w.melody_floats[1].transport_controls.options)):
            with self.subTest(track=roll.melody_track):
                for k in ('drums','chords'):self.assertIn(controls.panel_actions[k],options.menu().actions())
                controls.panel_actions['chords'].setChecked(True)
                controls.panel_actions['drums'].setChecked(True)
                APP.processEvents()
                drums=roll.drum_lane
                self.assertTrue(roll.lane.isVisible() and drums.isVisible())
                self.assertLess(roll.lane.geometry().bottom(),drums.geometry().top())
                b=w.project.drum_blocks[0]
                QTest.mouseClick(roll.lane,LEFT,pos=roll.lane.card_rect(w.project.chords[1]).center().toPoint())
                self.assertEqual(roll.active_track,'chords')
                QTest.mouseClick(drums,LEFT,pos=drums.rect_for(b).center().toPoint())
                self.assertEqual(roll.active_track,'drums')
                self.assertEqual(w.drum_lane.selected,{b.id})
                controls.panel_actions['chords'].setChecked(False)
                self.assertTrue(roll.lane.isHidden())
                self.assertFalse(drums.isHidden())
                controls.panel_actions['drums'].setChecked(False)
                self.assertIsNone(roll.active_track)
        self.assertEqual(w.roll_lane_visibility['harmony'],dict(chords=True,drums=False))

    def test_harmony_header_keeps_ruler_and_edits_correct_block_and_history(self):
        w=self.w;w.visibility_actions['harmony'].setChecked(True)
        pane=w.harmony_window;roll=pane.roll;controls=pane.view_controls
        for k in ('chords','drums'):
            self.assertIn(controls.panel_actions[k],pane.transport_controls.options.menu().actions())
            controls.panel_actions[k].setChecked(True)
        APP.processEvents()
        self.assertEqual(roll.lane.y(),roll.timeline_height)
        self.assertEqual(roll.drum_lane.y(),roll.lane.geometry().bottom()+1)
        self.assertEqual(roll.ruler_height,roll.drum_lane.geometry().bottom()+1)
        card=w.project.drum_blocks[1];lane=roll.drum_lane;point=lane.rect_for(card).center().toPoint()
        seen=[]
        def edit():
            dialog=APP.activeModalWidget()
            seen.append(isinstance(dialog,DrumBlockDialog))
            dialog.speed.setCurrentIndex(dialog.speed.findData(.5));dialog.accept()
        QTimer.singleShot(0,edit)
        QTest.mouseDClick(lane,LEFT,pos=point)
        self.assertEqual(seen,[True]);self.assertEqual(lane.block(card.id).speed,.5)
        self.assertEqual((w.undo_history[-1].location['surface'],w.undo_history[-1].location['target']),('harmony','drums'))
        w.undo();self.assertEqual(lane.block(card.id).speed,1)
        self.assertEqual(lane.selected,{card.id})
        pane.activateWindow();lane.setFocus();APP.processEvents()
        QTest.keyClick(lane,Qt.Key.Key_C,Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(len(w.drum_lane.clipboard.entries),1)
        QTest.keyClick(lane, Qt.Key.Key_Delete)
        self.assertNotIn(card.id,{b.id for b in w.project.drum_blocks})
        w.undo();self.assertIn(card.id,{b.id for b in w.project.drum_blocks})
        controls.panel_actions['chords'].setChecked(False);APP.processEvents()
        self.assertEqual(lane.y(),roll.timeline_height)
        self.assertEqual(roll.ruler_height,roll.timeline_height+lane.height())
        controls.panel_actions['drums'].setChecked(False);APP.processEvents()
        self.assertEqual(roll.ruler_height,roll.timeline_height)

    def test_language_and_workspace_changes_keep_per_window_options(self):
        w=self.w;w.melody_window.setFloating(True);w.set_melody_floating(1,True)
        w.view_controls.panel_actions['chords'].setChecked(False)
        w.view_controls.panel_actions['drums'].setChecked(True)
        w.harmony_window.view_controls.panel_actions['drums'].setChecked(True)
        w.melody_floats[1].view_controls.panel_actions['chords'].setChecked(False)
        old={k:v.copy() for k,v in w.roll_lane_visibility.items()}
        w.switch_workspace('score');w.show_score_panel('harmony');APP.processEvents()
        self.assertTrue(w.harmony_window.roll.drum_lane.isVisible())
        w.change_language('en' if w.language=='zh' else 'zh',False)
        w.switch_workspace('compose');APP.processEvents()
        self.assertEqual(w.roll_lane_visibility,old)
        self.assertTrue(w.roll.panels['drums'])
        self.assertFalse(w.roll.panels['chords'])
        self.assertEqual(w.melody_floats[1].roll.panels['drums'],False)

    def test_restart_loads_the_two_flags_independently_for_each_roll(self):
        self.save.stop()
        with TemporaryDirectory(dir='tmp') as folder,patch('lingfeng.ui.main_window.user_data_dir',return_value=Path(folder)):
            w=self.w;w.set_melody_floating(1,True)
            w.melody_floats[1].view_controls.panel_actions['chords'].setChecked(False)
            w.melody_floats[1].view_controls.panel_actions['drums'].setChecked(True)
            w.harmony_window.view_controls.panel_actions['drums'].setChecked(True)
            snapshot=json.loads((Path(folder)/'preferences.json').read_text(encoding='utf8'))
            self.assertEqual(snapshot['roll_lane_visibility'],w.roll_lane_visibility)
            restored=MainWindow(Project())
            try:
                self.assertEqual(restored.roll_lane_visibility,w.roll_lane_visibility)
                restored.set_melody_floating(1,True)
                self.assertFalse(restored.melody_floats[1].roll.panels['chords'])
                self.assertTrue(restored.melody_floats[1].roll.panels['drums'])
                self.assertTrue(restored.harmony_window.roll.panels['chords'])
            finally:
                restored.dirty=False;restored.close();restored.deleteLater()
        self.save.start()
