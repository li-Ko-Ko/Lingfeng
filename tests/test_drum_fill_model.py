from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lingfeng.audio.midi import event_list, export_midi
from lingfeng.audio.midi_import import project_from_midi, read_midi
from lingfeng.music.bar_operations import delete_bars
from lingfeng.music.drum_clipboard import DrumClipboard
from lingfeng.music.drum_fills import fill_phrase
from lingfeng.music.drums import can_merge_block_fills, pattern_for_block, slice_drum_block, with_block_fill
from lingfeng.music.drum_edit import edit_drum_hits
from lingfeng.music.model import DrumBlock, DrumHit, Project

BAR = 3840
KEY = 'snare_four'


def notes(project):
    return [(n.start, n.pitch, n.velocity, n.duration) for n in project.drum_hits()]


def overlay_bar(original, bar, key, start, end):
    """Reference arrangement using a phrase placed on a complete 4/4 project bar."""
    origin = bar * BAR
    offset, phrase = fill_phrase(key, 4, 4)
    left, right = max(start, origin + offset), min(end, origin + BAR)
    if left >= right:
        return original
    result = [(t, p, v, min(d, left-t) if t < left else d)
              for t, p, v, d in original if not left <= t < right]
    result += [(origin+h.start, h.pitch, h.velocity, min(right-origin-h.start, h.duration))
               for h in phrase if left <= origin+h.start < right]
    return sorted(result)


