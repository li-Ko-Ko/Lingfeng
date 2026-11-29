"""All orange segments of the rhythm editor must paint the same project-time frame."""
import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QEvent, QObject, QPoint
from PySide6.QtWidgets import QApplication

from lingfeng.music.model import DrumBlock, PPQ, Project
from lingfeng.ui.main_window import MainWindow


APP=QApplication.instance() or QApplication([])
BAR=4*PPQ


class PaintObserver(QObject):
    def __init__(self,widgets):
        super().__init__()
        self.painted=set()
        for widget in widgets:widget.installEventFilter(self)

    def eventFilter(self,widget,event):
        if event.type()==QEvent.Type.Paint:self.painted.add(widget)
        return False


class DrumPlayheadTests(unittest.TestCase):
    def setUp(self):
        block=DrumBlock(BAR,2*BAR,'rock',speed=2)
        self.w=MainWindow(Project(drum_blocks=[block]));self.w.resize(1200,780);self.w.show()
        self.w.open_drum_roll(block.id);self.roll=self.w.drum_window
        self.w.drum_velocity_action.setChecked(True)
        self.roll.resize(1020,670);self.w.set_theme('light',persist=False);APP.processEvents()
        for timer in (self.w.timer,self.w.autosave,self.roll.timer):timer.stop()
        self.grid=self.roll.grid;self.top=self.roll.arrangement
        self.grid.scroll_project(BAR-PPQ)
        self.layers=(self.top.ruler,self.top.lane,self.grid.viewport(),self.roll.velocity_lane)
        self.observer=PaintObserver(self.layers)
        self.addCleanup(self.close)

    def close(self):
        self.w.transport.playing=False;self.roll.transport.playing=False
        self.w.dirty=False;self.w.close();self.w.deleteLater();APP.processEvents()

    def orange_column(self,widget):
        # Sample the real ruler, arrangement strip, grid and velocity lane. Their
        # gutters differ; map painted device pixels back into the same window.
        pixmap=widget.grab();img=pixmap.toImage();dpr=pixmap.devicePixelRatioF()
        start=self.grid.viewport().mapTo(self.roll,QPoint(self.grid.gutter_width+2,0)).x()
        offset=widget.mapTo(self.roll,QPoint()).x()
        rows=[round(img.height()*fraction) for fraction in (.10,.23,.37,.53,.67,.79,.9)]
        candidates=[]
        for x in range(max(0,round((start-offset)*dpr)),img.width()):
            orange=0
            for y in rows:
                ink=img.pixelColor(x,y)
                # Allow anti-aliased edges in both the 1.5- and 2-pixel strokes.
                orange+=ink.red()-ink.green()>63 and ink.red()-ink.blue()>63 and ink.green()>=ink.blue()
            if orange>=len(rows)-1:candidates.append(x)
        self.assertTrue(candidates,f'No vertical orange cursor in {type(widget).__name__}')
        self.assertLessEqual(candidates[-1]-candidates[0],3*dpr)
        return offset+(sum(candidates)/len(candidates)+.5)/dpr

    def assert_frame(self,tick):
        expected=self.grid.viewport().mapTo(self.roll,QPoint()).x()+self.grid.project_x(tick)
        # Check updates reached the display before grab() itself triggers a repaint.
        self.observer.painted.clear()
        APP.sendPostedEvents(self.roll,QEvent.Type.UpdateRequest)
        self.assertEqual(self.observer.painted,set(self.layers))
        with patch.object(self.w.transport,'position',side_effect=AssertionError('Paint sampled the project clock')):
            columns=[self.orange_column(widget) for widget in self.layers]
        self.assertLessEqual(max(columns)-min(columns),.5,columns)
        for column in columns:self.assertAlmostEqual(column,expected,delta=1)
        return columns[0]

    def test_project_frames_remain_vertical_while_clock_advances_between_paints(self):
        w=self.w
        w.transport.playing=True;w.play_anchor=BAR-PPQ
        # Each successive read represents time spent painting another widget.
        # Paint must use the tick already supplied by the project frame.
        with patch.object(w.main_roll,'playback_clock',side_effect=iter(range(BAR+63,BAR+3000,63))) as clock:
            for factor,pan in ((1,0),(1.55,59)):
                if factor!=1:
                    self.grid.zoom_at(factor,self.grid.gutter_width+100)
                    self.grid.pan_to(self.grid.horizontalScrollBar().value()+pan)
                with self.subTest(zoom=factor):
                    xs=[]
                    for tick in (BAR+240,BAR+960,BAR+1777):
                        w.playhead=tick;w.show_cursor(tick)
                        xs.append(self.assert_frame(tick))
                    self.assertLess(xs[0],xs[1]);self.assertLess(xs[1],xs[2])
            w.transport.playing=False;w.playhead=BAR+2811;w.show_cursor(w.playhead)
            self.assert_frame(w.playhead)
            clock.assert_not_called()

    def test_source_loop_frames_repaint_visible_layers_and_restore_paused_project(self):
        w=self.w;roll=self.roll
        w.seek(BAR+2345)
        def start(*args,**kwargs):roll.transport.playing=True
        def stop():roll.transport.playing=False
        with patch.object(roll.transport,'play',side_effect=start),patch.object(roll.transport,'close',side_effect=stop):
            with patch.object(roll.transport,'position',return_value=0):
                roll.play_cycle();roll.timer.stop()
            # End of the first cycle followed by the beginning of the next.
            for relative in (1700,64,530):
                with self.subTest(offset=relative),patch.object(roll.transport,'position',side_effect=iter(range(relative,relative+2000,60))) as clock:
                    roll.update_cursor()
                    self.assert_frame(roll.preview_origin+relative)
                    self.assertEqual(clock.call_count,1)
                self.assertEqual(w.playhead,BAR+2345)
            roll.stop_preview()
            self.assert_frame(w.playhead)
