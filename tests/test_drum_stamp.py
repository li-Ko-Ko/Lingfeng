"""Applying a drum pattern writes the current block and keeps a separate quick-edit recipe."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication, QDialogButtonBox
from PySide6.QtCore import QTimer

from lingfeng.music.drum_clipboard import DrumClipboard
from lingfeng.music.drum_edit import edit_drum_hits
from lingfeng.music.drums import (apply_drum_pattern, builtin_pattern, last_applied_pattern,
                                 resize_drum_block, stamp_drum_pattern, with_block_fill)
from lingfeng.music.model import DrumBlock, DrumHit, DrumPattern, PPQ, Project
from lingfeng.music.project_import import insert_project
from lingfeng.ui.main_window import MainWindow

APP=QApplication.instance() or QApplication([])
BAR=4*PPQ


def accents():
    # Each bar has a distinct piece, offset, gate and velocity.
    return DrumPattern('Verse A B',4,4,[DrumHit(240,36,61,96),DrumHit(BAR+480,38,103,80)],
                       id='verse',bars=2)


def music(project):
    return [(h.start,h.pitch,h.velocity,h.duration) for h in project.drum_hits()]


def blank(duration,start=0):
    return DrumBlock(start,duration,'',hits=[])


class DrumStampTests(unittest.TestCase):
    def test_pattern_library_edits_deletion_and_save_leave_performance_and_last_recipe_intact(self):
        pattern=accents();p=Project(drum_patterns=[pattern])
        b=apply_drum_pattern(p,blank(3*BAR),pattern.id)
        p.put_drum_block(b)
        expected=[(240,36,61,96),(BAR+480,38,103,80),(2*BAR+240,36,61,96)]
        self.assertEqual(music(p),expected)
        self.assertEqual([(h.start,h.pitch,h.velocity,h.duration) for h in b.local_hits],expected)
        pattern.name='Different';pattern.hits[0].velocity=119
        for catalog in ([pattern],[]):
            p.drum_patterns=catalog
            self.assertEqual(music(p),expected)
            self.assertEqual(last_applied_pattern(p,b),accents())
        with TemporaryDirectory() as folder:
            f=Path(folder)/'verse.lfs';p.save(f)
            loaded=Project.load(f)
        self.assertEqual(music(loaded),expected)
        self.assertEqual(last_applied_pattern(loaded,loaded.drum_blocks[0]),accents())

    def test_second_bar_rotates_at_project_barline_then_actual_bounds_clip_at_each_speed(self):
        p=Project();pattern=accents()
        # The block begins in the fourth eighth of measure 2, not on the cycle origin.
        origin=BAR;start=origin+3*PPQ//2;end=4*BAR+200
        for speed in (.25,.5,1,2,4):
            with self.subTest(speed=speed):
                written=stamp_drum_pattern(p,blank(end-start,start),pattern,2,speed=speed)
                p.drum_blocks=[written];p.validate()
                expected=[]
                for cycle in range(9):
                    for offset,pitch,vel,length in [(480,38,103,80),(BAR+240,36,61,96)]:
                        tick=origin+int((cycle*2*BAR+offset)/speed)
                        if start<=tick<end:expected.append((tick,pitch,vel,min(int(length/speed),end-tick)))
                self.assertEqual(music(p),expected)
        for bad in (0,3,True):
            with self.assertRaises(ValueError):stamp_drum_pattern(p,blank(BAR),pattern,bad)

    def test_factory_disco_second_bar_and_fill_replace_written_end_then_restore(self):
        p=Project()
        source=builtin_pattern('ssd_disco_beat',4,4)
        self.assertEqual(source.bars,2)
        block=stamp_drum_pattern(p,blank(3*BAR),source,start_bar=2)
        p.put_drum_block(block)
        expected=sorted((i*BAR+h.start%BAR,h.pitch,h.velocity) for i in range(3) for h in source.hits
                        if h.start//BAR==(i+1)%2)
        self.assertEqual([(t,k,v) for t,k,v,d in music(p)],expected)
        before=music(p);last_beat=3*BAR-PPQ
        self.assertTrue(any(k!=38 and t>=last_beat for t,k,v,d in before))
        filled=with_block_fill(block,'snare_four',reapply=True);p.put_drum_block(filled)
        self.assertEqual([(t,k,v) for t,k,v,d in music(p) if t>=last_beat],
                         [(last_beat+i*PPQ//4,38,84 if i else 104) for i in range(4)])
        p.put_drum_block(with_block_fill(filled,None))
        self.assertEqual(music(p),before)

    def test_cross_project_clipboard_keeps_written_data_in_conflicting_preset_and_other_meter(self):
        src=Project(drum_patterns=[accents()])
        block=apply_drum_pattern(src,blank(2*BAR),'verse')
        src.put_drum_block(block)
        clip=DrumClipboard.capture(src,[block])
        collision=DrumPattern('Other',4,4,[DrumHit(100,42)],id='verse')
        for meter in ((4,4),(3,4)):
            with self.subTest(meter=meter):
                dest=Project(drum_patterns=[collision])
                if meter!=(4,4):dest.change_meter(1,*meter)
                tick=BAR+80
                ids=clip.paste(dest,tick,packed=True);dest.validate()
                self.assertEqual(len(ids),1);placed=dest.drum_blocks[0]
                self.assertEqual(music(dest),[(t+tick,k,v,min(d,placed.end-tick-t)) for t,k,v,d in music(src) if tick+t<placed.end])
                self.assertEqual(dest.drum_patterns,[collision])
                restored=last_applied_pattern(dest,placed)
                self.assertEqual(restored.name,accents().name)
                self.assertEqual((restored.numerator,restored.denominator),meter)
                if meter!=(4,4):
                    with self.assertRaises(ValueError):stamp_drum_pattern(dest,placed,accents())
        src.drum_patterns.clear()
        host=Project(drum_patterns=[collision]);offset=host.end
        insert_project(host,len(host.measures),src);host.validate()
        self.assertEqual(music(host),[(t+offset,k,v,d) for t,k,v,d in music(src)])
        self.assertEqual(last_applied_pattern(host,host.drum_blocks[0]),accents())

    def test_smart_repeats_written_cycle_only_while_draw_and_fill_area_are_local(self):
        p=Project()
        first=stamp_drum_pattern(p,blank(4*BAR),accents(),2)
        b=resize_drum_block(p,first,0,6*BAR);p.put_drum_block(b)
        p.drum_blocks=edit_drum_hits(p,set(),[DrumHit(480,38,31,42)],True)
        self.assertEqual([(t,v,d) for t,k,v,d in music(p) if k==38],[(480,31,42),(2*BAR+480,31,42)])
        p.drum_blocks=edit_drum_hits(p,set(),[DrumHit(2*BAR+480,38,90,20)],False)
        self.assertEqual([(t,v,d) for t,k,v,d in music(p) if k==38],[(480,31,42),(2*BAR+480,90,20)])
        p.drum_blocks=edit_drum_hits(p,set(),[DrumHit(4*BAR+480,41,70,80)],True)
        self.assertEqual([t for t,k,v,d in music(p) if k==41],[4*BAR+480])
        p.drum_blocks=[with_block_fill(p.drum_blocks[0],'snare_four',reapply=True)]
        first_fill=6*BAR-PPQ
        self.assertEqual([(t,k,v) for t,k,v,d in music(p) if t>=first_fill],
                         [(first_fill+i*PPQ//4,38,84 if i else 104) for i in range(4)])
        p.drum_blocks=edit_drum_hits(p,set(),[DrumHit(first_fill,38,44,15)],True)
        self.assertEqual([(t,v,d) for t,k,v,d in music(p) if v==44],[(first_fill,44,15)])
        p.validate()

    def test_reopen_quick_edit_reapplies_last_recipe_to_extended_block_and_undo_restores_silence(self):
        pattern=accents();p=Project(drum_patterns=[pattern]);block=blank(BAR)
        p.put_drum_block(block);w=MainWindow(p);w.show();w.timer.stop();w.autosave.stop();APP.processEvents()
        def close():
            w.dirty=False;w.close();w.deleteLater();APP.processEvents()
        self.addCleanup(close)
        def confirm(choose):
            def click():
                dialog=APP.activeModalWidget()
                if choose:
                    dialog.patterns.setCurrentIndex(dialog.patterns.findData(pattern.id));dialog.start_bar.setValue(2)
                seen.append((dialog.start_bar.value(),dialog.standard_length.text(),dialog.bars.value()))
                dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
            QTimer.singleShot(0,click);w.edit_drum_block(block.id)
        seen=[]
        with patch.object(w,'save_preferences'):
            confirm(True)
            self.assertEqual(music(w.project),[(480,38,103,80)])
            w.mutate('resize',lambda project:project.put_drum_block(resize_drum_block(project,project.drum_blocks[0],0,2*BAR)))
            self.assertEqual(music(w.project),[(480,38,103,80)])
            confirm(False)
            self.assertEqual(music(w.project),[(480,38,103,80),(BAR+240,36,61,96)])
            self.assertEqual(seen[0],seen[1]);self.assertEqual((seen[0][0],seen[0][2]),(2,2));self.assertIn('2',seen[0][1])
            w.undo()
            self.assertEqual(w.project.drum_blocks[0].duration,2*BAR);self.assertEqual(music(w.project),[(480,38,103,80)])