class DrumFillModelTests(unittest.TestCase):
    def test_same_fill_replaces_prior_pattern_and_draw_then_restores_them_on_clear(self):
        start=2*BAR-960
        seen=[]
        for pattern in ('rock','ssd_disco_beat'):
            block=DrumBlock(0,2*BAR,pattern,local_hits=[DrumHit(start,38,29),
                            DrumHit(start+33,75,91),DrumHit(start-80,47,65,350)])
            project=Project(drum_blocks=[block])
            before=notes(project)
            project.drum_blocks=[with_block_fill(block,KEY)]
            tail=[h for h in notes(project) if h[0]>=start]
            seen.append(tail)
            self.assertEqual(tail[0][2],104)
            self.assertEqual(next(h[3] for h in notes(project) if h[:2]==(start-80,47)),80)
            project.drum_blocks=edit_drum_hits(project,set(),[DrumHit(start,38,66)],False)
            project=Project.from_dict(project.to_dict())
            self.assertEqual(next(h[2] for h in notes(project) if h[:2]==(start,38)),66)
            project.drum_blocks=[with_block_fill(project.drum_blocks[0],None)]
            self.assertEqual(notes(project),before)
            project.drum_blocks=[with_block_fill(project.drum_blocks[0],KEY)]
            self.assertEqual([h for h in notes(project) if h[0]>=start],tail)
        self.assertEqual(seen[0],seen[1])

    def test_only_final_bar_changes_with_nonstandard_rate_and_phase(self):
        block = DrumBlock(121, 4*BAR-121, 'rock', speed=.5, phase_offset=173)
        project = Project(drum_blocks=[block])
        original = notes(project)
        edited = project.put_drum_block(replace(block, fill=KEY))
        self.assertEqual(notes(project), overlay_bar(original, 3, KEY, block.start, block.end))
        self.assertEqual(pattern_for_block(project, edited).id, 'rock')
        project.put_drum_block(replace(edited, fill=None))
        self.assertEqual(notes(project), original)

    def test_partial_last_bar_always_crops_full_phrase_at_its_project_position(self):
        for start, end, key in ((0, BAR+960, KEY), (BAR+1000, BAR+2170, 'bar_tom_run'),
                                (BAR+2950, BAR+3601, KEY), (1200, BAR, KEY)):
            with self.subTest(start=start, end=end, key=key):
                block = DrumBlock(start, end-start, 'rock')
                project = Project(drum_blocks=[block])
                original = notes(project)
                project.put_drum_block(replace(block, fill=key))
                expected = overlay_bar(original, (end-1)//BAR, key, start, end)
                self.assertEqual(notes(project), expected)

    def test_fill_only_block_and_midi_preserve_events(self):
        left, end = BAR+2881, BAR+3601
        project = Project(drum_blocks=[DrumBlock(left, end-left, '', hits=[], fill=KEY)])
        self.assertEqual(notes(project), overlay_bar([], 1, KEY, left, end))
        actual = event_list(project, False, False)
        with TemporaryDirectory() as folder:
            song = Path(folder)/'fill.lfs'
            project.save(song)
            loaded = Project.load(song)
            self.assertEqual(loaded.drum_blocks[0].fill, KEY)
            self.assertEqual(event_list(loaded, False, False), actual)
            midi = Path(folder)/'fill.mid'
            export_midi(loaded, midi, 'drums')
            data = read_midi(midi)
            restored = project_from_midi(data, data.default_mapping(), import_meter=True)
        self.assertEqual(event_list(restored, False, False), actual)
        self.assertTrue(all(b.fill is None for b in restored.drum_blocks))

    def test_old_per_measure_files_preserve_rendering_and_split_only_after_filled_interior_bars(self):
        block = DrumBlock(121, 3*BAR+3023-121, 'son_clave_32', speed=.5, phase_offset=173)
        project = Project(drum_blocks=[block])
        for marked, ends in (({0:KEY, 2:'snare_to_toms', 3:'bar_tom_run'}, [BAR, 3*BAR, block.end]),
                             ({1:KEY}, [2*BAR, block.end]), ({3:KEY}, [block.end]), ({}, [block.end])):
            with self.subTest(marked=marked):
                expected = notes(project)
                for index, key in marked.items():
                    expected = overlay_bar(expected, index, key, block.start, block.end)
                payload = project.to_dict()
                payload['drum_blocks'][0]['fills'] = {str(i):key for i, key in marked.items()}
                loaded = Project.from_dict(payload)
                self.assertEqual([b.end for b in loaded.drum_blocks], ends)
                self.assertEqual(loaded.drum_blocks[0].id, block.id)
                self.assertEqual(notes(loaded), expected)
                self.assertEqual(Project.from_dict(payload).drum_blocks, loaded.drum_blocks)
                saved = loaded.to_dict()
                self.assertTrue(all('fills' not in b for b in saved['drum_blocks']))
                self.assertEqual(notes(Project.from_dict(saved)), expected)

    def test_rejects_invalid_legacy_and_current_modes(self):
        project = Project(drum_blocks=[DrumBlock(0, BAR)])
        for field, bad in [('fills', [KEY]), ('fills', {'0':'missing'}), ('fills', {'-1':KEY}),
                           ('fills', {'1':KEY}), ('fill', 'missing'), ('fill', 5)]:
            with self.subTest(field=field, value=bad):
                payload = project.to_dict()
                payload['drum_blocks'][0][field] = bad
                with self.assertRaises(ValueError):
                    Project.from_dict(payload)

    def test_slices_clipboard_overwrite_insert_delete_and_meter(self):
        p = Project()
        b = p.put_drum_block(DrumBlock(0, 5*BAR, 'rock', fill=KEY))
        for cut, left_fill in ((BAR+960,None), (4*BAR+480,None), (4*BAR+3240,KEY)):
            with self.subTest(cut=cut):
                a = slice_drum_block(p, b, b.start, cut)
                z = replace(slice_drum_block(p, b, cut, b.end), id='right')
                self.assertEqual((a.fill,z.fill), (left_fill,KEY))
                self.assertTrue(can_merge_block_fills(p, [a,z]))
                self.assertEqual(notes(Project(drum_blocks=[a,z])), notes(p))
        early = replace(slice_drum_block(p,b,0,BAR), fill='tom_answer')
        self.assertFalse(can_merge_block_fills(p, [early,slice_drum_block(p,b,BAR,b.end)]))
        for span, target_fill in (((BAR,4*BAR),None), ((2*BAR,5*BAR),KEY)):
            clip = DrumClipboard.capture(p, [b], [span])
            target = Project()
            clip.paste(target, 2*BAR, packed=True)
            self.assertEqual(target.drum_blocks[0].fill, target_fill)
        p.put_drum_block(DrumBlock(BAR, BAR, '', hits=[]))
        def filled():
            return [p.measure_at(block.end-1) for block in p.drum_blocks if block.fill]
        self.assertEqual(filled(), [4])
        p.insert_measure(2)
        self.assertEqual(filled(), [5])
        delete_bars(p, [1,2])
        self.assertEqual(filled(), [3])
        p.change_meter(3,3,4,allow_trim=True)
        self.assertEqual(filled(), [3])
        start = p.starts[3]
        tail, phrase = fill_phrase(KEY,3,4)
        self.assertEqual([(t,pitch) for t,pitch,_,_ in notes(p) if start+tail <= t < p.starts[4]],
                         [(start+h.start,h.pitch) for h in phrase])

    def test_sustain_clipped_at_start_of_fill(self):
        tail, _ = fill_phrase(KEY, 4, 4)
        p = Project(drum_blocks=[DrumBlock(0, BAR, hits=[DrumHit(tail-60,46,110,250)], fill=KEY)])
        self.assertEqual(p.drum_hits()[0].duration,60)
