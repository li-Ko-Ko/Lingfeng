import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from lingfeng.audio.midi import export_midi
from lingfeng.audio.midi_import import apply_midi, project_from_midi, read_midi
from lingfeng.music.drum_clipboard import DrumClipboard
from lingfeng.music.drums import pattern_for_block, patterns_for, recognize_pattern
from lingfeng.music.model import Context, DrumBlock, DrumHit, DrumPattern, Measure, PPQ, Project
from lingfeng.music.project_import import insert_project


BAR=4*PPQ
EIGHTH=PPQ//2


def song(count=4,signature=(4,4)):
    measures=[Measure(*signature) for _ in range(count)]
    return Project(measures=measures,contexts=[Context(0,sum(m.ticks for m in measures))])


def performance(project):
    return [(n.start,n.pitch,n.velocity,n.duration) for n in project.drum_hits()]


class DrumCycleTests(unittest.TestCase):
    def test_full_clave_timelines_partial_placements_and_supported_meters(self):
        strokes={
            'son_clave_32': (0,3,6,10,12),
            'son_clave_23': (2,4,8,11,14),
            'rumba_clave_32': (0,3,7,10,12),
            'rumba_clave_23': (2,4,8,11,15),
        }
        for signature in [(4,4),(2,2)]:
            for key,eighths in strokes.items():
                project=song(signature=signature)
                block=project.put_drum_block(DrumBlock(700,3*BAR,key))
                pattern=pattern_for_block(project,block)
                self.assertEqual(pattern.bars,2)
                self.assertEqual([(h.start,h.pitch) for h in pattern.hits],[(e*EIGHTH,75) for e in eighths])
                expected=[(base+e*EIGHTH,75) for base in (0,2*BAR) for e in eighths
                          if block.start<=base+e*EIGHTH<block.end]
                self.assertEqual([(h.start,h.pitch) for h in project.drum_hits()],expected)
                self.assertEqual(recognize_pattern(project,BAR,pattern.hits,bars=2),key)
                self.assertIsNone(recognize_pattern(project,0,pattern.hits,bars=1))
        for signature in [(3,4),(6,8),(7,8),(8,8)]:
            project=song(signature=signature)
            self.assertFalse(set(strokes)&{p.id for p in patterns_for(project,0)})
            with self.assertRaises(ValueError):project.put_drum_block(DrumBlock(0,1000,'son_clave_32'))

    def test_custom_sides_survive_clipboard_slice_save_and_mixed_meter_paste(self):
        source=song()
        pattern=DrumPattern('Two sides',4,4,[DrumHit(90,64),DrumHit(BAR+235,65)],bars=2)
        source.drum_patterns=[pattern]
        block=source.put_drum_block(DrumBlock(0,2*BAR,pattern.id))
        clip=DrumClipboard.capture(source,[block],[(0,BAR)])
        clip.paste(source,3*BAR,packed=True)
        self.assertEqual([(h.start,h.pitch) for h in source.drum_hits()],
                         [(90,64),(BAR+235,65),(3*BAR+90,64)])
        restored=Project.from_dict(source.to_dict())
        self.assertEqual(performance(restored),performance(source))
        self.assertEqual(restored.drum_patterns[0].bars,2)
        other=song(signature=(3,4))
        clip.paste(other,3*PPQ,packed=True)
        self.assertEqual(other.drum_blocks[0].bars,2)
        self.assertEqual([(n.start,n.pitch) for n in other.drum_hits()],[(3*PPQ+90,64),(6*PPQ+235,65)])
        other.validate()

    def test_shortening_or_lengthening_preserves_second_side_offsets(self):
        for target in [(3,4),(5,4)]:
            project=song()
            block=project.put_drum_block(DrumBlock(0,3*BAR,'son_clave_32'))
            hits=list(pattern_for_block(project,block).hits)
            hits.append(DrumHit(BAR+200,56,61,47))
            project.put_drum_block(replace(block,hits=hits,bars=2))
            project.change_meter(1,*target,allow_trim=True)
            project.validate()
            self.assertIn((BAR+200,56,61,47),performance(project))
            self.assertEqual([(h.start-BAR,h.pitch) for h in project.drum_hits()
                              if BAR<=h.start<project.starts[2]],[(200,56),(960,75),(1920,75)])
        project=song()
        project.put_drum_block(DrumBlock(0,3*BAR,'rumba_clave_32'))
        project.change_meter(1,3,4,allow_trim=True)
        project.validate()
        self.assertEqual([h.start-BAR for h in project.drum_hits() if BAR<=h.start<project.starts[2]],[960,1920])

    def test_midi_roundtrip_keeps_articulation_when_recognized_or_inserted_on_second_bar(self):
        source=song(2)
        block=source.put_drum_block(DrumBlock(0,2*BAR,'rumba_clave_32'))
        hits=[replace(h,velocity=61+i,duration=46+i) for i,h in enumerate(pattern_for_block(source,block).hits)]
        source.put_drum_block(replace(block,hits=hits,bars=2))
        expected=performance(source)
        with TemporaryDirectory() as folder:
            path=Path(folder)/'clave.mid'
            export_midi(source,path,'drums')
            data=read_midi(path)
        mapping=data.default_mapping()
        imported=project_from_midi(data,mapping)
        self.assertEqual([(b.pattern,b.bars) for b in imported.drum_blocks],[('rumba_clave_32',2)])
        self.assertEqual(performance(imported),expected)
        shifted=[(tick+BAR,p,v,d) for tick,p,v,d in expected]
        for overwrite in (True,False):
            destination=song()
            if overwrite:apply_midi(destination,data,mapping['drums'],'drums',BAR)
            else:insert_project(destination,1,imported)
            self.assertEqual(performance(destination),shifted)
            self.assertEqual(destination.drum_blocks[0].pattern,'rumba_clave_32')
            destination.validate()

    def test_project_insert_retains_custom_reference_and_existing_preset_with_name_collision(self):
        source=song(2)
        custom=DrumPattern('Two bars',4,4,[DrumHit(20,48,72),DrumHit(BAR+690,52,90)],id='study',bars=2)
        source.drum_patterns=[custom]
        source.put_drum_block(DrumBlock(0,2*BAR,custom.id))
        target=song()
        target.drum_patterns=[custom]
        target.put_drum_block(DrumBlock(0,BAR,'study'))
        insert_project(target,1,source)
        self.assertEqual(target.drum_patterns[0],custom)
        self.assertEqual(target.drum_blocks[0].pattern,target.drum_blocks[1].pattern)
        self.assertEqual([(h.start,h.pitch) for h in target.drum_hits()],[(20,48),(BAR+20,48),(2*BAR+690,52)])
        target.validate()
