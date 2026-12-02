import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog

from lingfeng.music.drums import pattern_for_block, recognize_pattern, render_hits
from lingfeng.music.model import Context, DrumBlock, DrumHit, DrumPattern, Measure, Project
from lingfeng.ui.main_window import MainWindow
from lingfeng.platform.i18n import tr

APP=QApplication.instance() or QApplication([])
LEFT=Qt.MouseButton.LeftButton
CTRL=Qt.KeyboardModifier.ControlModifier
SHIFT=Qt.KeyboardModifier.ShiftModifier


class DrumEditorsTests(unittest.TestCase):
    def setUp(self):
        preferences=patch.object(MainWindow,'save_preferences')
        preferences.start();self.addCleanup(preferences.stop)
        self.w=MainWindow(Project())
        self.w.resize(1220,780);self.w.show();self.w.timer.stop();self.w.autosave.stop()
        self.lane=self.w.drum_lane
        self.w.chord_lane.show_track(1)
        self.w.chord_lane.editor.zoom=60
        self.w.chord_lane.editor.update_ranges()
        self.w.chord_lane.editor.horizontalScrollBar().setValue(0)
        APP.processEvents()
        self.audition=patch.object(self.w.transport,'audition_drum_blocks').start()
        self.addCleanup(patch.stopall)

    def tearDown(self):
        self.w.dirty=False;self.w.close();self.w.deleteLater();APP.processEvents()

    def point(self,tick,y=None):
        return QPoint(round(self.w.chord_lane.x_at(tick)),self.lane.height()//2 if y is None else y)

    def click(self,tick,modifier=Qt.KeyboardModifier.NoModifier):
        QTest.mouseClick(self.lane,LEFT,modifier,self.point(tick))

    def smart_hit(self,roll,tick,pitch):
        grid=roll.grid
        grid.ensure_project(tick)
        grid.verticalScrollBar().setValue(roll.pitches.index(pitch)*grid.row_height)
        pos=QPoint(round(grid.project_x(tick))+1,grid.row_y(pitch)+grid.row_height//2)
        QTest.mouseDClick(grid.viewport(),LEFT,pos=pos)

    def assert_applied_pattern(self,block,key):
        self.assertFalse(block.pattern)
        self.assertEqual(block.last_pattern_edit['pattern_id'],key)
        reference=DrumBlock(block.start,block.duration,key,speed=block.speed)
        def notes(b):
            return [(n.start,n.duration,n.pitch,n.velocity) for n in render_hits(self.w.project,[b])]
        self.assertTrue(block.local_hits)
        self.assertEqual(notes(block),notes(reference))

    def test_shared_tabs_single_multi_range_marquee_and_resize_grip(self):
        lane=self.lane
        lane.lane.set_chord_height(1)
        tabs=lane.lane.tabs
        self.assertEqual((tabs.y(), tabs.height()), (0,lane.lane.chord_height))
        grip=lane.lane.height_grip
        self.assertIs(lane.lane.childAt(grip.geometry().center()),grip)
        self.assertLess(tabs.tabRect(0).bottom(),tabs.tabRect(1).top())
        self.assertEqual(tabs.tabAt(QPoint(tabs.width()-2,tabs.tabRect(1).center().y())),1)
        self.assertGreaterEqual(lane.height(),tabs.sizeHint().height())
        QTest.mouseClick(tabs,LEFT,pos=tabs.tabRect(0).center())
        self.assertTrue(lane.isHidden())
        QTest.mouseClick(tabs,LEFT,pos=tabs.tabRect(1).center())
        self.assertFalse(lane.isHidden())
        ids=[lane.add(i*3840) for i in range(3)]
        lane.selected.clear()
        self.click(480);self.click(8100,CTRL);self.assertEqual(lane.selected,{ids[0],ids[2]})
        self.click(500);self.assertEqual(lane.selected,{ids[0]})
        self.click(500);self.assertEqual(lane.selected,set())
        self.click(8100,SHIFT);self.assertEqual(lane.selected,set(ids))
        QTest.qWait(APP.doubleClickInterval()+40)
        self.assertTrue(self.audition.called)
        QTest.mousePress(lane,LEFT,pos=self.point(8000,1))
        QTest.mouseMove(lane,self.point(470))
        QTest.mouseRelease(lane,LEFT,pos=self.point(470))
        self.assertEqual(lane.selected,set(ids))

    def test_non_grid_edges_return_to_origin_without_history_then_drag_move(self):
        w=self.w;lane=self.lane
        block=DrumBlock(127,1583)
        w.project.put_drum_block(block);w.refresh()
        for x in (lane.rect_for(block).left()+1,lane.rect_for(block).right()-1):
            origin=QPoint(round(x),lane.height()//2)
            QTest.mousePress(lane,LEFT,pos=origin);QTest.mouseMove(lane,origin+QPoint(59,0))
            QTest.mouseRelease(lane,LEFT,pos=origin)
            self.assertEqual(w.project.drum_blocks,[block]);self.assertFalse(w.undo_history)
        QTest.mousePress(lane,LEFT,pos=self.point(700))
        QTest.mouseMove(lane,self.point(1750))
        QTest.mouseRelease(lane,LEFT,pos=self.point(1750))
        self.assertGreater(w.project.drum_blocks[0].start,block.start)
        w.undo();self.assertEqual(w.project.drum_blocks,[block])

    def shrink_to_limit(self,lane,block,side,expected):
        rect=lane.rect_for(block)
        x=rect.left()+1 if side=='left' else rect.right()-1
        origin=QPoint(round(x),round(rect.center().y()))
        opposite=rect.right()+4 if side=='left' else rect.left()-4
        destination=QPoint(round(opposite),origin.y())
        before=len(self.w.undo_history)
        QTest.mousePress(lane,LEFT,pos=origin);QTest.mouseMove(lane,destination)
        trial,=lane.preview
        self.assertEqual(trial.duration,expected)
        self.assertEqual(trial.end if side=='left' else trial.start,block.end if side=='left' else block.start)
        QTest.mouseRelease(lane,LEFT,pos=destination)
        self.assertEqual(lane.block(block.id),trial)
        self.assertEqual(len(self.w.undo_history),before+int(trial!=block))
        if trial!=block:self.w.undo()

    def test_resize_uses_grid_in_each_editor_and_keeps_subgrid_legacy_block(self):
        w=self.w
        block=DrumBlock(961,2880,'rock')
        w.replace_project(Project(drum_blocks=[block]))
        self.lane.lane.editor.grid=960
        for side in ('left','right'):self.shrink_to_limit(self.lane,block,side,960)
        w.open_drum_roll(block.id);r=w.drum_window
        r.step.setCurrentIndex(r.step.findData(480));r.step.set_triplet(True)
        APP.processEvents()
        for side in ('left','right'):self.shrink_to_limit(r.arrangement.lane,block,side,320)
        r.hide()
        w.melody_window.setFloating(True)
        w.view_controls.panel_actions['drums'].setChecked(True)
        w.grid.setCurrentIndex(w.grid.findData(120))
        APP.processEvents()
        for side in ('left','right'):self.shrink_to_limit(w.roll.drum_lane,block,side,120)
        short=DrumBlock(1230,360,'rock')
        w.replace_project(Project(drum_blocks=[short]))
        w.grid.setCurrentIndex(w.grid.findData(960));APP.processEvents()
        for side in ('left','right'):self.shrink_to_limit(w.roll.drum_lane,short,side,360)

    def test_bar_grid_minimum_uses_local_meter_at_project_end(self):
        measures=[Measure(),Measure(3,8),Measure(3,8),Measure(3,8)]
        end=sum(bar.ticks for bar in measures)
        block=DrumBlock(measures[0].ticks,end-measures[0].ticks,'rock')
        self.w.replace_project(Project(measures=measures,contexts=[Context(0,end)],drum_blocks=[block]))
        self.w.open_drum_roll(block.id);r=self.w.drum_window
        r.step.setCurrentIndex(10)
        self.assertEqual(r.step.bars,2)
        APP.processEvents()
        for side in ('left','right'):
            self.shrink_to_limit(r.arrangement.lane,block,side,2*measures[1].ticks)

    def test_bisect_merge_copy_paste_delete_and_undo(self):
        lane=self.lane;w=self.w
        block_id=lane.add(0)
        w.seek(720)
        menu=lane.context_menu(self.point(960))
        actions={a.text().split('\t')[0]:a for a in menu.actions()}
        for label in ('拆分节奏块','在定位线处分割节奏块','修改力度'):
            self.assertNotIn(tr(label),actions)
        bisect=actions[tr('二等分节奏块')]
        self.assertEqual(bisect.property('shortcutCommand'),'split')
        bisect.trigger()
        halves=[(0,1920),(1920,1920)]
        self.assertEqual([(b.start,b.duration) for b in w.project.drum_blocks],halves)
        self.assertTrue(lane.can_merge());lane.merge()
        self.assertEqual(len(w.project.drum_blocks),1)
        self.assertEqual(w.project.drum_blocks[0].id,block_id)
        lane.setFocus();QTest.keyClick(lane,Qt.Key.Key_S,SHIFT)
        self.assertEqual([(b.start,b.duration) for b in w.project.drum_blocks],halves)
        lane.merge()
        lane.setFocus();QTest.keyClick(lane,Qt.Key.Key_C,CTRL)
        w.seek(3840);QTest.keyClick(lane,Qt.Key.Key_V,CTRL)
        self.assertEqual([b.start for b in w.project.drum_blocks],[0,3840])
        QTest.keyClick(lane,Qt.Key.Key_Delete)
        self.assertEqual([b.start for b in w.project.drum_blocks],[0])
        w.undo();self.assertEqual(len(w.project.drum_blocks),2)

    def test_dragging_either_edge_by_a_bar_exposes_silence_in_preview_and_after_release(self):
        from lingfeng.music.drums import render_hits

        w=self.w
        original=DrumBlock(3840,3840,'rock',speed=2,fill='snare_four',local_hits=[DrumHit(217,49,62)])
        w.replace_project(Project(drum_blocks=[original]))
        def performance(block):
            return [(n.start,n.duration,n.pitch,n.velocity) for n in render_hits(w.project,[block])]
        sounding=performance(original)
        self.assertIn((4057,120,49,62),sounding)
        for side in ('left','right'):
            with self.subTest(side=side):
                lane=self.lane
                rect=lane.rect_for(original)
                edge=round(rect.left()+1 if side=='left' else rect.right()-1)
                origin=QPoint(edge,lane.height()//2)
                width=round(lane.lane.x_at(3840)-lane.lane.x_at(0))
                destination=origin+QPoint(-width if side=='left' else width,0)
                expected=(0,7680) if side=='left' else (3840,11520)
                rows=lane.thumbnails().blocks[original.id].rows
                for release_at_origin in (True,False):
                    QTest.mousePress(lane,LEFT,pos=origin)
                    QTest.mouseMove(lane,destination)
                    self.assertEqual(len(lane.preview),1)
                    trial=lane.preview[0]
                    self.assertEqual((trial.start,trial.end),expected)
                    self.assertEqual(performance(trial),sounding)
                    self.assertEqual(lane.preview_data()[original.id].rows,rows)
                    self.assertEqual(w.project.drum_blocks,[original])
                    if release_at_origin:QTest.mouseMove(lane,origin)
                    QTest.mouseRelease(lane,LEFT,pos=origin if release_at_origin else destination)
                    if release_at_origin:
                        self.assertEqual(w.project.drum_blocks,[original])
                        self.assertFalse(w.undo_history)
                committed,=w.project.drum_blocks
                self.assertEqual(committed,trial)
                self.assertEqual(performance(committed),sounding)
                self.assertEqual(lane.thumbnails().blocks[original.id].rows,rows)
                w.undo()
                self.assertEqual(w.project.drum_blocks,[original])

    def test_distinct_one_and_two_bar_local_cycles_do_not_merge(self):
        w=self.w;lane=self.lane
        hits=[DrumHit(0,75)]
        one=DrumBlock(0,3840,hits=hits,bars=1)
        two=DrumBlock(3840,3840,hits=hits,bars=2)
        w.replace_project(Project(drum_blocks=[one,two]))
        lane.selected={one.id,two.id}
        self.assertFalse(lane.can_merge())
        lane.selected={two.id}
        lane.command('cut_selection')
        blank=lane.block(two.id)
        self.assertEqual((blank.hits,blank.bars),([],1))
        w.undo()
        lane.selected={two.id}
        lane.assign('rock')
        assigned=lane.block(two.id)
        self.assert_applied_pattern(assigned,'rock')
        lane.selected={one.id};lane.assign('shuffle')
        lane.selected={one.id,two.id}
        self.assertFalse(lane.can_merge())

    def test_drag_over_different_meter_to_another_matching_region_and_right_click_seam(self):
        w=self.w;lane=self.lane
        source=DrumBlock(240,960,'rock');neighbor=DrumBlock(1200,840,'shuffle')
        project=Project(drum_blocks=[source,neighbor])
        project.change_meter(1,3,4);w.replace_project(project)
        lane.selected={source.id,neighbor.id}
        menu=lane.context_menu(self.point(1200))
        self.assertEqual(lane.selected,{source.id,neighbor.id})
        labels=[a.text().split('\t')[0] for a in menu.actions()]
        self.assertLess(labels.index(tr('试听')),labels.index(tr('复制所选节奏块')))
        self.assertIn(tr('管理鼓型…'),labels)
        self.assertEqual([a.property('shortcutCommand') for a in menu.actions() if a.property('shortcutCommand') in ('copy_selection','cut_selection','paste_selection')],
                         ['copy_selection','cut_selection','paste_selection'])
        start=self.point(720)
        bad=self.point(3840+720)
        QTest.mousePress(lane,LEFT,pos=start);QTest.mouseMove(lane,bad)
        self.assertFalse(lane.preview)
        QTest.mouseRelease(lane,LEFT,pos=bad)
        self.assertEqual(w.project.drum_blocks,[source,neighbor])
        dest=self.point(6720+720)
        QTest.mousePress(lane,LEFT,pos=start);QTest.mouseMove(lane,dest);QTest.mouseRelease(lane,LEFT,pos=dest)
        self.assertEqual([(b.start,b.end) for b in w.project.drum_blocks],[(6960,7920),(7920,8760)])
        w.undo();self.assertEqual(w.project.drum_blocks,[source,neighbor])

    def test_grid_separate_page_edit_velocity_save_recognize_preset_and_undo(self):
        lane=self.lane;w=self.w
        QTimer.singleShot(0,lambda:APP.activeModalWidget().roll_button.click())
        QTest.mouseDClick(lane,LEFT,pos=self.point(100))
        roll=w.drum_window
        self.assertIsNotNone(roll);self.assertTrue(roll.isWindow());self.assertTrue(roll.isVisible())
        self.assertEqual(roll.grid.cycle,3840)
        self.assertLess(roll.pitches.index(38),roll.pitches.index(36))
        self.smart_hit(roll,240,36)
        roll.velocity.setValue(106)
        def hits():return pattern_for_block(w.project,w.project.drum_blocks[0]).hits
        self.assertIn((240,36,106),[(h.start,h.pitch,h.velocity) for h in hits()])
        top=roll.arrangement.lane
        with patch.object(QInputDialog,'getText',return_value=('Backbeat',True)):
            menu=top.context_menu(top.rect_for(roll.block()).center())
            next(a for a in menu.actions() if a.text()==tr('另存为鼓型…')).trigger()
        preset=w.project.drum_patterns[0]
        self.assertEqual(recognize_pattern(w.project,0,hits()),preset.id)
        top.assign(preset.id)
        top.assign('shuffle')
        self.assert_applied_pattern(w.project.drum_blocks[0],'shuffle')
        w.undo()
        self.assert_applied_pattern(w.project.drum_blocks[0],preset.id)
        self.assertEqual(roll.selection,(240,36))

    def test_second_bar_clave_can_be_edited_saved_and_reopened(self):
        block=DrumBlock(3840,7680,pattern='son_clave_32')
        self.w.replace_project(Project(drum_blocks=[block]))
        self.w.open_drum_roll(block.id)
        roll=self.w.drum_window
        APP.processEvents()
        self.assertEqual(roll.grid.cycle,7680)
        self.assertEqual(roll.grid.source_tick(3840),0)
        self.assertEqual(roll.grid.source_tick(7680),3840)
        self.assertEqual(roll.grid.hits[(block.start+4800,75)].velocity,96)
        self.smart_hit(roll,block.start+3840,36)
        edited=pattern_for_block(self.w.project,roll.block())
        self.assertEqual(edited.bars,2)
        self.assertIn((3840,36),[(h.start,h.pitch) for h in edited.hits])
        with patch.object(QInputDialog,'getText',return_value=('Clave + kick',True)):
            def save_from_quick_editor():
                dialog=APP.activeModalWidget()
                dialog.save_button.click()
                dialog.reject()
            QTimer.singleShot(0,save_from_quick_editor)
            self.w.edit_drum_block(block.id,roll.arrangement.lane)
        self.w.open_drum_roll(block.id)
        self.assertEqual(roll.grid.cycle,7680)
        from lingfeng.ui.drum_block_dialog import DrumBlockDialog
        quick=DrumBlockDialog(self.w.project,roll.block(),roll)
        self.assertGreaterEqual(quick.patterns.findText('Clave + kick'),0)
        roll.arrangement.lane.assign('dance_pop')
        self.assertEqual(roll.grid.cycle,3840)

    def test_percussion_guides_color_only_the_piano_roll_note_grid(self):
        w=self.w
        onset=1320
        project=Project(drum_blocks=[DrumBlock(480,2400,hits=[DrumHit(240,36),DrumHit(onset,37)])])
        w.replace_project(project)
        w.open_drum_roll(project.drum_blocks[0].id)
        w.open_harmony()
        w.change_rhythm_guide('enabled',True)
        ruler=w.drum_window.arrangement.ruler
        grid=w.drum_window.grid

        def sample(widget,x,top,bottom):
            image=widget.grab().toImage()
            self.assertTrue(1<=x<image.width()-1 and 0<=top<bottom<=image.height())
            return image.copy(round(x)-1,top,3,bottom-top)

        def compare(surfaces):
            def capture():
                APP.processEvents()
                return [sample(*surface) for _,surface,_ in surfaces]
            w.change_rhythm_guide('sidestick',True)
            visible=capture()
            w.change_rhythm_guide('sidestick',False)
            hidden=capture()
            for (name,_,should_change),on,off in zip(surfaces,visible,hidden):
                with self.subTest(surface=name):
                    self.assertEqual(on!=off,should_change)

        def note_grid(roll):
            return roll.viewport(),roll.x_at(onset),roll.ruler_height+3,roll.ruler_height+25

        melody=w.roll
        chord=w.harmony_window.roll
        melody.set_panel('velocity',True)
        chord.lane.set_velocity_visible(True)
        APP.processEvents()
        compare([
            ('melody grid',note_grid(melody),True),
            ('floating chord grid',note_grid(chord),True),
            ('floating ruler',(chord.viewport(),chord.x_at(onset),0,chord.timeline_height),False),
            ('chord cards',(chord.lane,chord.lane.x_at(onset),0,chord.lane.card_height()),False),
            ('melody velocity',(melody.velocity_lane,melody.x_at(onset),2,22),False),
            ('chord velocity',(chord.lane.velocity_lane,chord.lane.x_at(onset),2,22),False),
            ('drum cards',(self.lane,self.lane.lane.x_at(onset),0,self.lane.height()),False),
            ('main ruler',(w.timeline,w.timeline.x_at(onset),0,w.timeline.height()),False),
            ('drum ruler',(ruler,ruler.x_at(onset),0,ruler.height()),False),
            ('drum grid',(grid.viewport(),grid.project_x(onset),2,22),False),
        ])
        w.set_melody_floating(1,True)
        other=w.melody_roll_for(1,reveal=True)
        APP.processEvents()
        self.assertEqual(other.melody_track,1)
        compare([('floating second melody grid',note_grid(other),True)])
        w.switch_workspace('score')
        for role in ('melody','instrument','chords'):
            w.open_score_roll(role,0)
            roll=chord if role=='chords' else w.roll
            APP.processEvents()
            compare([('score editor '+role,note_grid(roll),True)])

    def test_right_marquee_and_project_replacement(self):
        w=self.w;lane=self.lane
        ids=[lane.add(i*3840) for i in range(2)]
        start=self.point(100);finish=self.point(4300)
        QTest.mousePress(lane,Qt.MouseButton.RightButton,pos=start)
        QTest.mouseMove(lane,finish);QTest.mouseRelease(lane,Qt.MouseButton.RightButton,pos=finish)
        self.assertEqual(lane.selected,set(ids))
        menu=APP.activePopupWidget();self.assertIsNotNone(menu);menu.close()
        w.open_drum_roll(ids[0]);w.replace_project(Project())
        self.assertFalse(w.drum_window.isVisible())
        self.assertFalse(lane.selected)

    def test_blank_arrangement_is_complete_and_editable_without_materializing_silence(self):
        w=self.w;lane=self.lane
        project=Project()
        project.change_meter(1,3,4)
        project.put_drum_block(DrumBlock(480,960,'rock'))
        w.replace_project(project)
        before=w.project.to_dict()
        rows=lane.arrangement()
        self.assertEqual([(b.start,b.end) for b in rows[:4]],[(0,480),(480,1440),(1440,3840),(3840,6720)])
        self.assertTrue(all(a.end==b.start for a,b in zip(rows,rows[1:])))
        self.assertEqual(rows[-1].end,w.project.end)
        self.click(1990)
        self.assertEqual(lane.selected,{rows[2].id})
        QTimer.singleShot(0,lambda:APP.activeModalWidget().roll_button.click())
        QTest.mouseDClick(lane,LEFT,pos=self.point(1990))
        self.assertEqual(w.drum_window.block_id,rows[2].id)
        self.assertEqual(w.project.to_dict(),before)
        self.assertFalse(w.dirty);self.assertFalse(w.undo_history)
        w.drum_window.hide()
        menu=lane.context_menu(self.point(1990))
        apply=next(a.menu() for a in menu.actions() if a.text()==tr('应用鼓型'))
        target=next(a for family in apply.actions() for a in family.menu().actions() if a.data()=='ssd_shuffle')
        target.trigger()
        placed=lane.block(rows[2].id)
        self.assertEqual((placed.start,placed.end),(1440,3840))
        self.assert_applied_pattern(placed,'ssd_shuffle')
        self.assertTrue(any(n.start>=1440 for n in w.project.drum_hits()))
        w.undo();self.assertEqual(w.project.to_dict(),before)
        self.assertEqual(lane.selected,{rows[2].id})

    def test_cut_keeps_silent_span_tab_reaches_next_blank_and_pattern_can_span_two_bars(self):
        w=self.w;lane=self.lane
        original=DrumBlock(960,4800,'shuffle')
        w.replace_project(Project(drum_blocks=[original]))
        self.click(1480)
        menu=lane.context_menu(self.point(1480))
        cut=next(a for a in menu.actions() if a.property('shortcutCommand')=='cut_selection')
        cut.trigger()
        self.assertEqual([(b.id,b.start,b.duration,b.pattern,b.hits) for b in w.project.drum_blocks],
                         [(original.id,960,4800,'',[])])
        self.assertFalse(w.project.drum_hits())
        self.assertTrue(lane.clipboard.entries)
        w.undo();self.assertEqual(w.project.drum_blocks,[original])
        lane.setFocus();QTest.keyClick(lane,Qt.Key.Key_Tab)
        self.assertEqual(lane.selected_blocks()[0].start,5760)
        QTest.keyClick(lane,Qt.Key.Key_Escape)
        self.assertFalse(lane.selected)
        menu=lane.context_menu(self.point(8000))
        insert=next(a.menu() for a in menu.actions() if a.text()==tr('插入'))
        lengths=next(a.menu() for a in insert.actions() if a.text()==tr('在此插入空白节奏块'))
        next(a for a in lengths.actions() if a.text()==tr('2 小节')).trigger()
        blank=lane.selected_blocks()[0]
        self.assertEqual((blank.duration,blank.pattern,blank.hits),(7680,'',[]))
        self.assertEqual(len(w.project.drum_blocks),2)

    def test_blank_selection_pattern_apply_clip_at_meter_and_undo(self):
        w=self.w;lane=self.lane
        project=Project();project.change_meter(2,3,4);w.replace_project(project)
        self.click(300);self.click(4000,SHIFT)
        self.assertEqual(len(lane.selected),2)
        menu=lane.context_menu(self.point(4000))
        choices=next(a.menu() for a in menu.actions() if a.text()==tr('应用鼓型'))
        next(a for family in choices.actions() for a in family.menu().actions() if a.data()=='ssd_money_beat').trigger()
        self.assertEqual([(b.start,b.duration) for b in w.project.drum_blocks],[(0,3840),(3840,3840)])
        for b in w.project.drum_blocks:self.assert_applied_pattern(b,'ssd_money_beat')
        w.undo();self.assertFalse(w.project.drum_blocks)
        self.click(8100,CTRL)
        menu=lane.context_menu(self.point(8100))
        choices=next(a.menu() for a in menu.actions() if a.text()==tr('应用鼓型'))
        self.assertFalse(choices.isEnabled())
        offered={a.data() for family in choices.actions() for a in family.menu().actions()}
        self.assertNotIn('rock',offered)
        self.assertNotIn('ssd_money_beat',offered)
        lane.add(6000,None,'bars:4')
        self.assertEqual(lane.selected_blocks()[0].end,7680)

    def test_copied_blank_measure_silences_destination_drum_span_without_adding_events(self):
        w=self.w
        src=Project(drum_blocks=[DrumBlock(3840,7680,'rock')])
        w.replace_project(src)
        w.roll.setFocus();w.roll.selection=[[0,3840]]
        w.copy_selection()
        w.roll.selection=[[3840,7680]];w.paste_selection()
        self.assertEqual([(b.start,b.end) for b in w.project.drum_blocks],[(7680,11520)])
        self.assertTrue(all(hit.start>=7680 for hit in w.project.drum_hits()))
        w.undo()
        self.assertEqual(w.project.drum_blocks,src.drum_blocks)

    def test_partial_range_clipboard_preserves_destination_gaps_and_cross_project_templates(self):
        w=self.w
        preset=DrumPattern('Verse',4,4,[DrumHit(0,36,100),DrumHit(960,37,73),DrumHit(3120,38,89)])
        src=Project(drum_patterns=[preset],drum_blocks=[DrumBlock(0,3840,preset.id)])
        w.replace_project(src)
        w.roll.setFocus();w.roll.selected_ids.clear();w.roll.edit_target='notes'
        w.roll.selection=[[480,1920],[2880,3360]]
        w.copy_selection()
        conflict=DrumPattern('Other song',4,4,[DrumHit(400,41)],id=preset.id)
        destination=DrumBlock(3840,3840,'',hits=[DrumHit(0,38),DrumHit(2000,46),DrumHit(2900,45)])
        w.replace_project(Project(drum_patterns=[conflict],drum_blocks=[destination]))
        w.roll.selection=[[3840,7680]];w.roll.setFocus()
        before=w.project.to_dict()
        w.paste_selection()
        placed=w.project.drum_blocks
        self.assertEqual([(b.start,b.duration) for b in placed],[(3840,1440),(5280,960),(6240,480),(6720,960)])
        self.assertEqual([p.name for p in w.project.drum_patterns],['Other song','Verse'])
        self.assertNotEqual(placed[0].pattern,conflict.id)
        self.assertEqual(placed[0].pattern,placed[2].pattern)
        self.assertEqual([(n.start,n.pitch,n.velocity) for n in w.project.drum_hits()],
                         [(4320,37,73),(5840,46,90),(6480,38,89),(6740,45,90)])
        self.assertEqual(self.lane.selected,{placed[0].id,placed[2].id})
        w.undo();self.assertEqual(w.project.to_dict(),before)


if __name__=='__main__':unittest.main()
