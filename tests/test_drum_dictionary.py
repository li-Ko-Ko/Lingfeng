import unittest

from lingfeng.music.drums import BUILTINS, pattern_groups, recognize_pattern
from lingfeng.music.model import Context, DrumBlock, DrumHit, DrumPattern, Measure, Project
from lingfeng.music.rhythm_dictionary import drum_entries


class DrumDictionaryTests(unittest.TestCase):
    def test_archived_data_is_available_but_excluded_from_pickers_and_recognition(self):
        entries=drum_entries()
        self.assertEqual(len(entries),151)
        self.assertEqual(len(BUILTINS),50)
        for entry in entries:
            m=Measure(*entry['meter'])
            p=Project(measures=[m],contexts=[Context(0,m.ticks)])
            visible={preset.id for _,row in pattern_groups(p,0,labels_only=True) for preset in row}
            self.assertNotIn(entry['id'],visible)
            hits=[DrumHit(*h) for h in entry['drums']]
            result=recognize_pattern(p,0,hits,bars=entry['bars'])
            self.assertTrue(result is None or result in BUILTINS)

    def test_read_saved_reference_as_explicit_performance(self):
        entry=next(e for e in drum_entries() if e['bars']>1)
        m=Measure(*entry['meter']);end=m.ticks*entry['bars']
        p=Project(measures=[m]*entry['bars'],contexts=[Context(0,end)],drum_blocks=[DrumBlock(0,end,entry['id'])])
        loaded=Project.from_dict(p.to_dict())
        block=loaded.drum_blocks[0]
        self.assertEqual(block.hits,[DrumHit(*h) for h in entry['drums']])
        self.assertEqual(block.bars,entry['bars'])
        self.assertTrue(loaded.drum_hits())
        self.assertEqual(Project.from_dict(loaded.to_dict()).to_dict(),loaded.to_dict())

    def test_user_owned_ids_and_edits_are_preserved(self):
        key=drum_entries()[0]['id']
        p=Project(drum_blocks=[DrumBlock(0,3840,key),DrumBlock(3840,3840,key,hits=[DrumHit(70,42)])],
                  drum_patterns=[DrumPattern('Existing user rhythm',4,4,[DrumHit(17,51)],id=key)])
        loaded=Project.from_dict(p.to_dict())
        self.assertEqual(loaded.to_dict(),p.to_dict())
        self.assertEqual([(n.start,n.pitch) for n in loaded.drum_hits()],[(17,51),(3910,42)])
