import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QPushButton

from lingfeng.music.model import DrumBlock, DrumHit, Project
from lingfeng.music.drums import pattern_for_block
from lingfeng.ui.main_window import MainWindow
from lingfeng.ui.drum_block_dialog import DrumBlockDialog
from lingfeng.platform import i18n


APP=QApplication.instance() or QApplication([])
LEFT=Qt.MouseButton.LeftButton


class DrumPianoRollTests(unittest.TestCase):
    def setUp(self):
        patcher=patch.object(MainWindow,'save_preferences');patcher.start();self.addCleanup(patcher.stop)
        block=DrumBlock(3840+480,960,hits=[DrumHit(480,36,103),DrumHit(3960,38,78)],bars=2,speed=2)
        self.w=MainWindow(Project(drum_blocks=[block]))
        self.w.resize(1200,800);self.w.show();self.w.timer.stop();self.w.autosave.stop()
        self.w.open_drum_roll(block.id)
        self.roll=self.w.drum_window;self.grid=self.roll.grid
        self.roll.resize(1150,620);APP.processEvents()
        self.addCleanup(self.close_windows)

    def close_windows(self):
        if self.w.drum_window:self.w.drum_window.close()
        self.w.dirty=False;self.w.close();self.w.deleteLater();APP.processEvents()

    def point(self,tick,pitch):
        return QPoint(round(self.grid.project_x(tick))+1,self.grid.row_y(pitch)+self.grid.row_height//2)

    def edit_source(self,bars,speed=None):
        roll=self.w.drum_window
        def edit():
            dialog=APP.activeModalWidget()
            dialog.bars.setValue(bars)
            if speed is not None:dialog.speed.setCurrentIndex(dialog.speed.findData(speed))
            dialog.accept()
        QTimer.singleShot(0,edit)
        self.w.edit_drum_block(roll.block_id,roll.arrangement.lane)

    def cycle_action(self):
        roll=self.w.drum_window
        lane=roll.arrangement.lane
        self.block_menu=lane.context_menu(lane.rect_for(roll.block()).center())
        return next(a for a in self.block_menu.actions() if a.text()==i18n.tr('循环试听当前鼓型'))

    def test_draw_select_move_and_remove(self):
        roll,grid=self.roll,self.grid
        self.assertTrue(roll.isWindow());self.assertNotIsInstance(roll,QDialog)
        self.assertLess(roll.pitches.index(38),roll.pitches.index(36))
        grid.scroll_project(grid.origin)
        with patch.object(roll.transport,'audition'),patch.object(self.w.transport,'audition') as global_audition:
            roll.tool.setCurrentIndex(roll.tool.findData('draw'))
            QTest.mouseClick(grid.viewport(),LEFT,pos=self.point(4320,37))
            self.assertIn((4320,37),grid.hits)
            roll.tool.setCurrentIndex(roll.tool.findData('smart'))
            start=self.point(4320,37)+QPoint(2,0)
            end=self.point(4560,38)+QPoint(2,0)
            QTest.mousePress(grid.viewport(),LEFT,pos=start)
            QTest.mouseMove(grid.viewport(),end)
            QTest.mouseRelease(grid.viewport(),LEFT,pos=end)
            self.assertIn((4560,38),grid.hits);self.assertNotIn((4320,37),grid.hits)
            QTest.keyClick(grid.viewport(),Qt.Key.Key_Delete)
            self.assertNotIn((4560,38),grid.hits)
            self.w.undo();self.assertIn((4560,38),grid.hits)
            global_audition.assert_not_called()

    def test_loop_full_cycle_tempo_rate_and_resize(self):
        roll=self.roll
        project,end=roll.preview_project()
        self.assertEqual(end,3840)
        self.assertEqual([(n.start,n.pitch) for n in project.drum_hits()],[(240,36),(1980,38)])
        events=[]
        class Output:
            def send(self,*event):events.append(event)
            def close(self):pass
        roll.transport.router_opener=lambda _:Output()
        with patch.object(self.w.transport,'play') as global_play,patch.object(self.w.transport,'stop') as global_stop:
            self.cycle_action().trigger();self.assertTrue(roll.transport.playing);self.assertTrue(roll.transport.loop)
            self.assertIsNotNone(roll.preview_tick())
            roll.bpm.setValue(144)
            self.assertEqual(self.w.project.bpm,144)
            self.w.set_bpm(109);self.assertEqual(roll.bpm.value(),109)
            self.assertAlmostEqual(roll.transport.schedule_signature[1],60/109/960)
            self.edit_source(16,.25);self.assertEqual(roll.block().bars,16)
            project,end=roll.preview_project();self.assertEqual(end,16*3840*4)
            self.assertEqual(project.drum_hits()[0].start,480*4)
            self.assertEqual(roll.transport.requested_bounds,(True,0,end))
            self.assertEqual(roll.grid.cycle,16*3840)
            def source():return {(h.start,h.pitch) for h in pattern_for_block(self.w.project,roll.block()).hits}
            self.edit_source(1);self.assertNotIn((3960,38),source())
            self.w.undo();self.assertIn((3960,38),source())
            roll.hide();self.assertFalse(roll.transport.playing);self.assertIsNone(roll.transport.synth)
            global_play.assert_not_called();global_stop.assert_not_called()

    def test_zoom_camera_and_middle_pan(self):
        grid=self.grid;main=self.w.main_roll
        grid.scroll_project(3840)
        x=grid.gutter_width+190;t=grid.project_tick(x);zoom=main.zoom
        grid.zoom_at(1.2,x)
        self.assertGreater(main.zoom,zoom);self.assertAlmostEqual(grid.project_tick(x),t,delta=12)
        before=grid.horizontalScrollBar().value();start=QPoint(x,70);end=start+QPoint(85,25)
        middle=Qt.MouseButton.MiddleButton
        QTest.mousePress(grid.viewport(),middle,pos=start);QTest.mouseMove(grid.viewport(),end)
        QTest.mouseRelease(grid.viewport(),middle,pos=end)
        self.assertEqual(grid.horizontalScrollBar().value(),before-85)
        self.assertEqual(main.horizontalScrollBar().value(),before-85)

    def test_project_transport_and_frame_match_other_rolls(self):
        from unittest.mock import Mock
        from lingfeng.ui.panes import FloatingPane, PaneTitleBar, RollTransport
        roll=self.roll
        self.assertIsInstance(roll,FloatingPane)
        self.assertIsInstance(roll.title_bar,PaneTitleBar)
        self.assertTrue(roll.title_bar.isVisible())
        self.assertTrue(roll.title_bar.dock.isHidden())
        self.assertTrue(roll.windowFlags() & Qt.WindowType.FramelessWindowHint)
        controls=roll.transport_controls
        self.assertIsInstance(controls,RollTransport)
        self.w.transport.router_opener=lambda settings:Mock()
        self.w.set_loop_range((3840,7680))
        self.assertTrue(controls.loop.isChecked())
        self.w.seek(4320)
        controls.play.click()
        self.assertTrue(self.w.transport.playing)
        self.assertFalse(roll.transport.playing)
        self.assertEqual(self.w.transport.start_tick,4320)
        self.assertEqual((self.w.transport.loop_start,self.w.transport.end_tick),(3840,7680))
        self.assertEqual((self.w.play_button.kind,controls.play.kind),('pause','pause'))
        self.w.show_cursor(4870)
        self.assertEqual(roll.preview_tick(),4870)
        self.assertFalse(self.cycle_action().isEnabled())
        controls.follow.click()
        self.assertEqual(controls.follow.isChecked(),self.w.follow_playhead.isChecked())
        roll.title_bar.close_button.click()
        self.assertFalse(roll.isVisible())
        self.assertTrue(self.w.transport.playing)
        self.w.open_drum_roll(roll.block_id)
        self.assertTrue(controls.play.isEnabled())
        roll.grid.setFocus();APP.processEvents()
        QTest.keyClick(roll.grid.viewport(),Qt.Key.Key_Space)
        self.assertFalse(self.w.transport.playing)
        self.assertEqual(controls.play.kind,'play')
        controls.loop.click()
        self.assertFalse(self.w.loop.isChecked())

    def test_open_without_selected_block_keeps_project_controls_after_language_change(self):
        self.roll.close()
        self.w.drum_lane.selected=set()
        self.w.open_current_drum_roll()
        self.assertIsNone(self.roll.block())
        self.assertTrue(self.roll.play_button.isEnabled())
        self.assertTrue(self.roll.grid.isEnabled())
        self.assertFalse(self.w.drum_lane.selected)
        other='en' if self.w.language=='zh' else 'zh'
        self.addCleanup(i18n.set_language,self.w.language)
        self.w.change_language(other,persist=False)
        APP.processEvents()
        reopened=self.w.drum_window
        self.assertTrue(reopened.isVisible())
        self.assertIsNone(reopened.block())
        self.assertEqual(reopened.title_bar.caption.text(),i18n.tr('节奏卷帘'))

    def test_whole_source_loop_and_offbeat_edits_at_a_partial_block(self):
        roll,grid=self.roll,self.grid
        self.assertEqual(grid.origin,3840)
        self.assertEqual(grid.block_bounds,(4320,5280))
        self.assertEqual(grid.source_tick(4320),960)
        self.assertEqual(grid.source_tick(3840+1980),3960)
        roll.step.setCurrentIndex(roll.step.findData(480));roll.step.set_triplet(True)
        grid.scroll_project(3840)
        roll.select_cell((3840,36))
        QTest.keyClick(grid.viewport(),Qt.Key.Key_Right)
        self.assertEqual(roll.selection,(4160,36))
        QTest.keyClick(grid.viewport(),Qt.Key.Key_Insert)
        self.assertIn((4160,36),grid.hits)
        self.assertIn(4160,[n.start for n in self.w.project.drum_hits()])
        QTest.keyClick(grid.viewport(),Qt.Key.Key_Right)
        self.assertEqual(roll.selection,(4480,36))
        self.assertNotIn((4160,36),grid.hits)
        self.assertIn((4480,36),grid.hits)
        self.assertEqual(len(self.w.project.drum_blocks),2)
        preview,_=roll.preview_project()
        self.assertIn(640,[n.start for n in preview.drum_hits()])

    def test_parentless_editor_theme_and_live_shortcut_changes(self):
        roll=self.roll
        roll.grid.setFocus();roll.activateWindow();APP.processEvents()
        self.w.keybindings.update(toggle_tool='T',smart='F6',draw='F7')
        self.w.update_shortcuts()
        for key,tool in [(Qt.Key.Key_T,'draw'),(Qt.Key.Key_F6,'smart'),(Qt.Key.Key_F7,'draw')]:
            QTest.keyClick(roll.grid.viewport(),key);self.assertEqual(roll.tool.currentData(),tool)
        colors=[]
        for theme in ('light','dark','light'):
            self.w.set_theme(theme);APP.processEvents()
            colors.append((roll.grid.viewport().grab().toImage().pixelColor(3,3).lightness(),
                           roll.play_button.grab().toImage().pixelColor(5,5).lightness()))
        self.assertEqual(colors[0],colors[2])
        self.assertGreater(colors[0][0]-colors[1][0],80)
        self.assertGreater(colors[0][1]-colors[1][1],80)

    def test_localized_window_controls_and_stable_english_kit_names(self):
        original=self.w.language
        self.addCleanup(i18n.set_language,original)
        for language in ('zh','en','zh'):
            self.w.change_language(language,persist=False)
            APP.processEvents()
            roll=self.w.drum_window
            self.assertTrue(roll.isVisible())
            self.assertEqual(i18n.LANGUAGE,language)
            self.assertEqual(roll.windowTitle(),i18n.tr('节奏卷帘'))
            self.assertEqual(roll.title_bar.caption.text(),roll.windowTitle())
            self.assertEqual(roll.tool.currentText(),self.w.tool.currentText())
            self.assertEqual(self.w.tool.currentText(),'智能工具' if language=='zh' else 'Smart')
            self.assertEqual(roll.play_button.toolTip(),self.w.play_button.toolTip())
            self.assertIn('Snare',roll.kit.itemText(roll.kit.findData(38)))
            self.assertIn('Snare',roll.kit_label(38))
            quick=DrumBlockDialog(self.w.project,roll.block(),roll)
            self.assertEqual(quick.patterns.itemText(quick.patterns.findData('ssd_four_on_the_floor')),'Four on the Floor')
            self.assertEqual(quick.save_button.text(),i18n.tr('另存为鼓型…'))
            quick.deleteLater()

    def test_off_name_and_velocity_render_different_note_annotations(self):
        block=DrumBlock(0,3840,'',hits=[DrumHit(480,38,107,960)])
        self.w.replace_project(Project(drum_blocks=[block]))
        self.w.open_drum_roll(block.id)
        roll=self.w.drum_window;grid=roll.grid
        grid.ensure_project(480)
        grid.verticalScrollBar().setValue(roll.pitches.index(38)*grid.row_height)
        self.assertEqual(self.w.drum_note_label,'off')
        hit=grid.hits[480,38]
        rect=grid.hit_rect(hit).toAlignedRect()
        rect.setRight(grid.viewport().width()-1)
        images=[]
        for mode,expected in [('off',''),('name',roll.kit_name(38)),('velocity','107')]:
            self.w.drum_label_actions[mode].trigger();APP.processEvents()
            self.assertEqual(grid.hit_label(hit),expected)
            images.append(grid.viewport().grab(rect).toImage())
        self.assertNotEqual(images[0],images[1]);self.assertNotEqual(images[0],images[2])
        self.assertNotEqual(images[1],images[2])
        removed=i18n.tr('添加／删除鼓点')
        self.assertNotIn(removed,[b.text() for b in roll.edit_toolbar.findChildren(QPushButton)])
        menu=grid.hit_menu(grid.hit_rect(hit).center())
        self.assertNotIn(removed,[a.text() for a in menu.actions()])

    def test_output_failures_and_four_times_long_pattern(self):
        roll=self.roll
        self.edit_source(16,4)
        preview,end=roll.preview_project()
        self.assertEqual(end,16*3840//4)
        self.assertEqual([(n.start,n.duration) for n in preview.drum_hits()],[(120,30),(990,30)])
        with patch.object(roll.transport,'open',side_effect=RuntimeError('打开合成音源超时，请检查默认音频输出设备。')):
            self.cycle_action().trigger()
            self.assertFalse(roll.transport.playing)
            self.assertTrue(roll.error_label.isVisible())
            self.assertEqual(roll.error_label.text(),i18n.tr('打开合成音源超时，请检查默认音频输出设备。'))
            roll.audition_pitch(36);self.assertFalse(roll.timer.isActive())

    def test_velocity_stems_select_same_onset_and_commit_multiselect_once(self):
        roll,grid=self.roll,self.grid
        self.w.drum_velocity_visible=True;self.w.drum_show_pitch=False
        self.w.drum_note_label='name';roll.refresh_display()
        roll.change_hits(set(),[DrumHit(4320,36,103),DrumHit(4560,38,78)])
        h=grid.hits[4320,36]
        self.assertEqual(grid.hit_label(h),roll.kit_name(36))
        self.assertEqual(grid.row_label(36),roll.kit_name(36))
        self.w.drum_show_pitch=True;self.w.drum_note_label='velocity';roll.refresh_display()
        self.assertEqual(grid.hit_label(h),'103');self.assertIn('36 · C2',grid.row_label(36))
        roll.change_hits(set(),[DrumHit(4320,37,65)])
        grid.selected={(4320,37),(4560,38)}
        roll.select_cell((4320,37))
        grid.scroll_project(grid.origin)
        lane=roll.velocity_lane
        x=round(grid.project_x(4320))+4
        first=QPoint(x,round(lane.velocity_y(65)));last=QPoint(x,round(lane.velocity_y(91)))
        history=len(self.w.undo_history)
        QTest.mousePress(lane,LEFT,pos=first);QTest.mouseMove(lane,last)
        value=lane.preview_value
        self.assertIn(value,range(89,93));self.assertEqual(grid.hit_label(grid.hits[4560,38]),str(value))
        self.assertEqual(len(self.w.undo_history),history)
        QTest.mouseRelease(lane,LEFT,pos=last)
        self.assertEqual([grid.hits[k].velocity for k in [(4320,36),(4320,37),(4560,38)]],[103,value,value])
        self.assertEqual(len(self.w.undo_history),history+1)
        self.w.undo();self.assertEqual(grid.hits[4320,37].velocity,65)
        self.w.drum_velocity_visible=False;roll.refresh_display();self.assertTrue(lane.isHidden())

    def test_paused_dictionary_excluded_from_roll_and_quick_editor(self):
        from lingfeng.music.rhythm_dictionary import drum_entries
        from lingfeng.ui.drum_block_dialog import DrumBlockDialog
        roll=self.roll;entry=next(e for e in drum_entries() if tuple(e['meter'])==(4,4) and e['bars']>1)
        key=entry['id']
        quick=DrumBlockDialog(self.w.project,roll.block(),self.w)
        self.assertEqual(quick.patterns.findData(key),-1)
        self.assertGreaterEqual(quick.patterns.findData('ssd_money_beat'),0)
