import os
import unittest
from dataclasses import replace
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from lingfeng.music.drum_edit import edit_drum_hits, performed_hits
from lingfeng.music.drums import merged_local_hits, slice_drum_block
from lingfeng.music.model import DrumBlock, DrumHit, Project
from lingfeng.platform.i18n import tr
from lingfeng.ui.main_window import MainWindow


class DrumOccurrenceTests(unittest.TestCase):
    def test_occurrence_only_hits_follow_measure_and_block_clipboard_edits(self):
        from lingfeng.music.bar_operations import delete_bars
        from lingfeng.music.drum_clipboard import DrumClipboard
        project=Project(drum_blocks=[DrumBlock(240,4*3840-240,hits=[],pattern='')])
        onsets=(480,4200,7240,8600,14200)
        project.drum_blocks=edit_drum_hits(project,set(),[DrumHit(t,49) for t in onsets],False)
        project.insert_measure(1)
        self.assertEqual([n.start for n in project.drum_hits()],[480,8040,11080,12440,18040])
        delete_bars(project,[1])
        self.assertEqual([n.start for n in project.drum_hits()],list(onsets))
        project.change_meter(1,3,4,True)
        self.assertEqual([n.start for n in project.drum_hits()],[480,4200,7640,13240])
        source=project.drum_blocks[-1]
        clip=DrumClipboard.capture(project,[source],[(source.start+240,source.end)])
        copied=[n.start-source.start-240 for n in project.drum_hits() if source.start+240<=n.start<source.end]
        target=Project()
        clip.paste(target,3840,packed=True)
        self.assertEqual([n.start-3840 for n in target.drum_hits()],copied)

    def test_draw_over_fill_and_slow_smart_at_unrepresentable_tick(self):
        block=DrumBlock(0,5*3840,hits=[DrumHit(0,36)],speed=.25,fill='snare_four')
        project=Project(drum_blocks=[block])
        before=performed_hits(project)
        fill=next((t,p) for t,p in before if t>=5*3840-960 and p==38)
        block,=edit_drum_hits(project,{fill},[DrumHit(1,75,65)],False)
        project.drum_blocks=[block]
        self.assertEqual(set(performed_hits(project)),(set(before)-{fill})|{(1,75)})
        changed,=edit_drum_hits(project,set(),[DrumHit(1,75,101)],True)
        project.drum_blocks=[changed]
        after=performed_hits(Project.from_dict(project.to_dict()))
        self.assertEqual([after[t,75].velocity for t in (1,15361)],[101,101])
        self.assertNotIn(fill,after)
        left=slice_drum_block(project,changed,0,3840)
        right=replace(slice_drum_block(project,changed,3840,changed.end),id='right')
        self.assertEqual(performed_hits(project,[left,right]),after)
        self.assertEqual(merged_local_hits([left,right]),changed.local_hits)

    def test_smart_preserves_unmodified_compressed_gates_and_draw_siblings(self):
        block=DrumBlock(240,3*3840-240,hits=[DrumHit(481,36,88,241)],speed=2)
        project=Project(drum_blocks=[block])
        project.drum_blocks=edit_drum_hits(project,set(),[DrumHit(2160,36,60,121)],False)
        source=project.drum_blocks[0].hits
        changed,=edit_drum_hits(project,set(),[DrumHit(240,36,115,121)],True)
        self.assertEqual((changed.hits[0].start,changed.hits[0].duration),(source[0].start,source[0].duration))
        notes=performed_hits(project,[changed])
        self.assertEqual([notes[t,36].velocity for t in (240,2160,4080)],[115,60,115])


