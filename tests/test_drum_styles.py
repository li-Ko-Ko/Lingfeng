import unittest

from lingfeng.audio.midi import event_list
from lingfeng.music.drums import BUILTINS, pattern_groups, patterns_for, recognize_pattern
from lingfeng.music.drum_styles import CLAVES, GROUPS, LESSON_BEATS, STYLES
from lingfeng.music.model import Context, DrumBlock, DrumHit, DrumPattern, Measure, Project


def song(numerator,denominator):
    bar=Measure(numerator,denominator)
    return Project(measures=[bar],contexts=[Context(0,bar.ticks)])


class DrumStyleTests(unittest.TestCase):
    def test_all_new_styles_are_midi_safe_unique_and_recognizable_in_supported_meters(self):
        for numerator in range(1,17):
            for denominator in (2,4,8,16):
                project=song(numerator,denominator)
                presets=patterns_for(project,0)
                seen=set()
                for preset in presets:
                    with self.subTest(meter=(numerator,denominator),preset=preset.id):
                        fingerprint=tuple((h.start,h.pitch) for h in preset.hits)
                        self.assertTrue(fingerprint)
                        self.assertEqual(len(fingerprint),len(set(fingerprint)))
                        if preset.id in LESSON_BEATS:
                            self.assertEqual(recognize_pattern(project,0,preset.hits,preferred=preset.id),preset.id)
                        elif preset.id in STYLES or preset.id in CLAVES:
                            self.assertNotIn(fingerprint,seen)
                            self.assertEqual(recognize_pattern(project,0,preset.hits),preset.id)
                        seen.add(fingerprint)
                        self.assertTrue(all(35<=h.pitch<=81 and 1<=h.velocity<=127 and h.duration>0
                                            and 0<=h.start<h.start+h.duration<=project.end*preset.bars for h in preset.hits))

    def test_legacy_patterns_keep_their_events_even_in_compound_meter(self):
        project=song(6,8)
        legacy={p.id:p for p in patterns_for(project,0) if p.id not in STYLES}
        self.assertEqual(set(legacy),{'rock','four_floor','shuffle','half_time'})
        for key,preset in legacy.items():
            expected=[]
            for index in range(6):
                tick=index*480
                if index % {'four_floor':1,'half_time':4}.get(key,2)==0:
                    expected.append((tick,36,104,120))
                if (index%4==2 if key=='half_time' else index%2==1):
                    expected.append((tick,37 if key=='shuffle' else 38,98,120))
                expected.extend([(tick,42,78,80),(tick+(320 if key=='shuffle' else 240),42,62,80)])
            self.assertEqual([(h.start,h.pitch,h.velocity,h.duration) for h in preset.hits],sorted(expected))

    def test_compound_triplet_and_reggae_have_their_heard_backbeat(self):
        for numerator,denominator,backbeats in [(6,8,[1440]),(9,8,[1440]),(12,8,[1440,4320]),(3,4,[960])]:
            project=song(numerator,denominator)
            blues=next(p for p in patterns_for(project,0) if p.id=='slow_blues')
            self.assertEqual([h.start for h in blues.hits if h.pitch==38],backbeats)
            unit=480 if denominator==8 else 320
            self.assertEqual([h.start for h in blues.hits if h.pitch==51],list(range(0,project.end,unit)))
        project=song(4,4)
        drop=next(p for p in patterns_for(project,0) if p.id=='reggae_one_drop')
        self.assertEqual([(h.start,h.pitch) for h in drop.hits if h.pitch in (36,37)],[(1920,36),(1920,37)])

    def test_groups_include_each_style_once_and_custom_only_in_matching_meter(self):
        project=song(4,4)
        custom=DrumPattern('课后练习',4,4,[DrumHit(103,53)])
        project.drum_patterns=[custom,DrumPattern('三拍',3,4,[DrumHit(0,63)])]
        groups=pattern_groups(project,0)
        self.assertEqual([label for label,_ in groups],[*GROUPS,'工程鼓型'])
        choices=[p.id for _,rows in groups for p in rows]
        self.assertEqual(len(BUILTINS),50)
        self.assertCountEqual(choices,[*BUILTINS,custom.id])
        self.assertEqual(recognize_pattern(project,0,custom.hits),custom.id)

    def test_legacy_custom_preset_named_house_keeps_its_own_hits(self):
        project=song(4,4)
        project.drum_patterns=[DrumPattern('我的鼓型',4,4,[DrumHit(135,56,88)],id='house')]
        project.drum_blocks=[DrumBlock(0,3840,'house')]
        restored=Project.from_dict(project.to_dict())
        self.assertEqual(restored.drum_blocks[0].pattern,restored.drum_patterns[0].id)
        self.assertNotIn(restored.drum_patterns[0].id,BUILTINS)
        self.assertEqual([(h.start,h.pitch,h.velocity) for h in restored.drum_hits()],[(135,56,88)])
        self.assertEqual(Project.from_dict(restored.to_dict()).to_dict(),restored.to_dict())

    def test_midi_uses_original_bar_phase_when_style_block_begins_between_beats(self):
        project=song(4,4)
        bossa=next(p for p in patterns_for(project,0) if p.id=='bossa')
        project.put_drum_block(DrumBlock(1030,1350,'bossa'))
        attacks=[(t,p,v) for t,on,ch,p,v in event_list(project,False,False) if on and ch==9]
        self.assertEqual(attacks,[(h.start,h.pitch,h.velocity) for h in bossa.hits if 1030<=h.start<2380])
        self.assertEqual(Project.from_dict(project.to_dict()).drum_hits(),project.drum_hits())
