from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lingfeng.music.bar_operations import delete_bars, deletion_has_content
from lingfeng.music.drums import DrumBlock, DrumHit, DrumPattern, patterns_for, recognize_pattern
from lingfeng.music.model import Project, PPQ
from lingfeng.music.project_import import insert_project


class DrumPatternTests(unittest.TestCase):
    def test_partial_blocks_clip_full_bars_without_restarting_the_groove(self):
        project = Project()
        bar = 4 * PPQ
        project.put_drum_block(DrumBlock(0, 2*bar, 'shuffle'))
        full = project.drum_hits()
        start, end = PPQ+3, bar+PPQ+70
        original = project.drum_blocks[0]
        project.put_drum_block(replace(original, start=start, duration=end-start))
        self.assertEqual([(n.start, n.end, n.pitch) for n in project.drum_hits()],
                         [(n.start, min(end, n.end), n.pitch) for n in full if start <= n.start < end])
        self.assertTrue(any(n.pitch == 37 for n in full))
        self.assertEqual(project.drum_hits(), project.drum_hits())

    def test_overlay_splits_existing_block_and_stops_at_meter_change(self):
        project = Project()
        project.change_meter(2, 3, 4)
        boundary = project.starts[2]
        original = project.put_drum_block(DrumBlock(0, 2*boundary))
        self.assertEqual(original.end, boundary)
        project.put_drum_block(DrumBlock(PPQ, PPQ, 'shuffle'))
        self.assertEqual([(b.start, b.end, b.pattern) for b in project.drum_blocks],
                         [(0, PPQ, 'ssd_money_beat'), (PPQ, 2*PPQ, 'shuffle'), (2*PPQ, boundary, 'ssd_money_beat')])
        project.validate()

    def test_local_overrides_named_presets_and_legacy_project_roundtrip(self):
        project = Project()
        legacy = project.to_dict()
        for key in ('drum_patterns', 'drum_blocks'):
            del legacy[key]
        self.assertEqual(Project.from_dict(legacy).drum_hits(), [])
        project.drum_volume=63
        hits = [DrumHit(3, 35), DrumHit(960, 37, 103), DrumHit(1120, 40)]
        custom = DrumPattern('我的鼓型', 4, 4, hits)
        project.drum_patterns.append(custom)
        project.put_drum_block(DrumBlock(0, 3840, custom.id))
        project.put_drum_block(DrumBlock(3840, 3840, hits=[DrumHit(15, 44)]))
        with TemporaryDirectory() as directory:
            file = Path(directory)/'鼓组.lfs'
            project.save(file)
            restored = Project.load(file)
        self.assertEqual(restored.to_dict(), project.to_dict())
        self.assertEqual(restored.drum_volume, 63)
        self.assertEqual(restored.drum_hits(), project.drum_hits())
        self.assertEqual(recognize_pattern(restored, 0, [replace(h, velocity=52) for h in hits]), custom.id)
        self.assertIsNone(recognize_pattern(restored, 0, hits[:-1]))
        for preset in patterns_for(project, 0):
            self.assertEqual(recognize_pattern(project, 0, preset.hits), preset.id)

    def test_meter_edits_and_inserted_or_removed_bars_remap_custom_blocks(self):
        project = Project()
        hits = [DrumHit(0, 36), DrumHit(960, 37), DrumHit(3000, 38)]
        custom = DrumPattern('三鼓', 4, 4, hits)
        project.drum_patterns.append(custom)
        project.put_drum_block(DrumBlock(0, 3*3840, custom.id))
        snapshot = project.to_dict()
        with self.assertRaises(ValueError):
            project.change_meter(1, 3, 4)
        self.assertEqual(snapshot, project.to_dict())
        project.change_meter(1, 3, 4, allow_trim=True)
        self.assertEqual([(b.start,b.end) for b in project.drum_blocks], [(0,3840),(3840,6720),(6720,10560)])
        self.assertEqual([n.start for n in project.drum_hits()], [0,960,3000,3840,4800,6720,7680,9720])
        beats = [(n.start,n.pitch) for n in project.drum_hits()]
        project.insert_measure(1)
        self.assertEqual([(n.start,n.pitch) for n in project.drum_hits()],
                         [(t+(3840 if t>=3840 else 0),p) for t,p in beats])
        self.assertTrue(deletion_has_content(project, [2]))
        delete_bars(project, [1])
        self.assertEqual([(n.start,n.pitch) for n in project.drum_hits()], beats)
        self.assertEqual(Project.from_dict(snapshot).drum_hits()[-1].start, 10680)

    def test_equal_length_broadcast_keeps_one_block_across_matching_meters(self):
        project = Project()
        block = project.put_drum_block(DrumBlock(0, 3*3840,'rock'))
        project.set_markers([0,1,2],48,'Ionian',8,8)
        self.assertEqual(project.drum_blocks, [block])

    def test_project_insertion_handles_conflicting_custom_preset_ids(self):
        project, imported = Project(), Project()
        for p, pitch in [(project,36),(imported,37)]:
            p.drum_patterns.append(DrumPattern('节奏', 4, 4, [DrumHit(0,pitch)], id='preset'))
            p.put_drum_block(DrumBlock(0, 7680, 'preset'))
        insert_project(project, 1, imported)
        self.assertEqual([n.pitch for n in project.drum_hits()], [36,37,37,36])
        project.validate()

    def test_invalid_custom_data_cannot_be_saved(self):
        project = Project()
        for hits in ([DrumHit(0,-1)], [DrumHit(0,42,0)], [DrumHit(3840,38)],
                     [DrumHit(0,36),DrumHit(0,36)]):
            with self.subTest(hits=hits), self.assertRaises(ValueError):
                project.put_drum_block(DrumBlock(0, 3840, hits=hits))
        self.assertEqual(project.drum_blocks, [])
