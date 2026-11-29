import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication, QMessageBox

from lingfeng.music.drums import BUILTINS, last_applied_pattern, render_hits
from lingfeng.music.model import DrumBlock, DrumHit, DrumPattern, Project
from lingfeng.platform.i18n import tr, tr_en
from lingfeng.ui.drum_pattern_manager import DrumPatternManager
from lingfeng.ui.main_window import MainWindow


APP = QApplication.instance() or QApplication([])


class DrumPatternManagerTests(unittest.TestCase):
    def setUp(self):
        prefs = patch.object(MainWindow,'save_preferences')
        prefs.start();self.addCleanup(prefs.stop)
        self.pattern = DrumPattern('我的节奏',4,4,[DrumHit(120,38,100)],id='custom-k',bars=2)
        self.block = DrumBlock(0,7680,self.pattern.id,speed=.5,phase_offset=120)
        self.w = MainWindow(Project(drum_patterns=[self.pattern],drum_blocks=[self.block]))
        self.w.timer.stop();self.w.autosave.stop()
        self.w.drum_lane.selected={self.block.id}
        self.manager=DrumPatternManager(self.w)

    def tearDown(self):
        self.manager.reject()
        self.w.dirty=False;self.w.close();self.w.deleteLater();APP.processEvents()

    def assert_applied(self,preset):
        project=self.w.project
        block=project.drum_blocks[0]
        self.assertFalse(block.pattern)
        self.assertEqual(block.last_pattern_edit['pattern_id'],preset.id)
        self.assertEqual(last_applied_pattern(project,block),preset)
        legacy=DrumBlock(block.start,block.duration,preset.id,speed=block.speed)
        expected=[(n.start,n.duration,n.pitch,n.velocity) for n in render_hits(project,[legacy])]
        self.assertTrue(expected)
        self.assertEqual([(n.start,n.duration,n.pitch,n.velocity) for n in project.drum_hits()],expected)

    def test_bilingual_name_tags_copy_and_project_roundtrip(self):
        m=self.manager
        for name in ('摇滚八分',tr_en(BUILTINS['rock'])):
            m.index.search.setText(name)
            self.assertEqual(m.index.current_id(),'rock')
            self.assertEqual(m.index.list.currentItem().text(),tr_en(BUILTINS['rock']))
        self.assertFalse(m.save_button.isEnabled())
        m.copy_button.click()
        key=m.index.current_id()
        self.assertNotIn(key,BUILTINS)
        self.assertTrue(m.name.hasSelectedText())
        m.name.setText('Live set');m.category.setEditText('排练')
        m.tags.setText('night，晚场, night');m.save_button.click()
        m.index.search.setText('night')
        self.assertEqual(m.index.current_id(),key)
        m.index.tags.actions_by_tag['排练'].trigger()
        self.assertEqual(m.index.list.count(),1)
        saved=Project.from_dict(self.w.project.to_dict())
        entry=next(p for p in saved.drum_patterns if p.id==key)
        self.assertEqual((entry.name,entry.category,entry.tags),('Live set','排练',['night','晚场']))
        stored=saved.to_dict()
        for item in stored['drum_patterns']:
            item.pop('category');item.pop('tags')
        legacy=Project.from_dict(stored)
        self.assertTrue(all(p.category=='' and p.tags==[] for p in legacy.drum_patterns))
        m.apply_button.click()
        self.assert_applied(entry)
        self.assertEqual(self.w.project.drum_blocks[0].speed,.5)
        self.w.undo()
        self.assertEqual(self.w.project.drum_blocks[0].pattern,self.pattern.id)

    def test_delete_used_pattern_preserves_audio_and_undo(self):
        m=self.manager
        m.refresh(self.pattern.id)
        hits=lambda:[(n.start,n.duration,n.pitch,n.velocity) for n in self.w.project.drum_hits()]
        before=hits()
        self.assertTrue(before)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No):
            m.delete_button.click()
        self.assertEqual(self.w.project.drum_patterns,[self.pattern])
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
            m.delete_button.click()
        self.assertFalse(self.w.project.drum_patterns)
        block=self.w.project.drum_blocks[0]
        self.assertEqual((block.hits,block.bars,block.phase_offset),(self.pattern.hits,2,120))
        self.assertEqual(hits(),before)
        self.w.undo()
        self.assertEqual(self.w.project.drum_patterns,[self.pattern])
        self.assertEqual(self.w.project.drum_blocks[0],self.block)

    def test_foreign_meter_can_be_browsed_and_auditioned_but_not_applied(self):
        p=DrumPattern('三拍',3,4,[DrumHit(0,36)],id='waltz')
        self.w.project.drum_patterns.append(p)
        m=self.manager;m.refresh(p.id)
        self.assertFalse(m.apply_button.isEnabled())
        with patch.object(m.transport,'audition_drum_blocks') as play:
            m.preview_button.click()
            project,blocks=play.call_args.args
            self.assertEqual((project.measures[0].numerator,blocks[0].duration),(3,2880))
            self.assertEqual([n.pitch for n in project.drum_hits()],[36])
        self.assertFalse(self.w.undo_history)

    def test_chinese_main_shows_english_presets_and_literal_custom_titles(self):
        from lingfeng.music.drums import builtin_pattern
        from lingfeng.ui.drum_block_dialog import DrumBlockDialog
        from lingfeng.ui.drum_names import source_name
        lane=self.w.drum_lane
        block=lane.block(self.block.id)
        menu=lane.context_menu(lane.rect_for(block).center())
        apply=next(a.menu() for a in menu.actions() if a.text()==tr('应用鼓型'))
        builtin=next(a for f in apply.actions() for a in f.menu().actions() if a.data()=='rock')
        self.assertEqual(builtin.text(),tr_en(BUILTINS['rock']))
        project=self.w.project
        project.drum_patterns[0].name=BUILTINS['rock']
        self.assertEqual(source_name(project,block),BUILTINS['rock'])
        quick=DrumBlockDialog(project,block)
        self.assertEqual(quick.patterns.currentText(),BUILTINS['rock'])
        index=quick.patterns.findData('rock')
        self.assertEqual(quick.patterns.itemText(index),tr_en(BUILTINS['rock']))
        recognized=DrumBlock(0,3840,'',hits=builtin_pattern('rock',4,4).hits)
        self.assertEqual(source_name(project,recognized),tr('自定义鼓型'))
        self.assertEqual(source_name(project,DrumBlock(0,3840,'',hits=[])),tr('空白节奏块'))

    def test_roll_origin_localized_and_independent_preview(self):
        self.w.open_drum_roll(self.block.id)
        roll=self.w.drum_window
        m=DrumPatternManager(self.w,roll=roll)
        self.assertIs(m.transport,roll.transport)
        self.assertEqual(m.windowTitle(),tr('管理鼓型'))
        self.assertEqual(self.manager.windowTitle(),tr('管理鼓型'))
        m.refresh('rock')
        self.assertEqual(m.name.text(),tr_en(BUILTINS['rock']))
        m.reject()

    def test_native_catalog_family_tags_and_two_bar_copy(self):
        m=self.manager
        self.assertEqual(set(m.patterns),set(BUILTINS)|{self.pattern.id})
        m.index.tags.actions_by_tag[tr('内置鼓型').casefold()].trigger()
        self.assertEqual(m.index.list.count(),50)
        m.index.tags.actions_by_tag[tr('拉丁与加勒比').casefold()].trigger()
        self.assertGreater(m.index.list.count(),1)
        m.refresh('son_clave_32')
        m.copy_button.click()
        saved=self.w.project.drum_patterns[-1]
        self.assertEqual((saved.numerator,saved.denominator,saved.bars,saved.category),(4,4,2,'拉丁与加勒比'))
        self.assertTrue(saved.hits)
        self.assertTrue(m.apply_button.isEnabled())
        m.apply_button.click()
        self.assert_applied(saved)
        self.assertTrue(self.w.project.drum_hits())
