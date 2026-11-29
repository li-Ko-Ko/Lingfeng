"""Section progression previews capture the same chords they display."""
import os
import unittest
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication, QDialog, QPushButton
from lingfeng.music.model import Chord, Context, Note, Project
from lingfeng.music.progressions import capture, capture_preset
from lingfeng.music.progressions import apply, selection_root_query
from lingfeng.platform.chord_preferences import relative_major_enabled, set_relative_major
from lingfeng.ui.progression_dialogs import ProgressionDialog
from lingfeng.ui.progression_dialogs import CaptureProgressionDialog
from lingfeng.ui.section_progression_dialog import SectionProgressionDialog, section_progressions

APP=QApplication.instance() or QApplication([])


def song():
    project=Project()
    project.measures[1].section='Verse'
    project.measures[3].section='Chorus'
    project.contexts=[Context(0,3840,48),Context(3840,project.end,55)]
    project.chords=[Chord(2880,1920,48),Chord(4800,1920,55,notes=[],marked=True),
                    Chord(6720,960,notes=[],recognized=False),
                    Chord(11520,960,notes=[Note(0,960,55)],recognized=False)]
    return project


class SectionProgressionTests(unittest.TestCase):
    def test_reference_tonic_stays_in_sync_for_preview_capture_search_and_apply(self):
        self.addCleanup(set_relative_major,relative_major_enabled())
        for mode,tonic,root,quality,relative,modal in (
                ('Aeolian',57,57,'m','vi','i'),
                ('Dorian',50,50,'m','ii','i'),
                ('Harmonic minor',57,56,'dim','#v°','vii°'),
                ('Phrygian dominant',52,56,'dim','#v°','iii°')):
            for enabled in (True,False):
                with self.subTest(mode=mode,relative=enabled):
                    set_relative_major(enabled)
                    p=Project()
                    p.contexts=[Context(0,p.end,tonic,mode)]
                    chord=Chord(0,p.measures[0].ticks,root,quality,flat=True)
                    p.chords=[chord]
                    expected=relative if enabled else modal
                    reference=0 if enabled else tonic%12
                    self.assertEqual(capture(p,{chord.id}),expected)
                    self.assertEqual(section_progressions(p)[0].roman.replace('♯','#'),expected)
                    self.assertEqual(selection_root_query(p,{chord.id}),expected.upper().rstrip('°'))
                    dialog=CaptureProgressionDialog(p,{chord.id})
                    self.assertEqual(dialog.tonic.currentData(),reference)
                    self.assertEqual(dialog.value()['sequence'],expected)
                    dialog.close()
                    dialog=ProgressionDialog(p,chord.id,[])
                    self.assertEqual(dialog.tonic.currentData(),reference)
                    dialog.close()
                    apply(p,chord.id,expected,keep_rhythm=False)
                    self.assertEqual((p.chords[0].root%12,p.chords[0].quality),(root%12,quality))
                    self.assertEqual((p.contexts[0].tonic,p.contexts[0].mode),(tonic,mode))

    def test_midbar_section_includes_only_its_sounding_chords(self):
        p=Project()
        p.measures[0].set_section_points([(960,'A'),(1920,'B')])
        p.chords=[Chord(0,960,48),Chord(960,960,50),Chord(1920,960,55)]
        intro,a,b=section_progressions(p)
        self.assertEqual((intro.start_tick,intro.end_tick),(0,960))
        self.assertEqual((a.chord_ids,b.chord_ids),({p.chords[1].id},{p.chords[2].id}))
        preset=capture_preset(p,a.chord_ids,bounds=(a.start_tick,a.end_tick))
        self.assertEqual(preset['sequence'],'II')
        self.assertFalse(a.cycle)

    def test_crossing_chord_and_symbolic_chord_use_same_preview_and_capture_anchor(self):
        p=song();before=p.to_dict();intro,verse,chorus=section_progressions(p)
        self.assertEqual((intro.first_bar,intro.end_bar,intro.names,intro.roman),(0,1,'C','I'))
        self.assertEqual((verse.first_bar,verse.end_bar,verse.context_tick),(1,3,3840))
        self.assertEqual(verse.chord_ids,{c.id for c in p.chords[:2]})
        self.assertEqual((verse.names,verse.roman),('C – G','IV – I'))
        self.assertIn('2',verse.cycle)
        self.assertEqual(capture(p,verse.chord_ids,context_tick=verse.context_tick),'IV I')
        dialog=CaptureProgressionDialog(p,verse.chord_ids,context_tick=verse.context_tick,
                                        bounds=(p.starts[verse.first_bar],p.starts[verse.end_bar]))
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.value()['sequence'],'IV I')
        self.assertEqual(chorus.roman,'?');self.assertTrue(chorus.save_issue)
        self.assertEqual(p.to_dict(),before)

    def test_save_forwards_row_and_jump_closes_with_its_first_bar(self):
        save=Mock(return_value=True)
        dialog=SectionProgressionDialog(song(),save);self.addCleanup(dialog.close);dialog.show()
        adds=dialog.findChildren(QPushButton,'saveSectionProgression')
        jumps=dialog.findChildren(QPushButton,'jumpSectionProgression')
        self.assertEqual(len(adds),3);self.assertFalse(adds[2].isEnabled())
        adds[1].click()
        save.assert_called_once_with(dialog.rows[1].chord_ids,parent=dialog,context_tick=3840,bounds=(3840,11520))
        self.assertTrue(dialog.isVisible());self.assertTrue(dialog.feedback.text())
        jumps[2].click()
        self.assertEqual(dialog.result(),QDialog.DialogCode.Accepted)
        self.assertEqual(dialog.jump_bar,3);self.assertFalse(dialog.isVisible())

    def test_unmarked_project_has_one_non_saveable_row_when_empty(self):
        p=Project();rows=section_progressions(p)
        self.assertEqual(len(rows),1)
        self.assertEqual((rows[0].first_bar,rows[0].end_bar),(0,len(p.measures)))
        self.assertFalse(rows[0].chord_ids);self.assertTrue(rows[0].save_issue)


if __name__=='__main__':unittest.main()
