"""Only a completed left click on a block body should request an automatic audition."""
import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication

from lingfeng.music.model import Chord, DrumBlock, Project
from lingfeng.ui.main_window import MainWindow

APP=QApplication.instance() or QApplication([])
LEFT=Qt.MouseButton.LeftButton
RIGHT=Qt.MouseButton.RightButton


class BlockClickAuditionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        env=patch.dict(os.environ,LINGFENG_USER_DATA=tmp.name);env.start();self.addCleanup(env.stop)
        self.w=MainWindow(Project(chords=[Chord(0,3840),Chord(3840,3840)],
                                  drum_blocks=[DrumBlock(0,3840,'rock'),DrumBlock(3840,3840,'shuffle')]))
        self.w.resize(1200,800);self.w.show();self.w.timer.stop();self.w.autosave.stop()
        self.addCleanup(self.close)
        original=APP.doubleClickInterval()
        APP.setDoubleClickInterval(90);self.addCleanup(APP.setDoubleClickInterval,original)
        APP.processEvents()

    def close(self):
        self.w.dirty=False;self.w.close();self.w.deleteLater();APP.processEvents()

    def wait_for_audition(self,spy):
        # A slow repaint can consume an entire qWait before Qt dispatches the timer.
        self.assertTrue(spy.count() or spy.wait(3000),'block click audition timer did not fire')
        self.assertEqual(spy.count(),1)

    def test_edge_drag_right_click_and_double_click_remain_silent_in_both_lanes(self):
        w=self.w
        for drums in (False,True):
            w.chord_lane.show_track(int(drums));APP.processEvents()
            lane=w.drum_lane if drums else w.chord_lane
            block=w.project.drum_blocks[0] if drums else w.project.chords[0]
            rect=lane.rect_for(block) if drums else lane.card_rect(block)
            body=rect.center().toPoint();edge=QPoint(round(rect.right())-1,body.y())
            with self.subTest(drums=drums),patch.object(w.transport,'audition_drum_blocks' if drums else 'begin_audition') as sound:
                QTest.mouseClick(lane,LEFT,pos=edge);QTest.qWait(120)
                self.assertFalse(sound.called)
                QTest.mousePress(lane,LEFT,pos=edge);QTest.qWait(320)
                QTest.mouseMove(lane,edge-QPoint(45,0));QTest.mouseMove(lane,edge)
                QTest.mouseRelease(lane,LEFT,pos=edge);QTest.qWait(120)
                self.assertFalse(sound.called)
                QTest.mouseClick(lane,RIGHT,pos=body)
                APP.activePopupWidget().close();QTest.qWait(120)
                self.assertFalse(sound.called)
                if drums:lane.selected=set()
                else:lane.selection_event(set())
                # The chord dialog is reached through a signal bound during window construction.
                dialog=patch.object(w,'edit_drum_block') if drums else patch('lingfeng.ui.main_window.ChordDialog.exec',return_value=0)
                with dialog:
                    QTest.mouseClick(lane,LEFT,pos=body)
                    QTest.mouseDClick(lane,LEFT,pos=body)
                QTest.qWait(120)
                self.assertFalse(sound.called)

    def test_modified_clicks_preview_added_target_only(self):
        w=self.w
        for drums in (False,True):
            w.chord_lane.show_track(int(drums));APP.processEvents()
            lane=w.drum_lane if drums else w.chord_lane
            blocks=w.project.drum_blocks[:2] if drums else w.project.chords[:2]
            centers=[(lane.rect_for(b) if drums else lane.card_rect(b)).center().toPoint() for b in blocks]
            with self.subTest(drums=drums),patch.object(w.transport,'audition_drum_blocks' if drums else 'begin_audition') as sound:
                timer=lane.click_audition.timer
                first=QSignalSpy(timer.timeout)
                QTest.mouseClick(lane,LEFT,pos=centers[0])
                self.wait_for_audition(first)
                added=QSignalSpy(timer.timeout)
                QTest.mouseClick(lane,LEFT,Qt.KeyboardModifier.ShiftModifier,centers[1])
                self.wait_for_audition(added)
                self.assertEqual(sound.call_count,2)
                QTest.mouseClick(lane,LEFT,Qt.KeyboardModifier.ControlModifier,centers[1]);QTest.qWait(120)
                self.assertFalse(timer.isActive())
                self.assertEqual(sound.call_count,2)

    def test_first_sound_load_can_process_mouse_events_without_dragging(self):
        w=self.w
        before=w.project.to_dict()
        for drums in (False,True):
            w.chord_lane.show_track(int(drums));APP.processEvents()
            lane=w.drum_lane if drums else w.chord_lane
            block=w.project.drum_blocks[0] if drums else w.project.chords[0]
            rect=lane.rect_for(block) if drums else lane.card_rect(block)
            body=rect.center().toPoint()
            def load_sound(*args):
                self.assertIsNone(lane.drag)
                self.assertIsNone(lane.press_pos)
                self.assertIsNone(lane.click_audition.origin)
                self.assertFalse((lane.scroller if drums else lane.hold_timer).isActive())
                # A cold sound source may pump Qt events with the pointer now elsewhere.
                dest=body+QPoint(84,0)
                QTest.mouseMove(lane,dest);APP.processEvents()
                QTest.mouseRelease(lane,LEFT,pos=dest);APP.processEvents()
            with self.subTest(drums=drums),patch.object(w.transport,'audition_drum_blocks' if drums else 'begin_audition',side_effect=load_sound) as play:
                fired=QSignalSpy(lane.click_audition.timer.timeout)
                QTest.mousePress(lane,LEFT,pos=body)
                play.assert_not_called()
                QTest.mouseRelease(lane,LEFT,pos=body)
                self.wait_for_audition(fired)
                play.assert_called_once()
                self.assertIsNone(lane.drag);self.assertEqual(w.project.to_dict(),before);self.assertFalse(w.undo_history)
