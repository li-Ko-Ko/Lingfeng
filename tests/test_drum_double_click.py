"""Drive native Qt mouse events in a child so an access violation fails one test."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import traceback
import unittest
from unittest.mock import patch


class DrumDoubleClickTests(unittest.TestCase):
    def test_drum_editor_mouse_interactions(self):
        with tempfile.TemporaryDirectory() as folder:
            env=dict(os.environ,QT_QPA_PLATFORM='offscreen',LINGFENG_USER_DATA=folder,
                     LINGFENG_SYNTH_CACHE=str(Path(folder)/'synth.json'))
            result=subprocess.run([sys.executable,'-X','faulthandler','-m','tests.test_drum_double_click'],
                                  cwd=Path(__file__).resolve().parents[1],env=env,
                                  capture_output=True,text=True,errors='replace',timeout=55)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def exercise_editor(self):
        from PySide6.QtCore import QPoint, Qt, QTimer
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        from lingfeng.music.model import DrumBlock, Project
        from lingfeng.ui.main_window import MainWindow

        callbacks=[]
        sys.excepthook=lambda *error:callbacks.append(''.join(traceback.format_exception(*error)))
        app=QApplication([])
        project=Project(drum_blocks=[DrumBlock(3840,3840,'rock')])
        w=MainWindow(project)
        w.resize(1220,780);w.show()
        w.timer.stop();w.autosave.stop()
        lane=w.drum_lane
        w.chord_lane.show_track(1)
        w.chord_lane.editor.zoom=60
        w.chord_lane.editor.update_ranges()
        w.chord_lane.editor.horizontalScrollBar().setValue(0)
        left=Qt.MouseButton.LeftButton
        app.processEvents()

        def double(widget,point):
            QTest.mouseClick(widget,left,pos=point)
            QTest.mouseDClick(widget,left,pos=point)
            QTest.mouseRelease(widget,left,pos=point)
            app.processEvents()

        def open_card(tick):
            pos=QPoint(round(w.chord_lane.x_at(tick)),lane.height()//2)
            block=lane.block_at(pos)
            QTimer.singleShot(0,lambda:QApplication.activeModalWidget().roll_button.click())
            double(lane,pos)
            self.assertTrue(w.drum_window.isVisible())
            self.assertEqual(w.drum_window.block_id,block.id)
            return w.drum_window

        def toggle(roll,tick,pitch):
            grid=roll.grid
            point=QPoint(round(grid.source_x(tick))+2,round(grid.row_y(pitch)+grid.row_height/2))
            key=round(grid.origin+tick/grid.speed),pitch
            before=key in grid.hits
            history=len(w.undo_history)
            with patch.object(roll.transport,'audition'):
                double(grid.viewport(),point)
            self.assertEqual(len(w.undo_history),history+1)
            self.assertEqual(key in grid.hits,not before)

        with patch.object(w.transport,'audition'),patch.object(w.transport,'audition_drum_blocks'):
            roll=open_card(600)
            self.assertEqual(len(w.project.drum_blocks),1)
            toggle(roll,240,36)
            self.assertEqual(len(w.project.drum_blocks),2)
            w.undo();self.assertEqual(len(w.project.drum_blocks),1)
            w.redo();self.assertEqual(len(w.project.drum_blocks),2)
            roll.close();app.processEvents()
            self.assertIs(open_card(4400),roll)
            for _ in range(6):
                toggle(roll,0,36)
                toggle(roll,240,37)
            # Double-click the top track and pick a preset through the grouped popup.
            def choose_shuffle():
                dialog=app.activeModalWidget()
                try:
                    combo=dialog.patterns
                    QTest.mouseClick(combo,left,pos=QPoint(combo.width()-10,combo.height()//2))
                    menu=combo.pattern_menu
                    self.assertTrue(menu.isVisible())
                    family=next(f for f in menu.groups if any(a.data()=='ssd_shuffle' for a in f.actions()))
                    option=next(a for a in family.actions() if a.data()=='ssd_shuffle')
                    QTest.mouseMove(menu,menu.actionGeometry(family.menuAction()).center())
                    QTest.qWait(400)
                    if not family.isVisible():
                        QTest.mouseClick(menu,left,pos=menu.actionGeometry(family.menuAction()).center())
                    self.assertTrue(family.isVisible())
                    QTest.mouseClick(family,left,pos=family.actionGeometry(option).center())
                    dialog.accept()
                except Exception:
                    callbacks.append(traceback.format_exc())
                    dialog.reject()
            top=roll.arrangement.lane
            QTimer.singleShot(0,choose_shuffle)
            double(top,top.rect_for(roll.block()).center().toPoint())
            self.assertFalse(roll.block().pattern)
            self.assertEqual(roll.block().last_pattern_edit['pattern_id'],'ssd_shuffle')
            w.undo();self.assertIsNotNone(roll.block().hits)
            w.redo();self.assertEqual(roll.block().last_pattern_edit['pattern_id'],'ssd_shuffle')
            toggle(roll,0,36)
        w.dirty=False;w.close();app.processEvents()
        self.assertFalse(callbacks,'\n'.join(callbacks))


if __name__=='__main__':
    unittest.main(defaultTest='DrumDoubleClickTests.exercise_editor')
