"""Exercise both rhythm-block editing entry points and the shared project camera."""
import os
import unittest
from dataclasses import replace
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from lingfeng.music.model import DrumBlock, DrumHit, Project
from lingfeng.ui.drum_block_dialog import DrumBlockDialog
from lingfeng.ui.main_window import MainWindow


APP = QApplication.instance() or QApplication([])
LEFT = Qt.MouseButton.LeftButton


class DrumBlockDialogTests(unittest.TestCase):
    def setUp(self):
        self.preferences = patch.object(MainWindow, 'save_preferences')
        self.preferences.start()
        self.addCleanup(self.preferences.stop)
        self.w = MainWindow(Project())
        self.w.resize(1220,780)
        self.w.show()
        self.w.timer.stop()
        self.w.autosave.stop()
        self.w.chord_lane.show_track(1)
        APP.processEvents()
        self.audition = patch.object(self.w.transport, 'audition_drum_blocks')
        self.audition.start()
        self.addCleanup(self.audition.stop)

    def tearDown(self):
        self.w.dirty = False
        self.w.close()
        self.w.deleteLater()
        APP.processEvents()

    def test_double_click_and_keyboard_edit_preserve_custom_hits(self):
        block = DrumBlock(480, 3840, '', hits=[DrumHit(0, 37, 107)], bars=2, phase_offset=240)
        self.w.replace_project(Project(drum_blocks=[block]))
        lane = self.w.drum_lane
        point = lane.rect_for(block).center().toPoint()
        seen = []
        def change_speed():
            dialog = APP.activeModalWidget()
            seen.append(isinstance(dialog, DrumBlockDialog))
            seen.append([dialog.speed.itemData(i) for i in range(dialog.speed.count())])
            dialog.speed.setCurrentIndex(dialog.speed.findData(.5))
            dialog.accept()
        QTimer.singleShot(0, change_speed)
        QTest.mouseDClick(lane, LEFT, pos=point)
        self.assertEqual(seen, [True, [.25, .5, 1, 2, 4]])
        edited = lane.block(block.id)
        self.assertEqual((edited.speed, edited.hits, edited.bars, edited.phase_offset), (.5, block.hits, 2, 240))
        self.assertIsNone(self.w.drum_window)
        self.assertEqual(len(self.w.undo_history), 1)
        QTimer.singleShot(0, lambda:APP.activeModalWidget().reject())
        lane.command('edit_chord')
        self.assertEqual(len(self.w.undo_history), 1)
        self.w.undo()
        self.assertEqual(lane.block(block.id), block)

    def test_quick_preset_opens_standard_roll_with_single_edit(self):
        lane = self.w.drum_lane
        block = lane.arrangement()[1]
        lane.selected = {block.id}
        def use_preset():
            dialog = APP.activeModalWidget()
            dialog.patterns.setCurrentIndex(dialog.patterns.findData('ssd_money_beat'))
            dialog.speed.setCurrentIndex(dialog.speed.findData(2))
            QTest.mouseClick(dialog.roll_button, LEFT)
        QTimer.singleShot(0, use_preset)
        lane.command('edit_chord')
        updated = lane.block(block.id)
        self.assertFalse(updated.pattern)
        self.assertEqual((updated.last_pattern_edit['pattern_id'],updated.last_pattern_edit['speed']),('ssd_money_beat',2))
        self.assertEqual((updated.start,updated.end),(block.start,block.end))
        self.assertEqual(len(self.w.undo_history), 1)
        self.assertTrue(self.w.drum_window.isVisible())
        self.assertEqual(self.w.drum_window.block_id, block.id)
        self.w.undo()
        self.assertFalse(self.w.project.drum_blocks)

    def test_quick_fill_edits_one_block_regardless_of_clicked_bar(self):
        from lingfeng.music.drum_fills import FILL_GROUPS
        base=DrumBlock(0,3*3840,'rock')
        self.w.replace_project(Project(drum_blocks=[base]))
        def sounding():return [(n.start,n.duration,n.pitch,n.velocity) for n in self.w.project.drum_hits()]
        original_notes=sounding()
        lane=self.w.drum_lane
        lane.lane.editor.zoom=60
        point=lambda tick:QPoint(round(lane.lane.x_at(tick)),lane.height()//2)
        group,keys=list(FILL_GROUPS.items())[-1]
        observed=[]
        def configure():
            dialog=APP.activeModalWidget()
            observed.append(dialog.fill_enabled.isChecked())
            QTest.mouseClick(dialog.fill_enabled,LEFT)
            dialog.fill_group.setCurrentIndex(dialog.fill_group.findData(group))
            dialog.fill_pattern.setCurrentIndex(dialog.fill_pattern.findData(keys[-1]))
            dialog.accept()
        QTimer.singleShot(0,configure)
        QTest.mouseDClick(lane,LEFT,pos=point(3840+600))
        self.assertEqual(observed,[False])
        self.assertEqual(lane.block(base.id).fill,keys[-1])
        def uncheck():
            dialog=APP.activeModalWidget()
            observed.append((dialog.fill_enabled.isChecked(),dialog.fill_pattern.currentData()))
            QTest.mouseClick(dialog.fill_enabled,LEFT)
            dialog.accept()
        QTimer.singleShot(0,uncheck)
        QTest.mouseDClick(lane,LEFT,pos=point(600))
        self.assertEqual(observed[-1],(True,keys[-1]))
        normal=lane.block(base.id)
        self.assertIsNone(normal.fill)
        self.assertEqual(normal.last_pattern_edit['pattern_id'],'rock')
        self.assertEqual(sounding(),original_notes)
        self.w.undo()
        self.assertEqual(lane.block(base.id).fill,keys[-1])

    def test_drum_menu_edits_only_selected_blocks_with_one_undo(self):
        blocks=[DrumBlock(0,2*3840,'rock'),DrumBlock(2*3840,3840,'shuffle'),DrumBlock(3*3840,3840,'rock')]
        self.w.replace_project(Project(drum_blocks=blocks))
        lane=self.w.drum_lane
        lane.lane.editor.zoom=60
        lane.selected={blocks[0].id,blocks[1].id}
        self.w.main_roll.selectionChanged.emit([[3*3840,4*3840]])
        point=lambda tick:QPoint(round(lane.lane.x_at(tick)),lane.height()//2)
        QTest.mouseClick(lane,Qt.MouseButton.RightButton,pos=point(3840+480))
        menu=APP.activePopupWidget()
        self.assertIsNotNone(menu)
        self.assertEqual(len(menu.fill_choices.groups),3)
        choices=menu.fill_choices
        menu.setActiveAction(choices.menuAction())
        QTest.keyClick(menu,Qt.Key.Key_Right)
        self.assertTrue(choices.isVisible())
        family=choices.groups[0]
        choices.setActiveAction(family.menuAction())
        QTest.keyClick(choices,Qt.Key.Key_Right)
        self.assertTrue(family.isVisible())
        option=next(a for a in family.actions() if a.data()=='snare_four')
        QTest.mouseClick(family,LEFT,pos=family.actionGeometry(option).center())
        fills=lambda:[lane.block(b.id).fill for b in blocks]
        self.assertEqual(fills(),['snare_four','snare_four',None])
        self.assertEqual(len(self.w.undo_history),1)
        self.w.undo()
        self.assertEqual(fills(),[None,None,None])
        self.w.redo()
        self.assertEqual(fills(),['snare_four','snare_four',None])
        ruler=self.w.timeline
        ruler_menu=ruler.measure_menu(QPoint(round(ruler.roll.x_at(3*3840+480)),10))
        self.assertFalse(hasattr(ruler_menu,'fill_choices'))
        outside=lane.context_menu(point(3*3840+480))
        self.assertEqual(lane.selected,{blocks[2].id})
        outside.fill_choices.groups[0].actions()[1].trigger()
        self.assertEqual(fills(),['snare_four','snare_four','snare_triplet'])

    def test_top_lane_edits_selects_and_ruler_aligns_with_project(self):
        first = DrumBlock(120, 3240, 'rock')
        second = DrumBlock(3840, 3840, 'shuffle')
        project = Project(drum_blocks=[first, second])
        project.change_meter(2, 3, 4)
        self.w.replace_project(project)
        self.w.open_drum_roll(first.id)
        APP.processEvents()
        roll = self.w.drum_window
        local_audition = patch.object(roll.transport, 'audition_drum_blocks')
        local_audition.start()
        self.addCleanup(local_audition.stop)
        top, grid = roll.arrangement, roll.grid
        lane = top.lane
        ordered=(roll.transport_controls,roll.edit_toolbar,top.ruler,lane,grid,roll.velocity_lane)
        positions=[widget.mapTo(roll,QPoint()).y() for widget in ordered]
        self.assertEqual(positions,sorted(set(positions)))
        self.w.main_roll.zoom_at(1.5)
        grid.scroll_project(480)
        APP.processEvents()
        for tick in (960,3840,7680):
            expected = grid.mapTo(roll, QPoint(round(grid.project_x(tick)),0)).x()
            actual = top.ruler.mapTo(roll, QPoint(round(top.ruler.x_at(tick)),0)).x()
            self.assertLessEqual(abs(expected-actual), 1)
            self.assertEqual(self.w.main_roll.x_at(tick), top.ruler.x_at(tick))
        QTest.mouseClick(lane, LEFT, pos=lane.rect_for(second).center().toPoint())
        self.assertEqual(roll.block_id, second.id)
        self.assertEqual(self.w.drum_lane.selected, {second.id})
        QTest.mouseClick(top.ruler, LEFT, pos=QPoint(round(top.ruler.x_at(3840)),top.ruler.height()-4))
        self.assertEqual(self.w.playhead, 3840)
        self.assertFalse(roll.transport.playing)
        grid.scroll_project(0)
        rect = lane.rect_for(first)
        original_hits = lane.thumbnails().blocks[first.id].rows
        edge = QPoint(round(rect.right()-1), round(rect.center().y()))
        away = QPoint(round(top.x_at(4600)), edge.y())
        QTest.mousePress(lane, LEFT, pos=edge)
        QTest.mouseMove(lane, away)
        self.assertTrue(lane.preview)
        self.assertEqual(lane.preview_data()[first.id].rows,original_hits)
        self.assertEqual(lane.block(first.id), first)
        QTest.mouseMove(lane, edge)
        QTest.mouseRelease(lane, LEFT, pos=edge)
        self.assertEqual(lane.block(first.id), first)
        self.assertFalse(self.w.undo_history)
        QTest.mousePress(lane, LEFT, pos=edge)
        QTest.mouseMove(lane, away)
        QTest.mouseRelease(lane, LEFT, pos=away)
        self.assertGreater(lane.block(first.id).end,first.end)
        self.assertEqual(lane.thumbnails().blocks[first.id].rows,original_hits)
        self.assertEqual(self.w.undo_history[-1].location['surface'], 'drum_roll')
        self.w.undo()
        self.assertEqual(lane.block(first.id), first)

    def test_top_lane_body_click_and_explicit_audition_use_local_audio(self):
        from lingfeng.audio.events import DRUM_DEVICE
        from lingfeng.platform.i18n import tr
        first = DrumBlock(0, 3840, 'rock')
        second = DrumBlock(3840, 3840, 'shuffle')
        project = Project(drum_blocks=[first, second], drum_volume=71)
        project.audio['drums'] = dict(device=DRUM_DEVICE, program=24)
        self.w.replace_project(project)
        self.w.open_drum_roll(first.id)
        APP.processEvents()
        roll = self.w.drum_window
        lane = roll.arrangement.lane
        point = lane.rect_for(first).center().toPoint()
        with patch.object(roll.transport, 'audition_drum_blocks') as local:
            lane.selected=set()
            QTest.mouseClick(lane, LEFT, pos=point)
            QTest.qWait(APP.doubleClickInterval()+40)
            local.assert_called_once_with(self.w.project,[first])
            self.assertEqual(roll.transport.settings['drums'], project.audio['drums'])
            self.assertEqual(roll.transport.volumes['drums'], 71)
            menu = lane.context_menu(point)
            next(a for a in menu.actions() if a.text()==tr('试听')).trigger()
            lane.next_block()
            self.assertEqual(lane.selected,{second.id})
            self.assertEqual([call.args[1] for call in local.call_args_list], [[first],[first]])
            self.w.transport.audition_drum_blocks.assert_not_called()
            main = self.w.drum_lane
            QTest.mouseClick(main, LEFT, pos=main.rect_for(first).center().toPoint())
            QTest.qWait(APP.doubleClickInterval()+40)
            self.w.transport.audition_drum_blocks.assert_called_once_with(self.w.project,[first])
            self.assertEqual(local.call_count, 2)

    def test_bisect_preserves_multi_bar_phase_and_rejects_mixed_rates(self):
        block = DrumBlock(0, 7680, 'son_clave_32')
        self.w.replace_project(Project(drum_blocks=[block]))
        lane = self.w.drum_lane
        lane.selected = {block.id}
        hits = lambda:[(n.start,n.pitch,n.velocity) for n in self.w.project.drum_hits()]
        original = hits()
        lane.bisect_selected()
        self.assertEqual(hits(), original)
        self.assertTrue(lane.can_merge())
        lane.merge()
        self.assertEqual(hits(), original)
        self.w.undo()
        second = self.w.project.drum_blocks[1]
        lane.selected = {b.id for b in self.w.project.drum_blocks}
        second.speed = 2
        self.assertFalse(lane.can_merge())

    def test_open_roll_preserves_range_and_applying_pattern_refills_current_extent(self):
        from lingfeng.music.drums import fill_bounds, render_hits, resize_drum_block, source_bounds
        from lingfeng.ui.drum_pattern_manager import DrumPatternManager
        bar=3840
        original=DrumBlock(bar,bar,'rock',fill='snare_four')
        project=Project(drum_blocks=[original])
        enlarged=resize_drum_block(project,original,0,3*bar)
        project.drum_blocks=[enlarged]
        self.w.replace_project(project)
        lane=self.w.drum_lane
        lane.selected={enlarged.id}
        initial=(source_bounds(enlarged),fill_bounds(project,enlarged))
        quick=DrumBlockDialog(project,enlarged,self.w)
        quick.roll_button.click()
        self.assertEqual(quick.value(),enlarged)
        quick.deleteLater()
        quick=DrumBlockDialog(project,enlarged,self.w)
        quick.speed.setCurrentIndex(quick.speed.findData(2))
        quick.bars.setValue(2)
        changed=quick.value()
        self.assertEqual((changed.start,changed.end),(0,3*bar))
        self.assertEqual((changed.last_pattern_edit['speed'],changed.last_pattern_edit['bars']),(2,2))
        self.assertEqual(fill_bounds(project,changed),(3*bar-960,3*bar))
        self.assertTrue(any(n.start<bar for n in render_hits(project,[changed])))
        self.assertTrue(any(2*bar<=n.start<3*bar-960 for n in render_hits(project,[changed])))
        quick.fill_pattern.activated.emit(quick.fill_pattern.currentIndex())
        new_fill=quick.value()
        self.assertEqual(source_bounds(new_fill),(0,3*bar))
        self.assertEqual(fill_bounds(project,new_fill),(3*bar-960,3*bar))
        quick.patterns.pick('rock')
        self.assertEqual(source_bounds(quick.value()),(0,3*bar))
        quick.deleteLater()
        hand=replace(enlarged,pattern='',hits=[DrumHit(240,37,77)])
        local=DrumBlockDialog(project,hand,self.w)
        local.patterns.pick(None)
        self.assertEqual(source_bounds(local.value()),(0,3*bar))
        self.assertEqual(local.value().hits,hand.hits)
        local.deleteLater()
        menu=lane.context_menu(lane.rect_for(enlarged).center())
        action=next(a for family in menu.fill_choices.groups for a in family.actions() if a.data()=='snare_four')
        action.trigger()
        self.assertEqual(fill_bounds(self.w.project,lane.block(enlarged.id)),(3*bar-960,3*bar))
        self.assertEqual(source_bounds(lane.block(enlarged.id)),initial[0])
        self.w.undo()
        self.assertEqual(lane.block(enlarged.id),enlarged)
        manager=DrumPatternManager(self.w)
        manager.refresh('rock')
        manager.apply_button.click()
        self.assertEqual(source_bounds(lane.block(enlarged.id)),(0,3*bar))
        self.assertEqual(fill_bounds(self.w.project,lane.block(enlarged.id)),(3*bar-960,3*bar))
        manager.deleteLater()

    def test_extended_grid_leaves_project_ruler_inert_and_paints_full_gutter(self):
        from lingfeng.ui.theme import color
        block = DrumBlock(0, 3840, '', hits=[DrumHit(0, 36)], bars=16, speed=.25)
        self.w.replace_project(Project(drum_blocks=[block]))
        self.w.open_drum_roll(block.id)
        APP.processEvents()
        roll = self.w.drum_window
        top = roll.arrangement
        image = top.grab().toImage()
        for y, background in ((2, '#F8FAFC'), (top.editor.bar_ruler_height+2, '#EDF2F7'),
                              (top.ruler.height()+2, '#FAFBFD')):
            for x in (4, 75, 136):
                self.assertEqual(image.pixelColor(x,y), color(background))
        self.w.seek(960)
        roll.grid.scroll_project(self.w.project.end + 3840)
        APP.processEvents()
        self.assertLessEqual(top.ruler.x_at(self.w.project.end), 66)
        outside = QPoint(170,top.ruler.height()-4)
        QTest.mouseClick(top.ruler, LEFT, pos=outside)
        with patch.object(self.w.transport, 'play') as play:
            QTest.mouseDClick(top.ruler, LEFT, pos=outside)
            play.assert_not_called()
        self.assertEqual(self.w.playhead, 960)
        self.assertIsNone(top.ruler.gesture.state)

    def test_independent_quick_edit_and_ruler_follow_chinese_main(self):
        from lingfeng.platform.i18n import set_language, tr
        set_language('zh')
        block=self.w.drum_lane.arrangement()[0]
        self.w.open_drum_roll(block.id)
        top=self.w.drum_window.arrangement
        main_menu=self.w.drum_lane.context_menu(self.w.drum_lane.rect_for(block).center())
        self.assertIn('编辑节奏块…',[a.text() for a in main_menu.actions()])
        floating_menu=top.lane.context_menu(top.lane.rect_for(block).center())
        self.assertIn('编辑节奏块…',[a.text() for a in floating_menu.actions()])
        menu=top.ruler.measure_menu(QPoint(100,10))
        self.assertEqual(menu.actions()[0].text(),self.w.timeline.measure_menu(QPoint(100,10)).actions()[0].text())
        titles=[]
        def observe():
            dialog=APP.activeModalWidget()
            titles.append((dialog.windowTitle(),tr('编辑节奏块')))
            dialog.reject()
        QTimer.singleShot(0,observe)
        self.w.edit_drum_block(block.id,top.lane)
        self.assertEqual(titles,[('编辑节奏块','编辑节奏块')])
