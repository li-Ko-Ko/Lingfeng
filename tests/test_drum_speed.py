from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lingfeng.audio.midi import event_list, export_midi
from lingfeng.audio.midi_import import apply_midi, read_midi
from lingfeng.music.drum_clipboard import DrumClipboard
from lingfeng.music.drums import (DRUM_SPEEDS,cycle_base_tick,cycle_hit_in_block,pattern_for_block,
                                 phase_at_block,recognize_pattern,resize_cycle,slice_drum_block)
from lingfeng.music.model import DrumBlock, DrumHit, DrumPattern, Project
from lingfeng.music.project_import import insert_project
from tests.test_drum_cycles import BAR, performance, song


class DrumSpeedTests(unittest.TestCase):
    def test_three_bar_cycle_starts_at_containing_bar_and_remains_continuous_through_slices(self):
        hits=[DrumHit(37,35,96,93),DrumHit(BAR+150,38,72,170),DrumHit(2*BAR+225,46,90,131)]
        for speed in DRUM_SPEEDS:
            with self.subTest(speed=speed):
                project=song(16)
                block=project.put_drum_block(DrumBlock(BAR+17,9*BAR,hits=hits,bars=3,speed=speed))
                expected=[]
                for rep in range(24):
                    for h in hits:
                        source=rep*3*BAR+h.start
                        tick=BAR+int(source/speed)
                        if block.start<=tick<block.end:
                            release=min(BAR+int((source+h.duration)/speed),block.end)
                            expected.append((tick,h.pitch,h.velocity,release-tick))
                self.assertEqual(performance(project),expected)
                self.assertEqual([t for t,on,ch,p,v in event_list(project,False,False) if ch==9 and on],
                                 [row[0] for row in expected])
                pattern=pattern_for_block(project,block)
                self.assertEqual(cycle_base_tick(project,block,pattern),BAR)
                for source in hits:
                    self.assertEqual(cycle_hit_in_block(project,block,pattern,source.start),
                                     any(row[1]==source.pitch for row in expected))
                split=3*BAR
                project.put_drum_block(slice_drum_block(project,block,block.start,split))
                right=replace(slice_drum_block(project,block,split,block.end),id='right')
                self.assertEqual(phase_at_block(project,block,split),phase_at_block(project,right,split))
                project.put_drum_block(right)
                self.assertEqual(performance(project),expected)

    def test_resizing_to_sixteen_bars_and_empty_tail_roundtrip(self):
        original=DrumPattern('Last accent',4,4,[DrumHit(110,36)])
        extended=resize_cycle(original,16)
        extended.hits.append(DrumHit(15*BAR+312,75))
        project=song(16)
        project.drum_patterns=[extended]
        project.put_drum_block(DrumBlock(0,project.end,extended.id,speed=2))
        self.assertEqual([t for t,_,_,_ in performance(project)],
                         [55,(15*BAR+312)//2,8*BAR+55,(31*BAR+312)//2])
        loaded=Project.from_dict(project.to_dict())
        self.assertEqual(performance(loaded),performance(project))
        self.assertEqual(loaded.drum_patterns[0].bars,16)
        resized=resize_cycle(extended,7)
        self.assertEqual(resized.hits,original.hits)
        project.drum_patterns=[resized]
        self.assertEqual(recognize_pattern(project,0,resized.hits,bars=7),resized.id)
        self.assertIsNone(recognize_pattern(project,0,resized.hits,bars=1))
        for bars in (0,17,True):
            with self.assertRaises(ValueError):resize_cycle(original,bars)
        for speed in (0,1.5,True,float('nan')):
            with self.assertRaises(ValueError):project.put_drum_block(replace(loaded.drum_blocks[0],speed=speed))

    def test_clipboard_targets_absolute_phase_and_score_insert_preserves_performance(self):
        for speed in DRUM_SPEEDS:
            with self.subTest(speed=speed):
                original=song(4)
                preset=DrumPattern('Asymmetric',4,4,[DrumHit(1600,42,62,285),
                                   DrumHit(BAR+2640,49),DrumHit(2*BAR+3730,46,81,280)],bars=3)
                original.drum_patterns=[preset]
                b=original.put_drum_block(DrumBlock(0,4*BAR,preset.id,speed=speed))
                target=song(6)
                DrumClipboard.capture(original,[b]).paste(target,BAR,packed=True)
                control=song(6)
                control.drum_patterns=[preset]
                control.put_drum_block(replace(b,start=BAR))
                self.assertEqual(performance(target),performance(control))
                inserted=song(4)
                insert_project(inserted,1,original)
                self.assertEqual(inserted.drum_blocks[0].speed,speed)
                self.assertEqual(performance(inserted),[(t+BAR,p,v,d) for t,p,v,d in performance(original)])

    def test_midi_reimport_recognizes_long_saved_cycles_and_retains_fast_attacks(self):
        project=song(9)
        custom=DrumPattern('Three',4,4,[DrumHit(44,56),DrumHit(BAR+66,61),DrumHit(2*BAR+88,75)],bars=3)
        project.drum_patterns=[custom]
        block=project.put_drum_block(DrumBlock(0,3*BAR,custom.id))
        with TemporaryDirectory() as folder:
            path=Path(folder)/'groove.mid'
            for speed in (1,2):
                project.put_drum_block(replace(block,speed=speed))
                export_midi(project,path,'drums',start=0,end=3*BAR)
                midi=read_midi(path)
                target=song(9)
                target.drum_patterns=[custom]
                apply_midi(target,midi,midi.default_mapping()['drums'],'drums',3*BAR)
                self.assertEqual(performance(target),[(t+3*BAR,p,v,d) for t,p,v,d in performance(project)])
                if speed==1:self.assertEqual(target.drum_blocks[0].pattern,custom.id)

    def test_collapsed_midi_ticks_and_single_tick_audible_window(self):
        project=song()
        block=project.put_drum_block(DrumBlock(1,1,speed=4,hits=[
            DrumHit(4,36,60,7),DrumHit(5,36,100,12),DrumHit(9,37,81,8)]))
        pattern=pattern_for_block(project,block)
        self.assertTrue(cycle_hit_in_block(project,block,pattern,5))
        self.assertFalse(cycle_hit_in_block(project,block,pattern,9))
        self.assertEqual(performance(project),[(1,36,100,1)])

    def test_unmarked_legacy_project_migrates_once_and_new_blocks_start_on_the_first_side(self):
        project=song()
        block=project.put_drum_block(DrumBlock(BAR+120,2*BAR,'son_clave_32'))
        self.assertEqual([n.start-BAR for n in project.drum_hits()],[1440,2880,BAR+960,BAR+1920,2*BAR])
        legacy=project.to_dict()
        del legacy['drum_phase_version']
        old=Project.from_dict(legacy)
        self.assertEqual(old.drum_blocks[0].phase_offset,BAR)
        self.assertEqual([n.start-BAR for n in old.drum_hits()],[960,1920,BAR,BAR+1440,BAR+2880])
        self.assertEqual(performance(Project.from_dict(old.to_dict())),performance(old))

    def test_overwriting_a_long_cycle_and_copying_its_middle_preserves_the_surviving_slice(self):
        project=song(8)
        block=project.put_drum_block(DrumBlock(BAR,5*BAR,'son_clave_32',speed=.5))
        before=performance(project)
        clip=DrumClipboard.capture(project,[block],[(3*BAR,6*BAR)])
        project.put_drum_block(DrumBlock(2*BAR,BAR,'',hits=[]))
        self.assertEqual(performance(project),[r for r in before if not 2*BAR<=r[0]<3*BAR])
        target=song(8)
        clip.paste(target,0,packed=True)
        self.assertEqual(performance(target),[(t-3*BAR,p,v,d) for t,p,v,d in before if 3*BAR<=t<6*BAR])
