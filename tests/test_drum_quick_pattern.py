"""Check source length, rotation, and redeployment through rhythm quick edit."""
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox

from lingfeng.music.drums import render_hits, resize_drum_block
from lingfeng.music.model import DrumBlock, DrumHit, DrumPattern, Project
from lingfeng.platform.i18n import tr_en
from lingfeng.ui.drum_block_dialog import DrumBlockDialog


APP=QApplication.instance() or QApplication([])
BAR=3840


class DrumQuickPatternTests(unittest.TestCase):
    def dialog(self,project,block,**kwargs):
        dialog=DrumBlockDialog(project,block,**kwargs)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def test_source_length_is_independent_of_block_and_edited_cycle(self):
        block=DrumBlock(0,BAR,'',hits=[])
        d=self.dialog(Project(),block,translate=tr_en)
        self.assertEqual(d.standard_length.text(),'—')
        d.patterns.pick('ssd_disco_beat')
        self.assertEqual((d.standard_length.text(),d.start_bar.maximum()),('2 bars',2))
        d.start_bar.setValue(2);d.bars.setValue(1)
        self.assertEqual((d.standard_length.text(),d.start_bar.value()),('2 bars',2))
        d.patterns.pick('ssd_money_beat')
        self.assertEqual(d.standard_length.text(),'1 bar')
        self.assertFalse(d.start_bar.isEnabled())
        self.assertEqual(d.start_bar.value(),1)
        d.patterns.pick('ssd_half_time_shuffle')
        self.assertTrue(d.start_bar.isEnabled());self.assertEqual(d.start_bar.value(),1)

    def test_second_bar_and_saved_options_stamp_new_extent_without_touching_earlier_performance(self):
        source=DrumPattern('bass, then snare',4,4,[DrumHit(480,36,77),DrumHit(BAR+960,38,98)],bars=2)
        block=DrumBlock(0,BAR,'',hits=[])
        p=Project(drum_patterns=[source],drum_blocks=[block])
        d=self.dialog(p,block)
        d.patterns.pick(source.id);d.start_bar.setValue(2)
        d.accept()
        stamped=d.value()
        played=lambda b:[(n.start,n.pitch,n.velocity) for n in render_hits(p,[b])]
        self.assertEqual(played(stamped),[(960,38,98)])
        self.assertFalse(stamped.pattern)
        enlarged=resize_drum_block(p,stamped,0,2*BAR)
        self.assertEqual(played(enlarged),[(960,38,98)])
        p.drum_blocks=[enlarged]
        before=p.to_dict()
        d=self.dialog(p,enlarged);d.show();APP.processEvents()
        self.assertEqual((d.patterns.currentText(),d.start_bar.value(),d.bars.value()),(source.name,2,2))
        QTest.mouseClick(d.roll_button,Qt.MouseButton.LeftButton)
        self.assertEqual(d.value(),enlarged)
        d=self.dialog(p,enlarged);d.reject()
        self.assertEqual(p.to_dict(),before)
        d=self.dialog(p,enlarged)
        d.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
        self.assertEqual(played(d.value()),[(960,38,98),(BAR+480,36,77)])

    def test_removed_project_pattern_recipe_has_a_selectable_row_and_bounded_layout(self):
        name='Bell and rim ' * 30
        source=DrumPattern(name,4,4,[DrumHit(BAR,37,88)],bars=2)
        p=Project(drum_patterns=[source]);block=DrumBlock(0,BAR,'',hits=[])
        d=self.dialog(p,block);d.patterns.pick(source.id);d.start_bar.setValue(2)
        stored=d.value();p.drum_patterns.clear()
        d=self.dialog(p,stored,translate=tr_en);d.show();APP.processEvents()
        self.assertEqual(d.patterns.currentText(),name)
        self.assertEqual(d.patterns.toolTip(),name)
        self.assertEqual(d.start_bar.value(),2)
        self.assertLess(d.sizeHint().width(),800)
        self.assertEqual([n.pitch for n in render_hits(p,[d.value()])],[37])

    def test_changed_library_preset_can_be_selected_alongside_last_applied_version(self):
        source=DrumPattern('Verse',4,4,[DrumHit(0,36)],id='verse')
        p=Project(drum_patterns=[source]);block=DrumBlock(0,BAR,'',hits=[])
        d=self.dialog(p,block);d.patterns.pick(source.id)
        stamped=d.value()
        source.hits=[DrumHit(960,38)]
        d=self.dialog(p,stamped,translate=tr_en)
        self.assertEqual(d.patterns.currentText(),'Last applied: Verse')
        self.assertEqual([n.pitch for n in render_hits(p,[d.value()])],[36])
        d.patterns.pick('verse')
        self.assertEqual([n.pitch for n in render_hits(p,[d.value()])],[38])
