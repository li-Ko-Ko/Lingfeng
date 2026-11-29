import os
import unittest
from dataclasses import replace
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QMessageBox

from lingfeng.music.cycles import cycle_summary
from lingfeng.music.drums import capture_drum_pattern, render_hits, reusable_pattern
from lingfeng.music.model import Context, DrumBlock, DrumHit, Measure, Project
from lingfeng.platform.i18n import tr
from lingfeng.ui.drum_block_dialog import DrumBlockDialog
from lingfeng.ui.main_window import MainWindow

APP=QApplication.instance() or QApplication([])
BAR=Measure().ticks


def performance(project):
    return [(note.start,note.pitch,note.velocity,note.duration) for note in project.drum_hits()]


class DrawnPatternTests(unittest.TestCase):
    def open_window(self,project,block_id=None):
        prefs=patch.object(MainWindow,'save_preferences')
        prefs.start()
        self.addCleanup(prefs.stop)
        w=MainWindow(project)
        w.timer.stop();w.autosave.stop()
        w.show()
        w.open_drum_roll(block_id or w.drum_lane.arrangement()[1].id)
        APP.processEvents()
        def close():
            w.dirty=False;w.close();w.deleteLater();APP.processEvents()
        self.addCleanup(close)
        return w,w.drum_window

    def test_draw_into_a_blank_bar_then_quick_edit_audition_and_save(self):
        w,roll=self.open_window(Project())
        roll.tool.setCurrentIndex(roll.tool.findData('draw'))
        roll.grid.scroll_project(BAR)
        roll.velocity.setValue(76)
        pos=QPoint(round(roll.grid.project_x(BAR+480))+1,roll.grid.row_y(38)+roll.grid.row_height//2)
        with patch.object(roll.transport,'audition'):
            QTest.mouseClick(roll.grid.viewport(),Qt.MouseButton.LeftButton,pos=pos)
        block=roll.block()
        before=performance(w.project)
        self.assertEqual(len(before),1)
        start,pitch,velocity,gate=before[0]
        self.assertEqual((start,pitch,velocity),(BAR+480,38,76))
        quick=DrumBlockDialog(w.project,block,w)
        self.assertEqual(quick.patterns.currentText(),tr('单次鼓点'))
        self.assertEqual(quick.value(),block)
        with patch.object(roll.transport,'play') as play:
            w.preview_drum_pattern_cycle(block.id)
        project=play.call_args.args[0]
        self.assertEqual(play.call_args.kwargs['end'],BAR)
        self.assertEqual(performance(project),[(480,38,76,gate)])
        with patch.object(QInputDialog,'getText',return_value=('Backbeat',True)):
            w.save_drum_pattern(block.id,roll.arrangement.lane)
        saved=w.project.drum_patterns[-1]
        self.assertEqual((saved.name,saved.bars,saved.hits),('Backbeat',1,[DrumHit(480,38,76,gate)]))
        self.assertEqual(roll.block(),block)
        self.assertEqual(performance(w.project),before)
        extended=replace(block,duration=2*BAR)
        self.assertEqual([n.start for n in render_hits(w.project,[extended])],[BAR+480])
        self.assertIn(saved.id,{p.id for p in w.project.drum_patterns})

    def test_partial_block_captures_performed_offsets_and_cross_bar_duration(self):
        project=Project()
        original=DrumBlock(BAR+480,2*BAR-480,'',hits=[],speed=2,phase_offset=900,
                           local_hits=[DrumHit(64,36,81,172),DrumHit(BAR-540,38,93,320)])
        project.put_drum_block(original)
        with self.assertRaisesRegex(ValueError,'小节线'):
            capture_drum_pattern(project,[original])
        capture=reusable_pattern(project,original)
        self.assertEqual(capture.bars,2)
        self.assertEqual(capture.hits,[DrumHit(544,36,81,172),DrumHit(BAR-60,38,93,320,across_bar=True)])
        project.drum_patterns.append(capture)
        project.drum_blocks=[DrumBlock(0,2*BAR,capture.id)]
        data=project.to_dict()
        first,second=data['drum_patterns'][0]['hits']
        self.assertNotIn('across_bar',first)
        self.assertTrue(second['across_bar'])
        restored=Project.from_dict(data)
        self.assertEqual(performance(restored),[(544,36,81,172),(BAR-60,38,93,320)])
        second.pop('across_bar')
        self.assertEqual(performance(Project.from_dict(data))[-1][-1],60)

    def test_long_one_time_performance_reports_limit_before_saving_or_auditioning(self):
        count=17
        block=DrumBlock(0,BAR*count,'',hits=[],local_hits=[DrumHit(240,38)])
        project=Project(measures=[Measure() for _ in range(count)],contexts=[Context(0,BAR*count)],drum_blocks=[block])
        w,roll=self.open_window(project,block.id)
        with patch.object(QInputDialog,'getText') as prompt,patch.object(roll.transport,'play') as play,patch.object(QMessageBox,'information') as info:
            w.save_drum_pattern(block.id,w.drum_lane)
            self.assertIn('16',info.call_args.args[2])
            w.preview_drum_pattern_cycle(block.id)
            self.assertTrue(roll.error_label.isVisible())
            self.assertIn('16',roll.error_label.text())
            prompt.assert_not_called()
            play.assert_not_called()
        self.assertFalse(w.project.drum_patterns)

    def test_complete_cycles_require_identical_entire_performance_and_preserve_the_tail(self):
        a=[DrumHit(120,36,61,180)]
        b=[DrumHit(120,36,60,180)]
        for pattern,expected in [([a,b,a,b],(2,2)),([a,b,a],(3,1)),([a,b,[]],(3,1)),
                                 ([a,[replace(a[0],duration=181)]],(2,1)),([a]*24,(1,24))]:
            with self.subTest(expected=expected):
                size=len(pattern)
                blocks=[DrumBlock(i*BAR,BAR,'',hits=hits) for i,hits in enumerate(pattern)]
                project=Project(measures=[Measure() for _ in blocks],contexts=[Context(0,BAR*size)],drum_blocks=blocks)
                saved,repeats=capture_drum_pattern(project,blocks)
                self.assertEqual((saved.bars,repeats),expected)
                before=performance(project)
                project.drum_patterns.append(saved)
                project.drum_blocks=[DrumBlock(0,size*BAR,saved.id)]
                self.assertEqual(performance(project),before)

    def test_baking_final_fill_mutes_and_rate_preserves_crossline_gates_after_reload(self):
        left=DrumBlock(BAR,BAR//2,'four_floor',speed=2,phase_offset=240,
                       local_hits=[DrumHit(0,36,0),DrumHit(81,49,55,137)])
        right=DrumBlock(left.end,2*BAR-BAR//2,'four_floor',speed=.5,fill='snare_four',
                        local_hits=[DrumHit(BAR//2-60,51,81,360)])
        project=Project(drum_blocks=[left,right])
        before=performance(project)
        captured,repeats=capture_drum_pattern(project,[right,left])
        self.assertEqual((captured.bars,repeats),(2,1))
        self.assertTrue(next(h for h in captured.hits if h.pitch==51).across_bar)
        self.assertIn(38,[h.pitch for h in captured.hits if h.start>=2*BAR-960])
        project.drum_patterns=[captured]
        project.drum_blocks=[DrumBlock(BAR,2*BAR,captured.id)]
        restored=Project.from_dict(project.to_dict())
        self.assertIsNone(restored.drum_blocks[0].fill)
        self.assertEqual(performance(restored),before)

    def test_both_track_menus_save_the_selection_without_applying_the_new_pattern(self):
        blocks=[DrumBlock(i*BAR,BAR,'rock') for i in range(2)]
        w,roll=self.open_window(Project(drum_blocks=blocks),blocks[0].id)
        w.chord_lane.show_track(1)
        before=performance(w.project)
        for lane in (w.drum_lane,roll.arrangement.lane):
            selected={b.id for b in blocks}
            lane.selected=set(selected)
            point=QPoint(round(lane.lane.x_at(480)),lane.height()//2)
            QTest.mouseClick(lane,Qt.MouseButton.RightButton,pos=point)
            menu=APP.activePopupWidget()
            self.assertIsInstance(menu,QMenu)
            save=next(a for a in menu.actions() if a.text()==tr('另存为鼓型…'))
            messages=[]
            def enter_name():
                dialog=APP.activeModalWidget()
                if isinstance(dialog,QInputDialog):
                    messages.append(dialog.labelText());dialog.setTextValue('Live kick');dialog.accept()
                elif dialog:dialog.reject()
            QTimer.singleShot(0,enter_name)
            QTest.mouseClick(menu,Qt.MouseButton.LeftButton,pos=menu.actionGeometry(save).center())
            self.assertIn(cycle_summary(1,2),messages[0])
            self.assertEqual(w.project.drum_patterns[-1].name,'Live kick')
            self.assertEqual(w.project.drum_blocks,blocks)
            self.assertEqual(performance(w.project),before)
            self.assertEqual(lane.selected,selected)
            w.undo()
            self.assertEqual(w.project.drum_patterns,[])
            self.assertEqual(lane.selected,selected)
            self.assertEqual(performance(w.project),before)

    def test_disjoint_partial_and_changed_meter_entries_explain_how_to_fix_selection(self):
        a=DrumBlock(0,BAR//2,'rock')
        b=DrumBlock(BAR,BAR,'rock')
        c=DrumBlock(2*BAR,BAR,'rock')
        w,_=self.open_window(Project(drum_blocks=[a,b,c]),a.id)
        w.project.change_meter(2,3,4,True)
        w.refresh()
        lane=w.drum_lane
        before=performance(w.project)
        with patch.object(QMessageBox,'information') as info,patch.object(QInputDialog,'getText') as prompt:
            for ids,words in [([a.id],'保存鼓型时，选区的起点和终点都须在小节线上。请补选相邻块，或将选区两端的块边缘拖到小节线。'),
                              ([a.id,c.id],'选中的节奏块必须连续。请用 Shift 连选相邻块，并选中要保留的空白块。'),
                              ([b.id,c.id],'一个鼓型只能使用一种拍号。请在拍号变化处分开选择并分别保存。')]:
                lane.selected=set(ids)
                w.save_drum_pattern(ids[0],lane)
                self.assertEqual(info.call_args.args[2],tr(words))
                self.assertEqual(lane.selected,set(ids))
                prompt.assert_not_called()
        self.assertFalse(w.project.drum_patterns)
        self.assertEqual(performance(w.project),before)

    def test_quick_editor_saves_project_performance_without_committing_pending_speed(self):
        block=DrumBlock(0,BAR,'rock')
        w,_=self.open_window(Project(drum_blocks=[block]),block.id)
        w.drum_lane.selected={block.id}
        before=performance(w.project);seen=[]
        def use_dialog():
            dialog=APP.activeModalWidget()
            dialog.speed.setCurrentIndex(dialog.speed.findData(2))
            for _ in range(2):
                QTest.mouseClick(dialog.save_button,Qt.MouseButton.LeftButton)
                seen.append((dialog.isVisible(),len(w.project.drum_patterns),w.project.drum_blocks[0].speed))
            dialog.reject()
        with patch.object(QInputDialog,'getText',side_effect=[('',False),('Groove',True)]) as prompt:
            QTimer.singleShot(0,use_dialog)
            w.edit_drum_block(block.id,w.drum_lane)
        self.assertEqual(seen,[(True,0,1),(True,1,1)])
        self.assertTrue(all(isinstance(c.args[0],DrumBlockDialog) for c in prompt.call_args_list))
        self.assertEqual(performance(w.project),before)
        self.assertEqual(len(w.undo_history),1)
