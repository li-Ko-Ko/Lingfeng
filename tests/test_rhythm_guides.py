import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from lingfeng.music.model import DrumBlock, DrumHit, Project, PPQ
from lingfeng.platform.preferences import load_preferences
from lingfeng.ui.main_window import MainWindow
from lingfeng.ui.rhythm_guides import DEFAULT_COLOR, guide_preferences, index_guides


class RhythmGuideTests(unittest.TestCase):
    def test_menu_checkmark_changes_while_color_swatch_stays_visible(self):
        app=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,{
            'LINGFENG_USER_DATA':folder,'LINGFENG_SYNTH_CACHE':str(Path(folder)/'index.json')}):
            window=MainWindow(Project())
            try:
                menu=window.rhythm_guide_menu
                action=window.rhythm_guide_actions['snare']
                for theme in ('light','dark'):
                    window.set_theme(theme)
                    action.setChecked(True)
                    menu.popup(QPoint(50,50))
                    app.processEvents()
                    rect=menu.actionGeometry(action)
                    def capture():
                        menu.setActiveAction(None)
                        img=menu.grab().toImage()
                        y=rect.center().y()
                        icon={img.pixelColor(x,h).name() for x in range(rect.left(),rect.left()+23)
                              for h in range(y-6,y+7)}
                        return icon,img.pixelColor(rect.right()-13,y).name()
                    on,swatch=capture()
                    QTest.mouseClick(menu,Qt.MouseButton.LeftButton,pos=rect.center())
                    self.assertFalse(action.isChecked())
                    menu.popup(QPoint(50,50))
                    app.processEvents()
                    off,same_swatch=capture()
                    self.assertIn('#267765',on)
                    self.assertNotIn('#267765',off)
                    self.assertEqual(swatch,DEFAULT_COLOR)
                    self.assertEqual(same_swatch,swatch)
                    menu.hide()
            finally:
                window.set_theme('light')
                window.close()

    def test_partial_block_and_new_meter_use_actual_onsets(self):
        project=Project()
        project.change_meter(1, 6, 8)
        project.put_drum_block(DrumBlock(1, PPQ*4-1, hits=[
            DrumHit(0,36), DrumHit(PPQ,37), DrumHit(PPQ,40), DrumHit(2*PPQ,42)]))
        start=project.starts[1]
        project.put_drum_block(DrumBlock(start, PPQ*3, hits=[
            DrumHit(0,35), DrumHit(PPQ//2,38), DrumHit(PPQ//2+3,37)]))
        ticks,rows=index_guides(project)
        self.assertEqual(list(zip(ticks,rows)), [
            (PPQ,('beat',('gm40','sidestick'))), (2*PPQ,('beat',('gm42',))), (start,('bar',('gm35',))),
            (start+PPQ//2,('subdivision',('snare',))), (start+PPQ//2+3,('subdivision',('sidestick',)))])
        project.notation['beat_lines']='units'
        ticks,rows=index_guides(project)
        self.assertEqual(rows[ticks.index(start+PPQ//2)],('beat',('snare',)))

    def test_switches_survive_restart_and_preserve_project_and_piece_choices(self):
        app=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ,{
            'LINGFENG_USER_DATA':directory,'LINGFENG_SYNTH_CACHE':str(Path(directory)/'index.json')}):
            window=MainWindow(Project())
            try:
                before=window.project.to_dict()
                self.assertEqual(len({r['color'] for r in window.rhythm_guides['items']}),1)
                window.rhythm_guide_actions['snare'].setChecked(False)
                window.rhythm_guide_actions['enabled'].setChecked(False)
                self.assertFalse(window.rhythm_guide_actions['kick'].isEnabled())
                prefs=load_preferences(directory)['rhythm_guides']
                self.assertFalse(prefs['enabled'])
                self.assertEqual([(r['piece'],r['enabled'],r['color']) for r in prefs['items']],
                    [('snare',False,DEFAULT_COLOR),('kick',True,DEFAULT_COLOR),('sidestick',True,DEFAULT_COLOR)])
                self.assertEqual(window.project.to_dict(),before)
            finally:
                window.close()
            reopened=MainWindow(Project())
            try:
                project_snapshot=reopened.project.to_dict()
                self.assertEqual(reopened.rhythm_guides,prefs)
                reopened.rhythm_guide_actions['enabled'].setChecked(True)
                self.assertFalse(reopened.rhythm_guide_actions['snare'].isChecked())
                self.assertTrue(reopened.rhythm_guide_actions['kick'].isEnabled())
                from lingfeng.ui.guide_dialog import RhythmGuideDialog
                from PySide6.QtWidgets import QDialog
                settings={'enabled':True,'items':[dict(piece='gm42',enabled=True,color='#a052cc')]}
                with patch.object(RhythmGuideDialog,'exec',return_value=QDialog.DialogCode.Accepted), \
                     patch.object(RhythmGuideDialog,'value',return_value=settings):
                    reopened.edit_rhythm_guides()
                self.assertEqual(load_preferences(directory)['rhythm_guides'],settings)
                self.assertEqual(set(reopened.rhythm_guide_actions),{'gm42','enabled'})
                self.assertEqual(reopened.project.to_dict(),project_snapshot)
            finally:
                reopened.close()
        self.assertEqual(guide_preferences({'enabled':False,'items':[]}),{'enabled':False,'items':[]})
        self.assertFalse(guide_preferences({'kick':False})['items'][1]['enabled'])
