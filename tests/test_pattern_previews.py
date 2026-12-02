import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication

from lingfeng.audio.transport import Transport
from lingfeng.music.chord_library import RhythmPreset, RhythmStroke
from lingfeng.music.model import Chord, DrumHit, DrumPattern, Project
from lingfeng.ui.chord_library import ChordLibraryDialog
from lingfeng.ui.drum_pattern_manager import DrumPatternManager
from lingfeng.ui.main_window import MainWindow

APP=QApplication.instance() or QApplication([])


class PatternPreviewTests(unittest.TestCase):
    def setUp(self):
        self.preset=RhythmPreset('offbeats','Offbeats',(),7680,2,(RhythmStroke(300,90,0,49),RhythmStroke(5400,200,1,117)))
        self.w=MainWindow(Project(chords=[Chord(0,3840,62,'m')],chord_rhythm_presets=[self.preset]))
        self.w.timer.stop();self.w.autosave.stop()
        self.addCleanup(self.close)

    def close(self):
        self.w.dirty=False;self.w.close();self.w.deleteLater();APP.processEvents()

    def test_drum_preview_and_audition_share_actual_two_bar_hits(self):
        dlg=DrumPatternManager(self.w);self.addCleanup(dlg.reject)
        dlg.refresh('ssd_disco_beat');dlg.show();APP.processEvents()
        graph=dlg.note_preview
        self.assertEqual(graph.length,7680);self.assertIn(36,graph.rows);self.assertIn(38,graph.rows)
        self.assertTrue(any(n.start>=3840 for n in graph.notes))
        self.assertFalse(graph.viewport().grab().isNull())
        with patch.object(dlg.transport,'audition_drum_blocks') as play:
            dlg.preview_button.click()
        preview,blocks=play.call_args.args
        def performed(notes):return [(n.start,n.pitch,n.velocity,n.duration) for n in notes]
        self.assertEqual(performed(preview.drum_hits()),performed(graph.notes));self.assertEqual(blocks[0].duration,graph.length)

    def test_both_libraries_mark_the_current_bar_groups(self):
        p=self.w.project
        p.set_markers([0],numerator=7,denominator=8,beat_groups=(3,2,2),allow_trim=True)
        self.w.refresh()
        drums=DrumPatternManager(self.w);self.addCleanup(drums.reject)
        preset = DrumPattern('Grouped seven',7,8,[DrumHit(0,36)])
        p.drum_patterns.append(preset)
        drums.refresh(preset.id)
        self.assertEqual(drums.selected_pattern().id, preset.id)
        chords=ChordLibraryDialog(self.w,'rhythms');self.addCleanup(chords.reject)
        chords.refresh(selected_id='native:group_chords')
        for graph in (drums.note_preview,chords.note_preview):
            self.assertEqual(list(graph.beat_marks(0,3359)),[(0,0,0),(1440,0,1),(2400,0,2)])

    def test_accompaniment_preview_plays_performed_draft_and_handles_invalid_edits(self):
        before=self.w.project.to_dict()
        dlg=ChordLibraryDialog(self.w,'rhythms');self.addCleanup(dlg.reject)
        dlg.refresh(selected_id=self.preset.id);dlg.show();APP.processEvents()
        graph=dlg.note_preview
        self.assertEqual(graph.length,7680)
        self.assertEqual({(n.start,n.duration,n.velocity) for n in graph.notes},{(300,90,49),(5400,200,117)})
        self.assertEqual(set(graph.rows),{n.pitch for n in self.w.project.chords[0].render_notes()})
        with patch.object(Transport,'begin_chord_audition') as play:
            dlg.listen_button.click()
        chord,bpm=play.call_args.args
        self.assertEqual(bpm,self.w.project.bpm)
        self.assertEqual([(n.start,n.duration,n.pitch,n.velocity) for n in chord.render_notes()],
                         [(n.start,n.duration,n.pitch,n.velocity) for n in graph.notes])
        dlg.events.item(0,0).setText('invalid');APP.processEvents()
        self.assertFalse(dlg.listen_button.isEnabled());self.assertFalse(graph.notes)
        dlg.refresh(selected_id='native:up');self.assertTrue(dlg.listen_button.isEnabled());self.assertGreater(len(graph.notes),1)
        self.assertEqual(self.w.project.to_dict(),before)