class DrumProjectEditorTests(unittest.TestCase):
    def setUp(self):
        self.app=QApplication.instance() or QApplication([])
        save=patch.object(MainWindow,'save_preferences');save.start();self.addCleanup(save.stop)
        project=Project(drum_blocks=[DrumBlock(0,3*3840,hits=[DrumHit(0,36,90,350)])])
        self.w=MainWindow(project);self.w.show();self.w.timer.stop();self.w.autosave.stop()
        self.w.open_drum_roll(None)
        self.roll=self.w.drum_window;self.grid=self.roll.grid
        self.roll.resize(1140,725);self.app.processEvents()
        audio=patch.object(self.roll,'audition_pitch');audio.start();self.addCleanup(audio.stop)
        self.addCleanup(self.close_editor)

    def close_editor(self):
        self.w.dirty=False;self.w.close();self.w.deleteLater();self.app.processEvents()

    def point(self,tick,pitch):
        if self.grid.row_y(pitch)+self.grid.row_height>self.grid.viewport().height():
            self.grid.verticalScrollBar().setValue(self.grid.pitches.index(pitch)*self.grid.row_height)
        self.grid.ensure_project(tick)
        return QPoint(round(self.grid.project_x(tick))+2,self.grid.row_y(pitch)+self.grid.row_height//2)

    def test_without_a_block_selection_smart_repeats_draw_edits_one_and_undo_keeps_window(self):
        left=Qt.MouseButton.LeftButton;grid=self.grid
        QTest.mouseDClick(grid.viewport(),left,pos=self.point(480,37))
        self.assertEqual([t for t,p in grid.hits if p==37],[480,4320,8160])
        self.roll.tool.setCurrentIndex(self.roll.tool.findData('draw'))
        QTest.mouseClick(grid.viewport(),left,pos=self.point(4320,37))
        self.assertEqual([t for t,p in grid.hits if p==37],[480,8160])
        QTest.mouseClick(grid.viewport(),left,pos=self.point(4*3840+240,38))
        self.assertIn((4*3840+240,38),grid.hits);self.assertIsNone(self.roll.block())
        self.assertEqual(len(self.w.project.drum_blocks),2)
        self.w.undo()
        self.assertNotIn((4*3840+240,38),grid.hits);self.assertTrue(self.roll.isVisible())
        self.assertIn(QApplication.focusWidget(),(grid,grid.viewport()))
        self.w.redo();self.assertIn((4*3840+240,38),grid.hits)

    def test_multiselect_across_bars_cut_paste_and_redo_use_absolute_positions(self):
        grid=self.grid
        self.roll.tool.setCurrentIndex(self.roll.tool.findData('draw'))
        ctrl=Qt.KeyboardModifier.ControlModifier;left=Qt.MouseButton.LeftButton
        QTest.mouseClick(grid.viewport(),left,ctrl,pos=self.point(0,36))
        QTest.mouseClick(grid.viewport(),left,ctrl,pos=self.point(3840,36))
        self.assertEqual(grid.selected,{(0,36),(3840,36)})
        history=len(self.w.undo_history)
        self.roll.velocity.setValue(44)
        self.assertEqual([grid.hits[t,36].velocity for t in (0,3840,7680)],[44,44,90])
        self.assertEqual(len(self.w.undo_history),history+1)
        QTest.mouseClick(grid.viewport(),Qt.MouseButton.RightButton,pos=self.point(3840,36))
        menu=grid.active_menu
        self.assertTrue(menu.isVisible());self.assertEqual(grid.selected,{(0,36),(3840,36)})
        move=next(a for a in menu.actions() if a.text()==tr('向右移动一个格点'))
        QTest.mouseClick(menu,Qt.MouseButton.LeftButton,pos=menu.actionGeometry(move).center())
        self.assertEqual(set(grid.hits),{(240,36),(4080,36),(7680,36)})
        self.w.undo();self.assertEqual(set(grid.hits),{(0,36),(3840,36),(7680,36)})
        self.w.redo();self.assertEqual(set(grid.hits),{(240,36),(4080,36),(7680,36)})
        self.assertEqual(grid.selected,{(240,36),(4080,36)})
        self.roll.velocity_lane.show();self.roll.velocity_lane.setFocus();self.app.processEvents()
        QTest.keyClick(self.roll.velocity_lane,Qt.Key.Key_X,Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(set(grid.hits),{(7680,36)})
        grid.paste_hits(3*3840)
        self.assertEqual(set(grid.hits),{(7680,36),(3*3840,36),(4*3840,36)})
        self.w.undo();self.assertEqual(set(grid.hits),{(7680,36)})

    def test_draw_in_partial_gap_preserves_neighbor_and_can_move_across_blocks(self):
        block=DrumBlock(1920,1920,'',hits=[],local_hits=[DrumHit(240,36)])
        self.w.replace_project(Project(drum_blocks=[block]))
        self.w.open_drum_roll(block.id)
        roll=self.w.drum_window
        roll.tool.setCurrentIndex(roll.tool.findData('draw'))
        QTest.mouseClick(roll.grid.viewport(),Qt.MouseButton.LeftButton,pos=self.point(960,38))
        gap,original=self.w.project.drum_blocks
        self.assertEqual((gap.start,gap.end),(0,1920))
        self.assertEqual(original,block)
        roll.change_hits({(2160,36)},[DrumHit(480,36),DrumHit(4080,38)])
        self.assertEqual(set(roll.grid.hits),{(960,38),(480,36),(4080,38)})
        self.w.undo()
        self.assertEqual(set(roll.grid.hits),{(960,38),(2160,36)})

    def test_smart_and_draw_write_one_time_hits_in_silent_extensions(self):
        from lingfeng.music.drums import resize_drum_block
        bar=3840
        original=DrumBlock(bar,bar,'rock',fill='snare_four')
        project=Project(drum_blocks=[original])
        expected=performed_hits(project)
        extended=resize_drum_block(project,original,0,bar*3)
        project.drum_blocks=[extended]
        self.w.replace_project(project)
        self.w.open_drum_roll(extended.id)
        roll=self.w.drum_window
        self.assertEqual(roll.grid.hits,expected)
        for tool,tick,pitch in [('smart',480,37),('draw',2*bar+480,46)]:
            roll.tool.setCurrentIndex(roll.tool.findData(tool))
            point=self.point(tick,pitch)
            click=QTest.mouseDClick if tool=='smart' else QTest.mouseClick
            click(roll.grid.viewport(),Qt.MouseButton.LeftButton,pos=point)
            self.assertIn((tick,pitch),roll.grid.hits)
            expected[tick,pitch]=roll.grid.hits[tick,pitch]
            self.assertEqual(roll.grid.hits,expected)
            self.assertIn((tick,expected[tick,pitch].velocity),
                          roll.arrangement.lane.thumbnails().blocks[extended.id].rows[pitch])
        self.assertEqual(roll.block().hits,original.hits)
        roll.tool.setCurrentIndex(roll.tool.findData('smart'))
        roll.change_hits({(480,37)},[DrumHit(480,37,35,110)])
        self.assertEqual(roll.grid.hits[480,37].velocity,35)
        self.assertEqual(roll.block().hits,original.hits)
        self.assertEqual([(h.start,h.fill_override) for h in roll.block().local_hits],[(480,None),(2*bar+480,None)])
        old_fill_tick=2*bar-480
        roll.change_hits(set(),[DrumHit(old_fill_tick,75,78)])
        self.assertEqual([(h.start,h.fill_override) for h in roll.block().local_hits if h.pitch==75],
                         [(old_fill_tick,'snare_four')])
        self.assertEqual([tick for tick,pitch in roll.grid.hits if pitch==75],[old_fill_tick])
        roll.change_hits({(480,37)},[])
        self.assertNotIn(37,roll.arrangement.lane.thumbnails().pitches)
        self.w.undo()
        self.assertIn((480,37),roll.grid.hits)
