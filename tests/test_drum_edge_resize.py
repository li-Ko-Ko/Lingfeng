import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lingfeng.audio.midi import export_midi
from lingfeng.music.drum_clipboard import DrumClipboard
from lingfeng.music.drums import (DRUM_SPEEDS, fill_bounds, merge_drum_blocks, move_drum_block,
                                  render_hits, resize_drum_block, slice_drum_block, source_bounds,
                                  with_block_fill, with_block_pattern)
from lingfeng.music.model import DrumBlock, DrumHit, PPQ, Project
from tests.test_music import read_midi


BAR=4*PPQ


def played(project,*blocks):
    return [(n.start,n.pitch,n.velocity,n.duration) for n in render_hits(project,blocks or None)]


def clipped(events,left,right):
    return [(t,p,v,min(d,right-t)) for t,p,v,d in events if left<=t<right]


class DrumEdgeResizeTests(unittest.TestCase):
    def setUp(self):
        self.project=Project()
        self.block=DrumBlock(BAR+57,BAR*2-85,'son_clave_32',phase_offset=73,fill='snare_four',
                             local_hits=[DrumHit(55,61,89,511),DrumHit(BAR+3070,38,0,fill_override='snare_four'),
                                         DrumHit(BAR+3495,77,63,1040,fill_override='snare_four')])

    def test_either_edge_and_roundtrip_retain_every_original_attack_and_gate(self):
        p=self.project
        for speed in DRUM_SPEEDS:
            block=replace(self.block,speed=speed)
            before=played(p,block)
            for left,right in ((block.start-850,block.end),(block.start,block.end+BAR+850),
                               (0,5*BAR),(block.start+875,block.end-450),(block.start,block.end-1700)):
                with self.subTest(speed=speed,left=left,right=right):
                    resized=resize_drum_block(p,block,left,right)
                    self.assertEqual(played(p,resized),clipped(before,left,right))
                    self.assertEqual(resized.pattern,block.pattern)
                    self.assertEqual(resized.fill,block.fill)
                    stored=Project(drum_blocks=[resized])
                    loaded=Project.from_dict(json.loads(json.dumps(stored.to_dict())))
                    self.assertEqual(loaded.drum_blocks,[resized])
                    self.assertEqual(played(loaded),played(p,resized))
            self.assertIs(resize_drum_block(p,block,block.start,block.end),block)

    def test_shrink_then_extend_keeps_discarded_section_silent(self):
        p,b=self.project,self.block
        cut=resize_drum_block(p,b,b.start+450,b.end-PPQ)
        expanded=resize_drum_block(p,cut,b.start-PPQ,b.end+PPQ)
        self.assertEqual(played(p,expanded),played(p,cut))
        self.assertEqual(source_bounds(expanded),source_bounds(cut))

    def test_redeploying_source_or_just_the_ending(self):
        p,b=self.project,self.block
        grown=resize_drum_block(p,b,0,5*BAR)
        refilled=with_block_fill(grown,b.fill,reapply=True)
        self.assertEqual(source_bounds(refilled),(b.start,b.end))
        self.assertEqual(fill_bounds(p,refilled),(5*BAR-PPQ,5*BAR))
        self.assertFalse(any(b.end<=t<5*BAR-PPQ for t,*_ in played(p,refilled)))
        self.assertTrue(any(t>=5*BAR-PPQ for t,*_ in played(p,refilled)))
        deployed=with_block_pattern(grown,b.pattern)
        self.assertEqual(source_bounds(deployed),(0,5*BAR))
        self.assertTrue(any(t<b.start for t,*_ in played(p,deployed)))
        self.assertEqual(deployed.fill,b.fill)

    def test_translation_and_clipboard_keep_offbeat_source_fill_and_overrides(self):
        p=self.project
        for speed in DRUM_SPEEDS:
            b=replace(self.block,speed=speed)
            grown=resize_drum_block(p,b,b.start-700,b.end+1200)
            before=played(p,grown)
            for dest in (23,2*BAR+91):
                shift=dest-grown.start
                moved=move_drum_block(p,grown,dest)
                expected=[(t+shift,k,v,d) for t,k,v,d in before]
                self.assertEqual(played(p,moved),expected)
                p.drum_blocks=[grown]
                target=Project()
                DrumClipboard.capture(p,[grown]).paste(target,dest,packed=True)
                self.assertEqual(played(target),expected)
            a,z=grown.start+645,grown.end-800
            target=Project()
            DrumClipboard.capture(p,[grown],[(a,z)]).paste(target,3*BAR+333,packed=True)
            expected=[(t-a+3*BAR+333,k,v,d) for t,k,v,d in clipped(before,a,z)]
            self.assertEqual(played(target),expected)

    def test_merge_split_and_midi_share_performed_notes_including_silence(self):
        p,b=self.project,self.block
        grown=resize_drum_block(p,b,b.start-256,b.end+BAR)
        cut=b.end-400
        left=slice_drum_block(p,grown,grown.start,cut)
        right=replace(slice_drum_block(p,grown,cut,grown.end),id='right')
        merged=merge_drum_blocks(p,[left,right])
        self.assertEqual(played(p,merged),played(p,left,right))
        p.drum_blocks=[grown]
        notes=played(p)
        with TemporaryDirectory() as folder:
            path=Path(folder)/'performance.mid'
            export_midi(p,path,'drums')
            _,_,tracks=read_midi(path)
        self.assertEqual([(e[0],e[2][0],e[2][1]) for e in tracks[1] if e[1]==0x99],
                         [(t,k,v) for t,k,v,_ in notes])

    def test_invalid_stored_bounds_and_default_legacy_fields(self):
        p=self.project
        p.drum_blocks=[self.block]
        source=p.to_dict()
        self.assertFalse({'source_head','source_tail','fill_span','phase_shift'} & source['drum_blocks'][0].keys())
        for field,value in [('source_head',-1),('source_tail',2*BAR),('fill_span',[0,6,3]),('phase_shift',True)]:
            invalid=json.loads(json.dumps(source))
            invalid['drum_blocks'][0][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):
                Project.from_dict(invalid)
