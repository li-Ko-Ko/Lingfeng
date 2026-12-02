import os
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from lingfeng.music.chord_library import (LIBRARY_MODES,ChordPreset,RhythmPreset,RhythmStroke,apply_preset,
                                          built_in_chords,built_in_rhythms,capture_chord,capture_rhythm,save_preset)
from lingfeng.music.model import Chord,Note,PATTERNS,Project,QUALITIES,MODE_NAMES_ZH
from lingfeng.music.project_import import insert_project
from lingfeng.platform.i18n import tr
from lingfeng.ui.chord_library import ChordLibraryDialog
from lingfeng.ui.main_window import MainWindow

APP=QApplication.instance() or QApplication([])


class ChordLibraryTests(unittest.TestCase):
    def test_nine_mode_tag_filters_and_external_key_names(self):
        with patch.object(MainWindow,'save_preferences'):
            w=MainWindow(Project(chords=[Chord(0,3840)]))
        w.timer.stop();w.autosave.stop()
        dialog=ChordLibraryDialog(w,'chords')
        try:
            self.assertEqual(len(LIBRARY_MODES),9)
            for mode,query in [('Locrian','locrian'),('Harmonic minor','harmonic_minor'),
                               ('Phrygian dominant','phrygian_dominant')]:
                tag=tr(MODE_NAMES_ZH[mode]).casefold()
                dialog.index.tags.actions_by_tag[tag].trigger()
                for name in (query,MODE_NAMES_ZH[mode]):
                    dialog.index.search.setText(name)
                    self.assertEqual(dialog.index.list.count(),14,(mode,name))
                dialog.index.tags.actions_by_tag[tag].trigger()
                dialog.index.search.clear()
            dialog.tonic.setCurrentIndex(dialog.tonic.findData(3))
            for spelling in ('Ebm7(9)','D#:min7(9)'):
                dialog.index.search.setText(spelling)
                self.assertGreater(dialog.index.list.count(),0,spelling)
        finally:
            dialog.close();w.dirty=False;w.close();w.deleteLater()

    def test_all_modal_thirds_use_the_selected_key_and_keep_secondary_dominants_distinct(self):
        for tonic in range(12):
            rows={p.id:p for p in built_in_chords(tonic)}
            for mode,scale in LIBRARY_MODES.items():
                for degree,offset in enumerate(scale):
                    for size in (3,4):
                        p=rows[f'mode:{mode}:{degree}:{size}']
                        self.assertEqual(p.root,(tonic+offset)%12)
                        self.assertEqual({v%12 for v in p.pitches},
                                         {(tonic+scale[(degree+2*i)%7])%12 for i in range(size)})
                        self.assertIn('调内和弦',p.tags)
            self.assertEqual(rows['mode:Ionian:1:3'].quality,'m')
            applied=rows['color:II · V/V']
            self.assertIn('Ionian',applied.tags)
            self.assertNotIn('调内和弦',applied.tags)
            self.assertEqual((applied.root,applied.quality),((tonic+2)%12,''))
        self.assertIn('Db',next(p.name for p in built_in_chords(0) if p.id=='mode:Phrygian:1:3'))
        self.assertEqual(set(p.pattern for p in built_in_rhythms()),set(PATTERNS))
        self.assertTrue(all('rhythmdictionary' not in p.source_url for p in built_in_rhythms()))

    def test_performed_rhythm_revoices_repeats_and_trims_without_affecting_the_source(self):
        source=Chord(0,960,notes=[Note(40,137,48,62),Note(603,222,64,108)])
        preset=capture_rhythm(source,'空拍与呼应',('练习',))
        self.assertEqual([(e.start,e.duration,e.voice,e.velocity) for e in preset.events],
                         [(40,137,0,62),(603,222,1,108)])
        dest=Chord(960,1700,quality='m7')
        project=Project(chords=[source,dest])
        apply_preset(project,dest.id,preset)
        notes=dest.notes
        self.assertEqual(sorted({n.start for n in notes}),[40,603,1000,1563])
        self.assertTrue(all(n.end<=dest.duration for n in notes))
        self.assertEqual({n.pitch for n in notes},set(dest.pitches))
        self.assertTrue(all(n.velocity==108 and n.duration==137 for n in notes if n.start==1563))
        self.assertEqual([n.pitch for n in source.notes],[48,64])
        self.assertEqual(len({n.id for n in notes}),len(notes))
        saved=next(c for c in project.to_dict()['chords'] if c['id']==dest.id)
        self.assertTrue({'pattern','bar_aligned','custom_rhythm'}.isdisjoint(saved))
        project.validate()

    def test_custom_libraries_roundtrip_import_and_removal_keep_the_performance(self):
        project=Project(chords=[Chord(0,3840,root=50,quality='m',bass=5)])
        chord=project.chords[0]
        voicing=capture_chord(chord,'近距离',('室内','室内乐'))
        rhythm=capture_rhythm(chord,'慢节奏',('测试',))
        for p in [voicing,rhythm]:save_preset(project,p)
        with TemporaryDirectory() as temp:
            f=Path(temp)/'音型.lfs'
            project.save(f)
            restored=Project.load(f)
        self.assertEqual(restored.chord_presets,[voicing])
        self.assertEqual(restored.chord_rhythm_presets,[rhythm])
        src=Project(chord_presets=[replace(voicing,name='同 ID 不同排列')],chord_rhythm_presets=[rhythm])
        insert_project(restored,0,src)
        self.assertEqual(len(restored.chord_presets),2)
        self.assertEqual(len(restored.chord_rhythm_presets),1)
        save_preset(project,replace(voicing,name='新名'))
        self.assertEqual([p.name for p in project.chord_presets],['新名'])
        apply_preset(project,chord.id,voicing)
        played=[(n.start,n.duration,n.pitch,n.velocity) for n in project.harmony_notes()]
        project.chord_presets.clear()
        self.assertEqual([(n.start,n.duration,n.pitch,n.velocity) for n in project.harmony_notes()],played)
        old=project.to_dict()
        del old['chord_presets'],old['chord_rhythm_presets']
        self.assertEqual(Project.from_dict(old).chord_rhythm_presets,[])

    def test_manager_capture_tags_save_rename_apply_and_undo(self):
        with patch.object(MainWindow,'save_preferences'):
            w=MainWindow(Project(chords=[Chord(0,3840,quality='m7'),Chord(3840,3840,notes=[])]))
            w.timer.stop();w.autosave.stop()
            try:
                d=ChordLibraryDialog(w,'chords',target_id=w.project.chords[0].id)
                d.capture_target()
                d.name.setText('Quiet chord');d.tag_edit.setText('Ballad, 現場')
                d.save_new()
                saved=w.project.chord_presets[0]
                self.assertEqual(saved.tags,('Ballad','現場'))
                d.name.setText('Open chord');d.save_current()
                self.assertEqual(w.project.chord_presets[0].name,'Open chord')
                d.index.tags.actions_by_tag['ballad'].trigger()
                d.index.search.setText('Open')
                self.assertEqual(d.index.list.count(),1)
                d.target.setCurrentIndex(1)
                d.apply_current()
                self.assertEqual({n.pitch for n in w.project.chords[1].render_notes()},set(saved.pitches))
                d.delete_current()
                self.assertFalse(w.project.chord_presets)
                w.undo()
                self.assertEqual(w.project.chord_presets[0].id,saved.id)
                d.close()
                rhythm=ChordLibraryDialog(w,'rhythms')
                self.assertEqual(rhythm.index.list.count(),len(PATTERNS))
                rhythm.capture_target()
                rhythm.name.setText('Timed voices');rhythm.save_new()
                self.assertEqual(w.project.chord_rhythm_presets[0].name,'Timed voices')
                rhythm.close()
                lane=w.chord_lane
                menu=lane.context_menu(QPoint(round(lane.x_at(122)),22))
                titles=[a.text().split('\t')[0] for a in menu.actions()]
                self.assertIn(tr('管理和弦'),titles)
                self.assertIn(tr('管理和弦节奏型'),titles)
            finally:
                w.dirty=False;w.close();w.deleteLater()
