import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication

from lingfeng.audio.midi import export_midi
from lingfeng.audio.midi_import import first_tempo, read_midi
from lingfeng.music.abc_export import serialize_abc
from lingfeng.music.abc_import import parse_abc, project_from_abc
from lingfeng.music.model import Project
from lingfeng.music.musicxml_export import export_musicxml
from lingfeng.music.musicxml_import import project_from_musicxml, read_musicxml
from lingfeng.ui.controls import import_tempo_control
from lingfeng.ui.main_window import MainWindow

APP = QApplication.instance() or QApplication([])
TUNE = 'X:1\nM:6/8\nL:1/8\nQ:3/8=61\nK:C\nCDEFGA|'


class TempoMarkTests(unittest.TestCase):
    def test_dotted_tempo_survives_abc_xml_and_project_roundtrip(self):
        data = parse_abc(TUNE)
        project = project_from_abc(data, **data.defaults())
        self.assertEqual((project.bpm, project.tempo_label), (91.5, '3/8 = 61'))
        self.assertEqual(project.measures[0].ticks, 2880)
        self.assertTrue(import_tempo_control(Project(), data).isChecked())
        self.assertFalse(import_tempo_control(project, data).isChecked())
        self.assertFalse(import_tempo_control(Project(), parse_abc(TUNE.replace('Q:3/8=61\n', ''))).isChecked())
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'roundtrip.lfs'
            project.save(path)
            restored = Project.load(path)
            self.assertEqual(restored.tempo_label, project.tempo_label)
            self.assertIn('Q:3/8=61', serialize_abc(restored))
            path = path.with_suffix('.musicxml')
            score = ET.fromstring(export_musicxml(restored, path))
            self.assertEqual(score.findtext('.//beat-unit'), 'quarter')
            self.assertIsNotNone(score.find('.//beat-unit-dot'))
            self.assertEqual(score.findtext('.//per-minute'), '61')
            self.assertEqual(score.find('.//sound').get('tempo'), '91.5')
            source = read_musicxml(path)
            self.assertTrue(import_tempo_control(Project(), source).isChecked())
            restored = project_from_musicxml(source, source.default_mapping())
            self.assertEqual((restored.tempo_unit, restored.bpm), ('3/8', 91.5))
            score.find('.//sound').set('tempo', '92')
            path.write_bytes(ET.tostring(score, encoding='utf-8'))
            source = read_musicxml(path)
            restored = project_from_musicxml(source, source.default_mapping())
            self.assertEqual((restored.bpm, restored.tempo_label), (92, '3/8 = 61'))
            self.assertIn('Q:1/4=92\n', serialize_abc(restored))

    def test_fractional_written_rate_controls_the_quarter_note_clock(self):
        source = parse_abc(TUNE.replace('3/8=61', '3/8=61.5'))
        project = project_from_abc(source, **source.defaults())
        self.assertEqual((project.tempo_rate, project.bpm), (61.5, 92.25))
        self.assertIn('Q:3/8=61.5\n', serialize_abc(project))
        self.assertEqual(parse_abc(serialize_abc(project)).bpm, 92.25)
        score = ET.fromstring(export_musicxml(project))
        self.assertEqual(score.findtext('.//per-minute'), '61.5')
        self.assertEqual(score.find('.//sound').get('tempo'), '92.25')

    def test_slow_eighths_and_fast_dotted_quarters_keep_their_actual_speed(self):
        for mark, bpm in [('1/8=30', 15), ('3/8=210', 315)]:
            with self.subTest(mark=mark), TemporaryDirectory() as folder:
                source = parse_abc(TUNE.replace('3/8=61', mark))
                project = project_from_abc(source, **source.defaults())
                self.assertEqual(project.bpm, bpm)
                xml_path = Path(folder) / 'song.musicxml'
                export_musicxml(project, xml_path)
                xml = read_musicxml(xml_path)
                restored = project_from_musicxml(xml, xml.default_mapping())
                self.assertEqual(restored.bpm, bpm)
                self.assertIn('Q:'+mark+'\n', serialize_abc(restored))
                midi_path = xml_path.with_suffix('.mid')
                export_midi(restored, midi_path)
                self.assertEqual(first_tempo(read_midi(midi_path)), bpm)

    def test_changing_units_preserves_midi_tempo_and_syncs_controls_and_undo(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, LINGFENG_USER_DATA=folder):
            data = parse_abc(TUNE)
            window = MainWindow(project_from_abc(data, **data.defaults()))
            try:
                control = window.tempo_control
                midi = export_midi(window.project, None)
                control.unit.setCurrentIndex(control.unit.findData('1/8'))
                self.assertEqual((window.project.tempo_label, control.rate.value()), ('1/8 = 183', 183))
                self.assertEqual(export_midi(window.project, None), midi)
                other = window.harmony_window.transport_controls.tempo_control
                self.assertEqual((other.unit.currentData(), other.rate.value()), ('1/8', 183))
                other.rate.setValue(150)
                self.assertEqual((window.project.bpm, control.rate.value()), (75, 150))
                window.undo()
                window.undo()
                self.assertEqual((other.unit.currentData(), control.rate.value()), ('3/8', 61))
            finally:
                window.dirty = False
                window.close()
