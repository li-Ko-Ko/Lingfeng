import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionSlider

from lingfeng.audio.events import DRUM_CHANNEL, ROUTED_CHANNELS
from lingfeng.audio.midi import export_midi
from lingfeng.music.model import DrumBlock, Note, Project
from lingfeng.platform.i18n import set_language
from lingfeng.ui.main_window import MainWindow


APP=QApplication.instance() or QApplication([])


class MidiOutput:
    def __init__(self):self.messages=[]
    def send(self,*message):self.messages.append(message)
    def close(self):pass


class MixerSoloTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)
        env=patch.dict(os.environ,LINGFENG_USER_DATA=temp.name);env.start();self.addCleanup(env.stop)
        self.w=MainWindow(Project(notes=[Note(0,7680,60)],drum_blocks=[DrumBlock(0,7680,'rock')]))
        self.addCleanup(set_language,self.w.language)
        self.w.resize(1020,720);self.w.show();self.w.timer.stop();self.w.autosave.stop();APP.processEvents()
        self.addCleanup(self.close)

    def close(self):
        self.w.dirty=False;self.w.close();self.w.deleteLater();APP.processEvents()

    def test_multi_solo_and_explicit_mute_update_all_windows_and_preserve_project(self):
        w=self.w;w.open_drum_roll(w.project.drum_blocks[0].id)
        w.open_harmony();w.melody_window.setFloating(True)
        ref=w.project.to_dict()
        pre=self.path/'before.mid';post=self.path/'after.mid';export_midi(w.project,pre)
        a=w.audio_footer;b=w.drum_window.volume_controls
        a.mutes['melody'].click()
        b.solos['melody'].click()
        self.assertTrue(all(v==0 for v in w.effective_volumes().values()))
        a.solos['drums'].click()
        for footer in w.shared_footers():
            self.assertTrue(footer.solos['drums'].isChecked())
            self.assertTrue(footer.mutes['melody'].isChecked());self.assertFalse(footer.mutes['melody'].soft_muted)
            self.assertTrue(footer.mutes['instrument'].soft_muted);self.assertFalse(footer.mutes['instrument'].isChecked())
            self.assertFalse(footer.mutes['drums'].soft_muted)
            self.assertEqual(footer.solos['chords'].text(),'S');self.assertEqual(footer.mutes['chords'].text(),'M')
        self.assertEqual(w.effective_volumes()['drums'],w.project.drum_volume)
        self.assertEqual(w.effective_volumes()['chords'],0)
        self.assertEqual(w.effective_volumes()['melody'],0)
        w.harmony_window.volume_controls.mutes['melody'].click()
        self.assertEqual(w.effective_volumes()['melody'],w.project.volume_for('melody'))
        w.score_footer.mutes['chords'].click()
        w.change_language('en',False);w.set_theme('dark',False);APP.processEvents()
        self.assertEqual(w.soloed_tracks(),{'drums','melody'})
        self.assertIn('Solo',w.audio_footer.solos['melody'].accessibleName())
        self.assertIn('temporarily muted',w.audio_footer.mutes['instrument'].accessibleDescription().lower())
        for role in ('melody','drums'):w.audio_footer.solos[role].click()
        self.assertFalse(w.audio_footer.mutes['instrument'].soft_muted)
        self.assertTrue(w.audio_footer.mutes['chords'].isChecked());self.assertEqual(w.effective_volumes()['chords'],0)
        export_midi(w.project,post);self.assertEqual(pre.read_bytes(),post.read_bytes())
        self.assertEqual(w.project.to_dict(),ref)

    def test_slow_slider_drag_updates_live_volume_and_all_views_before_release(self):
        w=self.w;out=MidiOutput();w.transport.router_opener=lambda settings:out
        w.open_drum_roll(w.project.drum_blocks[0].id)
        preview_out=MidiOutput();w.drum_window.transport.router_opener=lambda settings:preview_out
        w.drum_window.transport.configure(w.project.audio);w.drum_window.transport.open(drums=True)
        start=w.project.drum_volume
        w.transport.play(w.project,0,volumes=w.effective_volumes());worker=w.transport.thread
        slider=w.audio_footer.sliders['drums']
        style=QStyleOptionSlider();slider.initStyleOption(style)
        pos=slider.style().subControlRect(QStyle.ComplexControl.CC_Slider,style,QStyle.SubControl.SC_SliderHandle,slider).center()
        try:
            QTest.mousePress(slider,Qt.MouseButton.LeftButton,pos=pos)
            self.assertTrue(slider.isSliderDown())
            for x in (slider.width()//3,7):
                QTest.mouseMove(slider,QPoint(x,pos.y()))
                level=w.project.drum_volume
                self.assertNotEqual(start,level)
                self.assertTrue(all(f.sliders['drums'].value()==level for f in w.shared_footers()))
                self.assertIn((0xb0|DRUM_CHANNEL,7,level),out.messages)
                self.assertIn((0xb0|DRUM_CHANNEL,7,level),preview_out.messages)
                QTest.qWait(410);self.assertFalse(w.undo_history)
            QTest.mouseRelease(slider,Qt.MouseButton.LeftButton,pos=QPoint(7,pos.y()))
            self.assertEqual(len(w.undo_history),1)
            self.assertIs(w.transport.thread,worker)
            w.undo();self.assertEqual(w.project.drum_volume,start)
        finally:w.transport.stop()

    def test_numeric_draft_ignores_other_controls_and_mute_preserves_real_track_level(self):
        w=self.w;out=MidiOutput();w.transport.router_opener=lambda settings:out
        w.transport.play(w.project,0,volumes=w.effective_volumes());worker=w.transport.thread
        field=w.audio_footer.values['melody'];slider=w.audio_footer.sliders['melody']
        before=w.project.volume_for('melody')
        try:
            w.activateWindow();field.setFocus();field.selectAll();QTest.keyClicks(field,'32')
            self.assertEqual((w.project.volume_for('melody'),slider.value(),w.transport.volumes['melody']),(before,before,before))
            w.audio_footer.solos['drums'].click()
            w.audio_footer.sliders['chords'].setValue(52)
            self.assertEqual(field.lineEdit().text(),'32')
            self.assertEqual(w.project.volume_for('melody'),before)
            QTest.keyClick(field,Qt.Key.Key_Return)
            self.assertEqual((w.project.volume_for('melody'),slider.value(),w.transport.volumes['melody']),(32,32,0))
            w.audio_footer.mutes['instrument'].click();out.messages.clear()
            w.mutate('note',lambda p:p.notes.append(Note(400,240,67)))
            self.assertEqual(w.transport.volumes['melody'],0);self.assertEqual(w.transport.volumes['instrument'],0)
            w.audio_footer.solos['drums'].click()
            self.assertIn((0xb0,7,32),out.messages)
            self.assertEqual(w.transport.volumes['instrument'],0)
            self.assertIs(w.transport.thread,worker)
        finally:w.transport.stop()

    def test_live_changes_send_track_cc7_without_restarting_transport(self):
        w=self.w;out=MidiOutput()
        w.transport.router_opener=lambda settings:out
        w.transport.play(w.project,0,volumes=w.effective_volumes())
        worker=w.transport.thread
        try:
            w.audio_footer.solos['drums'].click()
            self.assertTrue(w.transport.playing);self.assertIs(w.transport.thread,worker)
            for role in ('melody','instrument','chords'):
                self.assertIn((0xb0|ROUTED_CHANNELS[role][0],7,0),out.messages)
            self.assertIn((0xb0|DRUM_CHANNEL,7,w.project.drum_volume),out.messages)
            out.messages.clear();w.audio_footer.mutes['drums'].click()
            self.assertIn((0xb0|DRUM_CHANNEL,7,0),out.messages)
            w.audio_footer.solos['drums'].click()
            self.assertIn((0xb0|ROUTED_CHANNELS['instrument'][0],7,w.project.volume_for('instrument')),out.messages)
            self.assertIs(w.transport.thread,worker)
        finally:w.transport.stop()

    def test_s_and_m_share_dimensions_and_type_across_themes_and_window_sizes(self):
        w=self.w;w.open_harmony();w.open_current_drum_roll()
        w.melody_window.setFloating(True);w.harmony_window.setFloating(True)
        w.audio_footer.solos['drums'].click()
        for theme in ('light','dark'):
            w.set_theme(theme)
            for width in (680,1080,1400):
                w.resize(width,720)
                for pane in (w.melody_window,w.harmony_window,w.drum_window):pane.resize(width,620)
                APP.processEvents()
                for footer in w.shared_footers():
                    footer.ensurePolished();footer.layout().activate()
                    for role,mute in footer.mutes.items():
                        solo=footer.solos[role]
                        with self.subTest(theme=theme,width=width,window=footer,track=role):
                            self.assertEqual(solo.size().toTuple(),(23,23))
                            self.assertEqual(solo.size(),mute.size());self.assertEqual(solo.y(),mute.y())
                            self.assertFalse(solo.geometry().intersects(mute.geometry()))
                            self.assertEqual(solo.font().toString(),mute.font().toString())
                            self.assertEqual(solo.fontMetrics().horizontalAdvance('S'),mute.fontMetrics().horizontalAdvance('M'))
