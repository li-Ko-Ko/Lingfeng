import unittest

from lingfeng.audio.midi import event_list
from lingfeng.music.drums import BUILTINS, builtin_pattern, pattern_groups, patterns_for, recognize_pattern
from lingfeng.music.drum_styles import CLAVES, DRUM_METERS, GROUPS, LESSON_BEATS, REFERENCE_METERS, SOURCES, STYLES
from lingfeng.music.model import Chord, Context, DrumBlock, DrumHit, DrumPattern, Measure, Note, Project


def song(numerator,denominator):
    bar=Measure(numerator,denominator)
    return Project(measures=[bar],contexts=[Context(0,bar.ticks)])


class DrumStyleTests(unittest.TestCase):
    def test_all_new_styles_are_midi_safe_unique_and_recognizable_in_supported_meters(self):
        for numerator in range(1,17):
            for denominator in (2,4,8,16):
                project=song(numerator,denominator)
                presets=patterns_for(project,0)
                self.assertEqual({p.id for p in presets},{key for key,meters in DRUM_METERS.items()
                                                         if key in BUILTINS and (numerator,denominator) in meters})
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
        for key in ('rock','four_floor','shuffle','half_time'):
            project=song(6,8)
            project.drum_blocks=[DrumBlock(0,project.end,key)]
            data=project.to_dict()
            data.pop('drum_catalog_version')
            loaded=Project.from_dict(data)
            expected=[]
            for index in range(6):
                tick=index*480
                if index % {'four_floor':1,'half_time':4}.get(key,2)==0:
                    expected.append((tick,36,104,120))
                if (index%4==2 if key=='half_time' else index%2==1):
                    expected.append((tick,37 if key=='shuffle' else 38,98,120))
                expected.extend([(tick,42,78,80),(tick+(320 if key=='shuffle' else 240),42,62,80)])
            self.assertEqual([(h.start,h.pitch,h.velocity,h.duration) for h in loaded.drum_hits()],sorted(expected))
            self.assertEqual(Project.from_dict(loaded.to_dict()).drum_hits(),loaded.drum_hits())

    def test_provenance_and_compound_or_asymmetric_arrangements(self):
        self.assertEqual(set(LESSON_BEATS),set(BUILTINS))
        self.assertTrue(all(name and url.startswith('https://') for name,url in SOURCES.values()))
        self.assertTrue(all(REFERENCE_METERS[key] in meters for key,meters in DRUM_METERS.items()))
        self.assertTrue(all(DRUM_METERS[key]=={(4,4)} and SOURCES[key][0]=='Super Simple Drum'
                            for key in LESSON_BEATS))
        for groups,snare in [((2,3),960),((3,2),1440)]:
            project=song(5,8)
            project.measures[0].beat_groups=groups
            rock=builtin_pattern('rock',5,8,groups)
            self.assertEqual([h.start for h in rock.hits if h.pitch==38],[snare])
            self.assertIsNone(recognize_pattern(project,0,rock.hits,preferred='rock'))
            self.assertNotIn('ssd_money_beat',{p.id for p in patterns_for(project,0)})

    def test_fixed_source_becomes_explicit_hits_at_an_incompatible_meter_change(self):
        project=song(4,4)
        project.drum_blocks=[DrumBlock(0,project.end,'ssd_money_beat')]
        before=project.drum_hits()
        project.change_meter(0,3,4,allow_trim=True)
        self.assertIsNotNone(project.drum_blocks[0].hits)
        self.assertEqual([(h.start,h.pitch) for h in project.drum_hits()],
                         [(h.start,h.pitch) for h in before if h.start<project.end])

    def test_regrouping_changes_edit_boundaries_without_rearticulating_existing_midi(self):
        from lingfeng.music.meter import region_at
        measures=[Measure(5,8) for _ in range(3)]
        length=measures[0].ticks
        chord=Chord(0,3*length,notes=[Note(length-90,440,60)])
        sustained=DrumBlock(0,3*length,'custom',bars=3,hits=[DrumHit(length-90,49,90,440,across_bar=True)])
        project=Project(measures=measures,contexts=[Context(0,3*length)],chords=[chord],
                        notes=[Note(length-125,600,64)],drum_blocks=[sustained])
        before=event_list(project,True,True)
        project.set_markers([1],numerator=5,denominator=8,beat_groups=(3,2))
        self.assertEqual(region_at(project,0)[:2],(0,length))
        self.assertEqual(region_at(project,length)[:2],(length,2*length))
        self.assertEqual(project.put_drum_block(sustained).duration,3*length)
        self.assertEqual(event_list(project,True,True),before)
        # A live preset in the bar being regrouped keeps its old backbeat too.
        project.drum_blocks=[DrumBlock(length,length,'rock')]
        old=project.drum_hits()
        project.propagate_marker(0,'meter')
        self.assertEqual(project.drum_hits(),old)
        self.assertEqual(project.measures[1].beat_groups,())

    def test_compound_triplet_and_reggae_have_their_heard_backbeat(self):
        for numerator,denominator,backbeats in [(6,8,[1440]),(9,8,[1440]),(12,8,[1440,4320]),(3,4,[960])]:
            project=song(numerator,denominator)
            blues=builtin_pattern('slow_blues',numerator,denominator)
            self.assertEqual([h.start for h in blues.hits if h.pitch==38],backbeats)
            unit=480 if denominator==8 else 320
            self.assertEqual([h.start for h in blues.hits if h.pitch==51],list(range(0,project.end,unit)))
        project=song(4,4)
        drop=builtin_pattern('reggae_one_drop',4,4)
        self.assertEqual([(h.start,h.pitch) for h in drop.hits if h.pitch in (36,37)],[(1920,36),(1920,37)])

    def test_groups_include_each_style_once_and_custom_only_in_matching_meter(self):
        project=song(4,4)
        custom=DrumPattern('课后练习',4,4,[DrumHit(103,53)])
        project.drum_patterns=[custom,DrumPattern('三拍',3,4,[DrumHit(0,63)])]
        groups=pattern_groups(project,0)
        self.assertEqual([label for label,_ in groups],[*GROUPS,'工程鼓型'])
        choices=[p.id for _,rows in groups for p in rows]
        self.assertEqual(len(BUILTINS),13)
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
        bossa=builtin_pattern('bossa',4,4)
        project.put_drum_block(DrumBlock(1030,1350,'bossa'))
        attacks=[(t,p,v) for t,on,ch,p,v in event_list(project,False,False) if on and ch==9]
        self.assertEqual(attacks,[(h.start,h.pitch,h.velocity) for h in bossa.hits if 1030<=h.start<2380])
        self.assertEqual(Project.from_dict(project.to_dict()).drum_hits(),project.drum_hits())
