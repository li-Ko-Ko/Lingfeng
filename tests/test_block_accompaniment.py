"""Quick editing writes two independent MIDI layers into the chord block."""
import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QDialogButtonBox

from lingfeng.music.block_accompaniment import block_notes
from lingfeng.music.model import Chord, Measure, Note, PPQ, Project
from lingfeng.music.note_operations import resize_chord
from lingfeng.ui.dialogs import ChordDialog


APP = QApplication.instance() or QApplication([])


class BlockAccompanimentTests(unittest.TestCase):
    def test_two_independent_registers_and_attacks(self):
        chord = Chord(0, 4 * PPQ, root=50, quality='m', bass=5, gate=1)
        project = Project(chords=[chord])
        notes = block_notes(chord, project, bass_rhythm='strong', chord_rhythm='offbeat')
        bass = [(n.start, n.duration) for n in notes if n.pitch == 41]
        self.assertEqual(bass, [(0, PPQ), (2 * PPQ, PPQ)])
        upper = [n for n in notes if n.pitch >= 60]
        self.assertEqual({n.pitch for n in upper}, {62, 65, 69})
        self.assertEqual({n.start for n in upper}, {PPQ // 2 + i * PPQ for i in range(4)})
        self.assertEqual({n.duration for n in upper}, {PPQ // 2})

    def test_grouped_meter_and_partial_bar(self):
        p = Project(measures=[Measure(6, 8)])
        chord = Chord(PPQ, PPQ, root=59, quality='add9', gate=1)
        notes = block_notes(chord, p, bass_rhythm='weak', chord_rhythm='eighths', chord_start=48)
        self.assertEqual({n.pitch for n in notes if n.pitch >= 48}, {49, 51, 54, 59})
        self.assertEqual([(n.start,n.duration) for n in notes if n.pitch == 47], [(PPQ//2, PPQ//2)])

    def test_dialog_range_validation_commit_and_resize(self):
        old = Chord(0, 4 * PPQ, notes=[], recognized=False)
        p = Project(chords=[old])
        with patch('lingfeng.music.rhythm.analyze', side_effect=AssertionError):
            d = ChordDialog(old, p)
            self.addCleanup(d.deleteLater)
            ok = d.buttons.button(QDialogButtonBox.StandardButton.Ok)
            d.chord_register.setEditText('c2')
            self.assertFalse(ok.isEnabled())
            d.chord_register.setEditText('c3')
            self.assertTrue(ok.isEnabled())
            self.assertIn('B3', d.chord_register.limit.text())
            d.bass_rhythm.setCurrentIndex(d.bass_rhythm.findData('eighths'))
            d.chord_rhythm.setCurrentIndex(d.chord_rhythm.findData('sustain'))
            chord = d.value()
            p.put_chord(chord)
            saved = p.to_dict()['chords'][0]
            self.assertNotIn('pattern', saved)
            self.assertNotIn('bass_rhythm', saved)
            self.assertEqual({n.pitch for n in chord.notes}, {36, 48, 52, 55})
            longer = resize_chord(chord, 0, 6 * PPQ, project=p)
            self.assertEqual(longer.notes, chord.notes)

    def test_edit_quality_without_regeneration_keeps_separate_bass_and_played_gates(self):
        chord = Chord(0, 4 * PPQ, bass=4, notes=[Note(0, 3*PPQ, 40, 64)])
        for tick, length, velocity in ((0, 600, 72), (PPQ, 400, 99)):
            chord.notes.extend(Note(tick, length, pitch, velocity) for pitch in (60,64,67))
        project = Project(chords=[chord])
        d = ChordDialog(chord, project)
        self.addCleanup(d.deleteLater)
        d.regenerate.setChecked(False)
        d.quality.setCurrentIndex(d.quality.findData('m7'))
        edited = d.value()
        self.assertEqual(edited.bass,4)
        self.assertEqual(edited.notes[0],chord.notes[0])
        for tick,length,velocity in ((0,600,72),(PPQ,400,99)):
            self.assertEqual({(n.pitch,n.duration,n.velocity) for n in edited.notes
                              if n.start==tick and n.pitch>=60},
                             {(pitch,length,velocity) for pitch in (60,63,67,70)})


if __name__ == '__main__':
    unittest.main()
