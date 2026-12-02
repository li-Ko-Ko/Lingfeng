import unittest
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingfeng.music.abc_export import serialize_abc
from lingfeng.music.abc_import import parse_abc, project_from_abc
from lingfeng.music.beat_groups import beat_groups, beat_label, beat_line_ticks, beat_spans
from lingfeng.music.model import Measure, Project
from lingfeng.music.musicxml_export import export_musicxml
from lingfeng.music.musicxml_import import project_from_musicxml, read_musicxml


def from_abc(text):
    data = parse_abc(text)
    return project_from_abc(data, **data.defaults())


class BeatGroupingTests(unittest.TestCase):
    def test_default_compound_asymmetric_and_partial_bar(self):
        for n, groups in [(3,(1,1,1)), (5,(2,3)), (6,(3,3)), (7,(2,2,3)), (9,(3,3,3)), (12,(3,3,3,3))]:
            self.assertEqual(beat_groups(Measure(n,8)), groups)
        p = Project(measures=[Measure(6,8)])
        self.assertEqual(beat_line_ticks(p,0,0), (1440,))
        self.assertEqual(beat_label(0,beat_spans(p.measures[0]),1920), '1.2+1/3')
        p.notation['beat_lines'] = 'units'
        self.assertEqual(beat_line_ticks(p,0,0), tuple(range(480,2880,480)))
        p.notation['beat_lines'] = 'off'
        self.assertEqual(beat_line_ticks(p,0,0), ())
        self.assertEqual(beat_spans(Measure(6,8,actual_ticks=480)), ((0,1440),))

    def test_additive_meter_changes_survive_all_project_formats(self):
        p = from_abc('X:1\nM:(3+2+2)/8\nL:1/8\nK:C\nABCDEFG|[M:(2+3+2)/8]ABCDEFG|]')
        expected = [(3,2,2), (2,3,2)]
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'meter.musicxml'
            export_musicxml(p,path)
            data = read_musicxml(path)
            xml_project = project_from_musicxml(data,data.default_mapping())
        for restored in (p, Project.from_dict(p.to_dict()), from_abc(serialize_abc(p)), xml_project):
            self.assertEqual([m.beat_groups for m in restored.measures], expected)
            self.assertEqual(restored.starts,p.starts)
            self.assertTrue(restored.marker_visible(1))
        p.propagate_marker(0,'meter')
        self.assertEqual(p.measures[1].beat_groups, (3,2,2))
        p.set_markers([0],numerator=7,denominator=8,beat_groups=(2,2,3))
        self.assertEqual(p.measures[0].beat_groups, (2,2,3))
        p.change_meter(0,4,4,True)
        self.assertEqual(p.measures[0].beat_groups, ())

    def test_abc_chord_continues_when_only_the_meter_grouping_changes(self):
        data = parse_abc('X:1\nM:(2+3)/8\nL:1/8\nK:C\n"C"C5|[M:(3+2)/8]D5|]')
        project = project_from_abc(data, **(data.defaults() | {'pattern':'group_chords'}))
        self.assertEqual(project.starts, [0,2400,4800])
        self.assertEqual([(c.start,c.end,c.pattern) for c in project.chords],
                         [(0,2400,'block'),(2400,4800,'block')])
        self.assertEqual([sorted({n.start for n in c.notes}) for c in project.chords],
                         [[0,960],[0,1440]])
        self.assertEqual(sorted({n.start for n in project.harmony_notes()}), [0,960,2400,3840])

    def test_beat_line_actions_and_selected_bar_editor(self):
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        from PySide6.QtWidgets import QApplication, QDialogButtonBox
        from lingfeng.ui.dialogs import MarkerDialog
        from lingfeng.ui.main_window import MainWindow

        app = QApplication.instance() or QApplication([])
        p = from_abc('X:1\nM:6/8\nL:1/8\nK:C\nABCDEF|]')
        with TemporaryDirectory() as folder, patch.dict(os.environ,LINGFENG_USER_DATA=folder):
            w = MainWindow(p)
            try:
                w.show();app.processEvents()
                w.chord_lane.aux_ruler_scale = 1
                labels = lambda: [label for _,_,label in w.chord_lane.ruler_ticks()]
                self.assertEqual(labels(), ['1.1','1.2'])
                w.beat_line_actions['units'].trigger()
                self.assertEqual(labels(), [f'1.{i}' for i in range(1,7)])
                w.beat_line_actions['off'].trigger()
                self.assertEqual(beat_line_ticks(w.project,0,0), ())
                dialog = MarkerDialog(w.project,0,w,kind='meter')
                ok = dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok)
                dialog.grouping.setText('3+2')
                self.assertFalse(ok.isEnabled())
                dialog.grouping.setText('2+2+2')
                self.assertTrue(ok.isEnabled())
                w.project.set_markers([0], **dialog.value())
                w.beat_line_actions['grouped'].trigger()
                self.assertEqual(labels(), ['1.1','1.2','1.3'])
                dialog.deleteLater()
            finally:
                w.dirty=False;w.close();w.deleteLater();app.processEvents()
