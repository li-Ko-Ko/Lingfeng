import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QEvent
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication
from lingfeng.music.chord_operations import chord_details, chord_for_degree, roman_label
from lingfeng.music.model import Chord, Context, Note, Project
from lingfeng.platform.chord_preferences import display_context, relative_major_enabled, set_relative_major
from lingfeng.platform.preferences import load_preferences
from lingfeng.ui import theme
from lingfeng.ui.dialogs import ChordDialog
from lingfeng.ui.main_window import MainWindow
from lingfeng.ui.piano_roll import PianoRoll

APP = QApplication.instance() or QApplication([])


class RelativeMajorDisplayTests(unittest.TestCase):
    def test_coloring_uses_actual_mode_for_both_rolls_and_all_four_categories(self):
        length = 5 * 960
        project = Project(notes=[Note(0,length,64), Note(0,length,68)], chords=[Chord(0,length,52)])
        keys = [(48,'Ionian'), (50,'Dorian'), (57,'Aeolian'),
                (57,'Harmonic minor'), (52,'Phrygian dominant')]
        project.contexts = [Context(i*960, (i+1)*960 if i+1<len(keys) else project.end, tonic, mode)
                            for i,(tonic,mode) in enumerate(keys)]
        self.addCleanup(theme.set_roll_coloring, theme.ROLL_COLORING)
        theme.set_roll_coloring({})
        for role in ('melody', 'harmony'):
            roll = PianoRoll(project,role=role)
            self.addCleanup(roll.deleteLater)
            for enabled in (False,True):
                set_relative_major(enabled)
                for i,(_tonic,mode) in enumerate(keys):
                    with self.subTest(role=role, mode=mode, relative=enabled):
                        tick = i*960
                        raised = i>=3
                        wanted = ['both', 'scale', 'other',
                                  'both' if raised else 'chord', 'other' if raised else 'scale']
                        for layer in ('background','note'):
                            colors = [roll.category(pc,tick,layer=layer) for pc in (64,62,66,68,67)]
                            self.assertEqual(colors,wanted)
                self.assertEqual(roll.note_degree_label(62,960,1920),'2' if enabled else '1')
                self.assertEqual(roll.note_degree_label(68,2880,3840),'♯5' if enabled else '7')

    def test_relative_display_changes_text_only_in_roll_and_chord_card_painting(self):
        class TextFreePainter(QPainter):
            def drawText(self,*args):
                pass

        def painted(size,draw):
            image=QImage(size,QImage.Format.Format_RGB32)
            image.fill(0)
            painter=TextFreePainter(image)
            try:
                draw(painter)
            finally:
                painter.end()
            return image

        project=Project(notes=[Note(0,1920,68)],chords=[Chord(0,3840,52)])
        project.contexts=[Context(0,960,50,'Dorian'),Context(960,project.end,57,'Harmonic minor')]
        for role in ('melody','harmony'):
            roll=PianoRoll(project,role=role)
            self.addCleanup(roll.deleteLater)
            roll.resize(720,440);roll.external_ruler=True
            roll.show();APP.processEvents();roll.center_pitch(65)
            roll.selected_chords={project.chords[0].id}
            roll.preview=Note(480,240,63)
            roll.drag=('draw',)
            images=[]
            for enabled in (False,True):
                set_relative_major(enabled)
                images.append((painted(roll.viewport().size(),roll.paint_content),
                               painted(roll.lane.size(),roll.lane.paint_content)))
            self.assertEqual(images[0],images[1],role)
            roll.close()

    def test_new_chord_keeps_the_modal_root_with_relative_degree_labels(self):
        project=Project()
        project.contexts=[Context(0,project.end,57,'Aeolian')]
        for enabled,caption in ((True,'6 · A'),(False,'1 · A')):
            set_relative_major(enabled)
            dialog=ChordDialog(Chord(0,960,notes=[],recognized=False),project)
            self.addCleanup(dialog.deleteLater)
            self.assertEqual(dialog.root.currentData(),9)
            self.assertEqual(dialog.root.currentText(),caption)

    def test_relative_keys_share_one_label_even_across_the_written_octave(self):
        set_relative_major(True)
        p=Project(chords=[Chord(0,3*960,52)])
        p.contexts=[Context(0,960,52),Context(960,1920,49,'Aeolian'),
                    Context(1920,p.end,49,'Harmonic minor')]
        self.assertEqual([display_context(c).tonic for c in p.contexts],[52]*3)
        self.assertEqual(roman_label(p,p.chords[0],roll=True),'I')
        self.assertEqual(PianoRoll.note_degree_label(type('Roll',(),{'project':p})(),64,0,3*960),'1')

    def setUp(self):
        self.addCleanup(set_relative_major, relative_major_enabled())
        self.addCleanup(theme.set_accidental_preference, theme.ACCIDENTAL_PREFERENCE)
        set_relative_major(True)

    def test_parallel_variants_spell_the_raised_fifth_in_both_accidental_preferences(self):
        for tonic, mode in ((57, 'Harmonic minor'), (52, 'Phrygian dominant')):
            project = Project(chords=[Chord(0,960,56,'dim',flat=True)])
            project.contexts = [Context(0,project.end,tonic,mode)]
            reference = display_context(project.contexts[0])
            self.assertEqual(reference.tonic, 48)
            old = project.chords[0]
            for preference in ('sharp', 'flat'):
                theme.set_accidental_preference(preference)
                self.assertEqual(theme.pitch_class_choices(reference.tonic,reference.mode)[8],
                                 ('#5 · G#',8))
                self.assertEqual(roman_label(project,old,roll=True),'♯v°')
                self.assertEqual(chord_for_degree(project,old,5,3).pcs, {8,11,2})
                roll = type('Roll', (), {'project': project})()
                self.assertEqual(PianoRoll.note_degree_label(roll,68,0,960), '♯5')

    def test_switch_persists_and_keeps_written_key_pitches_and_score_labels(self):
        directory = Path(self.enterContext(TemporaryDirectory(dir='tmp')))
        self.enterContext(patch('lingfeng.ui.main_window.user_data_dir', return_value=directory))
        project = Project(notes=[Note(0,480,69)], chords=[Chord(0,960,57,'m')])
        project.contexts = [Context(0,project.end,57,'Aeolian')]
        window = MainWindow(project)
        window.timer.stop();window.autosave.stop()
        try:
            before = project.to_dict()
            self.assertTrue(window.relative_major_action.isChecked())
            for enabled, degree, roman in ((True,'6','vi'), (False,'1','i')):
                window.relative_major_action.setChecked(enabled)
                self.assertEqual(window.roll.note_degree_label(69,0,480),degree)
                self.assertEqual(window.harmony_window.roll.note_degree_label(69,0,480),degree)
                self.assertEqual(roman_label(project,project.chords[0],roll=True),roman)
                hint = chord_details(project,project.chords[0],roll=True)
                self.assertEqual('Aeolian' in hint, not enabled)
                self.assertEqual(roman_label(project,project.chords[0]),'i')
                self.assertEqual(project.to_dict(),before)
            self.assertFalse(load_preferences(directory)['relative_major_display'])
        finally:
            window.dirty=False;window.close();window.deleteLater()
            APP.sendPostedEvents(None,QEvent.Type.DeferredDelete)
