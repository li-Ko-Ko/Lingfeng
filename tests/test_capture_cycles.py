"""Whole-bar templates preserve rests, performance and every complete repetition."""
import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication, QDialog

from lingfeng.music.chord_library import capture_bar_rhythm, render_rhythm
from lingfeng.music.cycles import complete_cycle
from lingfeng.music.model import Chord, Note, Project
from lingfeng.music.progressions import capture_preset, make_preset, presets
from lingfeng.platform import i18n
from lingfeng.ui.chord_library import ChordLibraryDialog
from lingfeng.ui.main_window import MainWindow
from lingfeng.ui.progression_dialogs import CaptureProgressionDialog, ProgressionDialog, ProgressionEntryDialog

APP=QApplication.instance() or QApplication([])
BAR=3840


def song(roots):
    return Project(chords=[Chord(i*BAR,BAR,root) for i,root in enumerate(roots)])


def captured(p):
    return capture_preset(p,{c.id for c in p.chords})


class CompleteCycleTests(unittest.TestCase):
    def test_exact_period_requires_divisibility_and_every_matching_bar(self):
        for sequence, expected in [('',(0,0)),('AAAA',(1,4)),('ABAB',(2,2)),('ABA',(3,1)),
                                   ('ABCABCABC',(3,3)),('AABAA',(5,1)),('ABACAB',(6,1))]:
            with self.subTest(seq=sequence):
                self.assertEqual(complete_cycle(sequence),expected)

    def test_progression_period_uses_meter_releases_velocity_pitch_and_rests(self):
        p=song([48,55,48,55])
        result=captured(p)
        self.assertEqual(result['cycle'],dict(bars=2,repeats=2,chords=2))
        self.assertEqual(result['sequence'],'I V I V')
        self.assertEqual(presets([result]),[result])
        for mutation in ('velocity','timing','octave','meter','rest'):
            with self.subTest(mutation=mutation):
                p=song([48,55,48,55])
                last=p.chords[-1]
                if mutation=='velocity':last.velocity+=1
                if mutation=='timing':last.notes=[Note(1,BAR-1,pitch,last.velocity) for pitch in last.pitches]
                if mutation=='octave':last.octave=1
                if mutation=='meter':p.measures[3].numerator,p.measures[3].denominator=8,8
                if mutation=='rest':
                    last.duration=BAR-100
                    p.chords.append(Chord(4*BAR-100,100,notes=[]))
                self.assertEqual(captured(p)['cycle']['bars'],4)
        p=song([48,55,48])
        self.assertEqual(captured(p)['cycle'],dict(bars=3,repeats=1,chords=3))

    def test_tied_midi_views_differ_from_repeated_attacks_and_section_bounds_include_rests(self):
        p=song([48,48,48,48])
        for i,c in enumerate(p.chords):
            c.notes=[Note(0,BAR,60,72,event_id='held' if i<2 else '')]
            c.marked=True
        self.assertEqual(captured(p)['cycle']['bars'],4)
        c=Chord(BAR-240,1000,48)
        p=Project(chords=[c])
        with self.assertRaisesRegex(ValueError,'小节|bar'):
            captured(p)
        entry=capture_preset(p,{c.id},bounds=(BAR,3*BAR))
        self.assertEqual(entry['sequence'],'I')
        self.assertEqual(entry['cycle'],dict(bars=2,repeats=1,chords=1))

    def test_chord_rhythm_captures_complete_voice_performance_at_each_repetition(self):
        strokes=[Note(i*BAR+60,186,48+i%2,50+i%2) for i in range(4)]
        c=Chord(BAR,4*BAR,notes=strokes)
        p=Project(chords=[c])
        preset,period,reps=capture_bar_rhythm(p,c,'Phrase')
        self.assertEqual((preset.length,period,reps),(2*BAR,2,2))
        events=lambda notes:[(n.start,n.duration,n.pitch,n.velocity) for n in notes]
        self.assertEqual(events(render_rhythm(preset,[48,49],c.duration)),events(strokes))
        c.notes[-1].velocity+=1
        self.assertEqual(capture_bar_rhythm(p,c,'Phrase')[1:],(4,1))
        c.duration-=1
        with self.assertRaisesRegex(ValueError,'小节|bar'):
            capture_bar_rhythm(p,c,'Phrase')

    def test_capture_and_entry_dialogs_report_complete_length_in_both_languages(self):
        self.addCleanup(i18n.set_language,i18n.LANGUAGE)
        for language in ('zh','en'):
            i18n.set_language(language)
            p=song([48,55,48,55]);ids={c.id for c in p.chords}
            capture=CaptureProgressionDialog(p,ids)
            entry=capture.value()
            self.assertIn('2',capture.cycle_info.text())
            self.assertIn('I – V × 2',capture.cycle_info.text())
            self.assertIn('4-bar' if language=='en' else '4 小节',capture.cycle_info.text())
            capture.close()
            edit=ProgressionEntryDialog(entry)
            edit.name.setText('Kept');edit.tags.setText('Verse')
            self.assertEqual(edit.value()['cycle'],entry['cycle'])
            edit.sequence.setText('I IV I')
            self.assertNotIn('cycle',edit.value())
            self.assertIn('3-chord' if language=='en' else '3 个和弦',edit.cycle_info.text())
            edit.sequence.setText('I IV I IV')
            self.assertIn('I – IV × 2',edit.cycle_info.text())
            edit.close()
            apply=ProgressionDialog(p,p.chords[0].id,[entry])
            self.assertIn('I – V × 2',apply.info.text())
            self.assertEqual(apply.value()['text'],'I V I V')
            apply.close()
            partial=song([48]);partial.chords[0].duration=BAR//2
            with self.assertRaisesRegex(ValueError,'barlines' if language=='en' else '小节线'):
                captured(partial)
        old=make_preset('I IV','Old')
        self.assertEqual(presets([old]),[old])

    def test_actual_save_rejects_discontinuous_and_partial_blocks_without_changing_library(self):
        with patch.object(MainWindow,'save_preferences'):
            w=MainWindow(song([48,53,55]));w.timer.stop();w.autosave.stop()
            try:
                before=list(w.progression_presets)
                with patch.object(w,'status_message') as feedback,patch.object(ProgressionEntryDialog,'exec') as dialog:
                    self.assertFalse(w.capture_progression({w.project.chords[i].id for i in (0,2)}))
                    self.assertRegex(feedback.call_args.args[0],'连续|consecutive')
                    w.project.chords[0].duration=120
                    self.assertFalse(w.capture_progression({w.project.chords[0].id}))
                    self.assertRegex(feedback.call_args.args[0],'小节线|barlines')
                    dialog.assert_not_called()
                self.assertEqual(w.progression_presets,before)
                rhythm=ChordLibraryDialog(w,'rhythms',target_id=w.project.chords[0].id)
                rhythm.capture_target()
                self.assertRegex(rhythm.capture_preview.text(),'小节线|barlines')
                rhythm.close()
                w.project.chords[0].duration=BAR
                with patch.object(ProgressionEntryDialog,'exec',return_value=QDialog.DialogCode.Accepted):
                    self.assertTrue(w.capture_progression({c.id for c in w.project.chords}))
                self.assertIn(captured(w.project),w.progression_presets)
            finally:
                w.dirty=False;w.close();w.deleteLater()
