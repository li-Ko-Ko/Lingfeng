import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QPoint,Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from lingfeng.music.model import Chord, DrumBlock, Project
from lingfeng.platform.i18n import set_language,tr
from lingfeng.ui.main_window import MainWindow
from tests.menu_helpers import find_action

APP=QApplication.instance() or QApplication([])


class DrumLaneVisibilityTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        env=patch.dict(os.environ,LINGFENG_USER_DATA=temp.name);env.start();self.addCleanup(env.stop)
        self.w=MainWindow(Project(chords=[Chord(0,3840)],drum_blocks=[DrumBlock(0,3840,'rock')]))
        self.w.resize(1200,840);self.w.show();self.w.timer.stop();self.w.autosave.stop();APP.processEvents()
        self.addCleanup(set_language,self.w.language)
        self.addCleanup(self.close,self.w)

    def close(self,w):
        w.dirty=False;w.close();w.deleteLater();APP.processEvents()

    def test_view_combinations_disjoint_rows_focus_and_language_persistence(self):
        w=self.w;acts=w.visibility_actions;lane=w.chord_lane
        self.assertTrue(acts['chords'].isChecked());self.assertFalse(acts['drums'].isChecked())
        menu=find_action(w.visibility_button.menu(),tr('轨道与导航')).menu()
        self.assertIn(acts['chords'],menu.actions());self.assertIn(acts['drums'],menu.actions())
        menu.popup(w.mapToGlobal(QPoint(30,30)))
        QTest.mouseClick(menu,Qt.MouseButton.LeftButton,pos=menu.actionGeometry(acts['drums']).center())
        self.assertEqual(w.arrangement_visibility,{'chords':True,'drums':True})
        self.assertTrue(lane.isVisible() and lane.drums.isVisible())
        self.assertGreaterEqual(lane.drums.y(),lane.card_height())
        self.assertGreaterEqual(lane.height(),lane.drums.y()+lane.drums.height())
        lane.set_velocity_visible(True)
        self.assertFalse(lane.velocity_lane.geometry().intersects(lane.drums.geometry()))
        p=lane.drums.rect_for(w.project.drum_blocks[0]).center().toPoint()
        self.assertIs(lane.childAt(lane.drums.mapTo(lane,p)),lane.drums)
        with patch.object(w.transport,'audition_drum_blocks'):
            QTest.mouseClick(lane.drums,Qt.MouseButton.LeftButton,pos=p)
        self.assertEqual(lane.active_track,'drums')
        chord=w.project.chord_at(0)
        with patch.object(w.transport,'begin_audition'):
            QTest.mouseClick(lane,Qt.MouseButton.LeftButton,pos=lane.card_rect(chord).center().toPoint())
        self.assertEqual(lane.active_track,'chords')
        QTest.mouseClick(lane.tabs,Qt.MouseButton.LeftButton,pos=lane.tabs.tabRect(1).center())
        self.assertEqual(lane.active_track,'drums');self.assertTrue(acts['chords'].isChecked())
        w.change_language('en',persist=False)
        self.assertEqual(w.chord_lane.active_track,'drums');self.assertTrue(w.chord_lane.show_chords)
        w.visibility_actions['chords'].setChecked(False)
        self.assertEqual(w.chord_lane.active_track,'drums');self.assertEqual(w.drum_lane.y(),0)
        w.visibility_actions['drums'].setChecked(False)
        self.assertTrue(w.chord_lane.isHidden());self.assertIsNone(w.chord_lane.active_track)
        w.visibility_actions['chords'].setChecked(True)
        self.assertEqual(w.chord_lane.active_track,'chords');self.assertTrue(w.drum_lane.isHidden())
        w.visibility_actions['drums'].setChecked(True)
        saved=json.loads((self.folder/'preferences.json').read_text(encoding='utf-8'))
        self.assertEqual(saved['arrangement_visibility'],{'chords':True,'drums':True})
        other=MainWindow();self.addCleanup(self.close,other)
        self.assertEqual(other.arrangement_visibility,w.arrangement_visibility)
        self.assertTrue(other.chord_lane.show_chords and other.chord_lane.show_drums)

    def test_rhythm_roll_owns_just_its_lane_and_keeps_the_ruler(self):
        w=self.w;w.open_drum_roll(w.project.drum_blocks[0].id)
        roll=w.drum_window;top=roll.arrangement
        top.sync_camera();APP.processEvents()
        before=top.height()
        self.assertTrue(roll.lane_action.isChecked())
        self.assertIn(roll.lane_action,roll.transport_controls.options.menu().actions())
        self.assertFalse(any(a.text()==tr('显示和弦轨') for a in roll.transport_controls.options.menu().actions()))
        roll.lane_action.trigger();APP.processEvents()
        self.assertTrue(top.lane.isHidden());self.assertTrue(top.ruler.isVisible())
        self.assertEqual(top.height(),top.ruler.height());self.assertGreater(before,top.height())
        self.assertEqual(w.arrangement_visibility,{'chords':True,'drums':False})
        w.change_language('en',persist=False)
        self.assertTrue(w.drum_window.arrangement.lane.isHidden())
        self.assertTrue(w.drum_window.arrangement.ruler.isVisible())
