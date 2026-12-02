"""Independent chord/rhythm recognition switches and MIDI-neutral chord markers."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lingfeng.audio.midi import event_list
from lingfeng.music.model import Chord, Context, MODES, Note, Project, QUALITIES
from lingfeng.music.chord_operations import (
    can_apply_pattern, can_merge_chords, can_move_diatonic, change_chords,
    compact_chord_details, contextual_chord_name, merge_chords, move_chords, roman_label, split_at_position,
)
from lingfeng.music.meter import rescan_chord
from lingfeng.music.note_operations import resize_chord
from lingfeng.music.recognition import (
    candidate_label, chord_candidates, choose_chord_candidate, current_chord_candidate,
    recognize, set_marker, set_recognition_disabled, update_symbol,
)
from lingfeng.music.rhythm import ALTERNATING, Rhythm, analyze, analyze_performed, extend, regenerate


def events(chord):
    return [(n.id,n.event_id,n.start,n.duration,n.pitch,n.velocity) for n in chord.render_notes()]


class EnharmonicRecognitionTests(unittest.TestCase):
    def test_every_candidate_root_and_slash_bass_use_single_accidentals(self):
        from lingfeng.music.progressions import resolve
        from lingfeng.platform.chord_preferences import display_context
        project=Project()
        for tonic in range(48,60):
            for mode in MODES:
                context=Context(0,project.end,tonic,mode)
                project.contexts=[context]
                for root in range(12):
                    pitches=(48+root,52+root,43+root)
                    choices=[c for c in recognize(pitches,context=context) if c.root==root and c.quality=='']
                    self.assertTrue(choices)
                    for c in choices:
                        self.assertIn(c.root_accidental,(-1,0,1))
                        chord=Chord(0,960,c.root,c.quality,c.bass,root_accidental=c.root_accidental)
                        self.assertNotRegex(contextual_chord_name(project,chord),r'##|bb')
                        for reference in (context,display_context(context)):
                            roman=chord.roman(reference.tonic,mode=reference.mode)
                            self.assertNotRegex(roman,r'♯♯|♭♭')
                            actual=resolve(roman,reference.tonic)
                            self.assertEqual((actual.root%12,actual.bass),(root,c.bass))

    def test_old_multiple_accidentals_migrate_without_changing_pitches(self):
        project=Project(chords=[Chord(0,3840,50,'m')])
        payload=project.to_dict()
        payload['chords'][0].update(root_accidental=2,instrument_symbol_preference=[4,'',-2])
        restored=Project.from_dict(payload)
        chord=restored.chords[0]
        self.assertEqual((chord.name,chord.root_accidental,chord.instrument_symbol_preference),('Dm',0,(4,'',0)))
        self.assertEqual(events(chord),events(project.chords[0]))
        for value in (-2,2):
            chord.root_accidental=value
            with self.assertRaises(ValueError):restored.validate()

    def test_written_root_survives_round_trip_and_keeps_generated_pattern(self):
        chord=Chord(0,3840,58,pattern='quarters')
        project=Project(chords=[chord])
        project.set_context([(0,project.end)],tonic=53)
        choices=[c for c in chord_candidates(chord,project) if c.quality=='']
        self.assertEqual([candidate_label(project,chord,c) for c in choices],['IV · Bb','♯III · A#'])
        before=events(chord)
        choose_chord_candidate(project,chord,choices[1])
        self.assertIsNone(chord.notes)
        self.assertEqual(events(chord),before)
        restored=Project.from_dict(project.to_dict())
        saved=restored.chords[0]
        self.assertEqual(current_chord_candidate(restored,saved),choices[1])
        self.assertEqual((contextual_chord_name(restored,saved),saved.roman(53)),('A#','♯III'))
        self.assertEqual(chord_candidates(saved,restored)[0],choices[0])

    def test_diatonic_root_precedes_chromatic_bass_at_block_key(self):
        project=Project()
        second=project.starts[1]
        project.set_context([(second,project.end)],tonic=53)
        # Bb-Db-E-G, with Bb in the bass: Bb is chromatic in C and diatonic in F.
        for start,tonic_name in [(0,'E'),(second,'Bb')]:
            chord=Chord(start,960,notes=[Note(0,960,p) for p in (46,49,52,55,58)])
            rescan_chord(project,chord)
            self.assertEqual(contextual_chord_name(project,chord).split('dim')[0],tonic_name)

    def test_combined_source_keeps_adopted_spelling_separate_from_diatonic_order(self):
        chord=Chord(0,3840,notes=[Note(0,960,p) for p in (46,50,58)],include_instrument_in_recognition=True)
        project=Project(chords=[chord],instrument_notes=[Note(0,960,53)])
        project.set_context([(0,project.end)],tonic=53)
        project.rescan_instrument_recognition()
        choices=chord_candidates(chord,project)
        self.assertEqual(choices[0].name,'Bb')
        selected=next(c for c in choices if c.name=='A#')
        choose_chord_candidate(project,chord,selected)
        restored=Project.from_dict(project.to_dict())
        self.assertEqual(chord_candidates(restored.chords[0],restored)[0].name,'Bb')
        self.assertEqual(current_chord_candidate(restored,restored.chords[0]),selected)
        self.assertEqual(restored.chords[0].roman(53),'♯III')

    def test_key_edit_updates_automatic_analysis_and_respects_explicit_choice(self):
        project=Project()
        chord=Chord(0,960,notes=[Note(0,960,p) for p in (46,49,52,55,58)])
        project.chords=[chord]
        project.set_context([(0,project.end)],tonic=53)
        self.assertEqual(chord.root%12,10)
        before=project.to_dict()
        project.contexts[0].tonic=48
        project.rescan_changed_harmony(before)
        self.assertEqual(chord.root%12,4)
        selected=next(c for c in chord_candidates(chord,project) if c.name=='A#dim7')
        choose_chord_candidate(project,chord,selected)
        before=project.to_dict()
        project.set_context([(0,project.end)],tonic=53)
        project.rescan_changed_harmony(before)
        self.assertEqual(current_chord_candidate(project,chord),selected)


class RecognitionSwitchTests(unittest.TestCase):
    def project(self,**kwargs):
        project=Project();chord=Chord(0,3840,pattern='quarters',gate=.8,**kwargs)
        project.chords=[chord]
        return project,chord

    def test_disable_materializes_without_changing_performance_or_note_identity(self):
        project,chord=self.project()
        before=events(chord);midi=event_list(project)
        set_recognition_disabled(chord,True,project)
        self.assertEqual(events(chord),before)
        self.assertEqual(event_list(project),midi)
        self.assertTrue(chord.recognition_disabled)
        self.assertFalse(chord.recognized)
        self.assertFalse(chord.marked)
        self.assertFalse(chord.custom_rhythm)
        self.assertIsNotNone(chord.notes)
        self.assertEqual(chord.name,'未识别')
        self.assertEqual(chord.roman(48),'?')
        project.validate()

    def test_disabling_chord_recognition_blocks_every_pattern_rebuild_entry(self):
        project,chord=self.project()
        set_marker(chord,54,'aug',11)
        explicit=Rhythm('eighths',tuple(chord.pitches),.9)
        self.assertIsNone(analyze(chord,project))
        self.assertIsNone(analyze_performed(chord,project))
        self.assertIsNone(regenerate(chord,0,7680,project,explicit))
        self.assertIsNone(extend(chord,0,7680,explicit))
        before=copy.deepcopy(chord)
        update_symbol(chord,recognize([48,52,55]))
        self.assertEqual(chord,before)

    def test_rhythm_switch_does_not_disable_chord_recognition(self):
        project,chord=self.project()
        change_chords(project,{chord.id},'custom:1')
        self.assertTrue(chord.custom_rhythm)
        self.assertFalse(chord.recognition_disabled)
        self.assertIsNone(analyze(chord,project))
        for note in chord.notes:
            if note.pitch%12==4:note.pitch-=1
        rescan_chord(project,chord)
        self.assertTrue(chord.recognized)
        self.assertEqual(chord.name,'Cm')
        self.assertTrue(chord.custom_rhythm)

    def test_resume_removes_marker_and_uses_actual_midi_without_marker_preference(self):
        project,chord=self.project()
        chord.notes=[Note(0,3840,pitch,velocity=50+i) for i,pitch in enumerate((48,52,55,57))]
        before=events(chord)
        set_marker(chord,57,'m7',0)
        self.assertEqual(chord.name,'Am7/C')
        set_recognition_disabled(chord,False,project)
        self.assertFalse(chord.marked)
        self.assertFalse(chord.recognition_disabled)
        self.assertTrue(chord.recognized)
        self.assertEqual(chord.name,'C6/?')
        self.assertEqual(events(chord),before)
        self.assertEqual(analyze(chord,project).pattern,'block')

    def test_resume_retains_independent_rhythm_disable_preference(self):
        for rhythm_disabled in (False,True):
            with self.subTest(rhythm_disabled=rhythm_disabled):
                project,chord=self.project(custom_rhythm=rhythm_disabled)
                before=events(chord)
                set_recognition_disabled(chord,True,project)
                self.assertIsNone(analyze(chord,project))
                set_recognition_disabled(chord,False,project)
                self.assertEqual(chord.custom_rhythm,rhythm_disabled)
                self.assertEqual(analyze(chord,project) is None,rhythm_disabled)
                self.assertEqual(events(chord),before)

    def test_resume_on_an_already_enabled_generated_chord_keeps_its_actual_voicing(self):
        project,chord=self.project(root=57,quality='m7',bass=0)
        before=events(chord)
        set_recognition_disabled(chord,False,project)
        self.assertEqual(events(chord),before)
        self.assertEqual(chord.name,'C6')

    def test_disabled_rescan_never_calls_chord_or_rhythm_recognizers(self):
        project,chord=self.project()
        set_marker(chord,54,'aug',11)
        chord.notes[0].pitch=41
        before=copy.deepcopy(chord)
        with patch('lingfeng.music.recognition.recognize',side_effect=AssertionError('recognition disabled')):
            with patch('lingfeng.music.rhythm.analyze',side_effect=AssertionError('rhythm disabled')):
                self.assertIs(rescan_chord(project,chord),chord)
        self.assertEqual(chord,before)

    def test_batch_switches_preserve_independent_markers_and_clear_them_on_resume(self):
        project,chord=self.project()
        other=Chord(3840,3840,50,'m',custom_rhythm=True)
        project.chords.append(other)
        before=event_list(project)
        set_marker(chord,54,'aug',11)
        change_chords(project,{chord.id,other.id},'recognition:1')
        self.assertTrue(chord.marked)
        self.assertTrue(all(c.recognition_disabled for c in project.chords))
        change_chords(project,{chord.id,other.id},'recognition:0')
        self.assertTrue(all(not c.recognition_disabled and not c.marked for c in project.chords))
        self.assertFalse(chord.custom_rhythm)
        self.assertTrue(other.custom_rhythm)
        self.assertEqual(event_list(project),before)


class ChordMarkerTests(unittest.TestCase):
    project=RecognitionSwitchTests.project

    def test_marker_changes_only_display_fields_for_generated_chords(self):
        project,chord=self.project(velocity=83)
        before=events(chord);midi=event_list(project)
        set_marker(chord,54,'aug',11)
        self.assertEqual(events(chord),before)
        self.assertEqual(event_list(project),midi)
        self.assertEqual(chord.name,'F#aug/B')
        self.assertEqual(chord.roman(48),'♯IV+/7')
        self.assertEqual(contextual_chord_name(project,chord),'F#aug/B')
        self.assertEqual(roman_label(project,chord),'♯IV+/7')
        self.assertTrue(chord.marked and chord.recognition_disabled and chord.recognized)
        project.validate()

    def test_explicit_notes_and_shared_event_identities_are_preserved_exactly(self):
        project,chord=self.project()
        chord.notes=[Note(37,800,61,31,id='part-one',event_id='crossing'),Note(960,1500,68,115,id='part-two')]
        chord.notes[0].lyric='keep';chord.notes[0].flat=True
        before=copy.deepcopy(chord.notes);midi=event_list(project)
        set_marker(chord,2,'m7',5)
        self.assertEqual(chord.notes,before)
        self.assertEqual(event_list(project),midi)
        project.rescan_harmony()
        self.assertEqual(chord.notes,before)
        self.assertEqual(chord.name,'Dm7/F')
        details=compact_chord_details(project,chord)
        self.assertIn('C#',details)
        self.assertIn('G#',details)

    def test_blank_region_can_be_marked_without_generating_notes(self):
        project,chord=self.project(notes=[],recognized=False)
        set_marker(chord,0,'maj7',4)
        self.assertEqual(chord.render_notes(),[])
        self.assertEqual(chord.name,'Cmaj7/E')
        self.assertEqual(chord.roman(48),'Imaj7/3')
        self.assertEqual(contextual_chord_name(project,chord),'Cmaj7/E')
        set_recognition_disabled(chord,False,project)
        self.assertFalse(chord.marked)
        self.assertEqual(chord.name,'N.C.')

    def test_manual_note_edits_keep_marker_and_plain_disabled_regions_unrecognized(self):
        project,chord=self.project()
        other=Chord(3840,3840,50,'m')
        project.chords.append(other)
        set_marker(chord,54,'aug',11)
        set_recognition_disabled(other,True,project)
        project.edit_harmony(Note(480,240,61,115))
        self.assertEqual(chord.name,'F#aug/B')
        self.assertFalse(other.recognized)
        self.assertTrue(chord.marked and chord.recognition_disabled)
        self.assertIn((480,240,61,115),[(n.start,n.duration,n.pitch,n.velocity) for n in project.harmony_notes()])
        self.assertIsNone(analyze(chord,project))
        self.assertIsNone(analyze(other,project))
        project.validate()

    def test_move_resize_split_and_meter_changes_keep_marker_without_filling_notes(self):
        project,chord=self.project()
        set_marker(chord,54,'aug',11)
        before=events(chord)
        resized=resize_chord(chord,0,7680,project=project)
        self.assertEqual(events(resized),before)
        self.assertTrue(resized.marked and resized.recognition_disabled)
        move_chords(project,{chord.id},480)
        moved=next(c for c in project.chords if c.id==chord.id)
        self.assertEqual([(n.start-480,n.duration,n.pitch,n.velocity) for n in moved.render_notes()],[(t,d,p,v) for _,_,t,d,p,v in before])
        split_ids=split_at_position(project,2400)
        self.assertTrue(all(c.marked and c.recognition_disabled for c in project.chords if c.id in split_ids))
        project.change_meter(0,5,4)
        self.assertTrue(all(c.name=='F#aug/B' for c in project.chords if c.id in split_ids))
        project.validate()

    def test_transposition_edits_notes_but_keeps_manual_label_fixed(self):
        project,chord=self.project()
        set_marker(chord,54,'aug',11)
        before=events(chord)
        change_chords(project,{chord.id},'transpose:12')
        self.assertEqual(chord.name,'F#aug/B')
        self.assertEqual(events(chord),[(nid,eid,t,d,p+12,v) for nid,eid,t,d,p,v in before])
        self.assertTrue(chord.marked and chord.recognition_disabled)
        project.rescan_harmony()
        self.assertEqual(chord.name,'F#aug/B')

    def test_semantic_transforms_do_not_use_manual_label_as_actual_midi(self):
        project,chord=self.project()
        other=Chord(3840,3840);project.chords.append(other)
        set_marker(chord,0,'',None)
        self.assertFalse(can_apply_pattern(project,[chord],'quarters'))
        self.assertFalse(can_move_diatonic(project,[chord],1))
        self.assertFalse(can_merge_chords([chord,other],project))
        before=project.to_dict()
        for command in ('root:4','quality:m','bass:7','inversion:1'):
            change_chords(project,{chord.id},command)
            self.assertEqual(project.to_dict(),before)
        for command in ('root_step:1','pattern:quarters','diatonic:1'):
            with self.subTest(command=command),self.assertRaises(ValueError):change_chords(project,{chord.id},command)
        with self.assertRaises(ValueError):merge_chords(project,{chord.id,other.id})
        self.assertEqual(project.to_dict(),before)

    def test_native_roundtrip_and_legacy_defaults(self):
        project,chord=self.project(custom_rhythm=True)
        set_marker(chord,54,'aug',11)
        root=Path(__file__).resolve().parents[1]/'tmp'
        with tempfile.TemporaryDirectory(dir=root) as directory:
            path=Path(directory)/'annotation.lfs';project.save(path)
            restored=Project.load(path)
            self.assertEqual(restored.to_dict(),project.to_dict())
            restored.rescan_harmony()
            self.assertEqual(restored.chords[0].name,'F#aug/B')
        legacy=Project().to_dict();legacy['chords']=[Chord(0,3840).__dict__.copy()]
        legacy['chords'][0].pop('recognition_disabled');legacy['chords'][0].pop('marked')
        restored=Project.from_dict(legacy)
        self.assertFalse(restored.chords[0].recognition_disabled or restored.chords[0].marked)

    def test_invalid_marker_rejected_before_materializing_or_changing_chord(self):
        _,chord=self.project()
        before=copy.deepcopy(chord)
        for args in ((True,'',None),(0,'unsupported-quality',None),(0,'',12),(0,'',True)):
            with self.subTest(args=args),self.assertRaises(ValueError):set_marker(chord,*args)
            self.assertEqual(chord,before)

    def test_invalid_persisted_marker_states_are_rejected(self):
        for kwargs in (dict(marked=True),dict(marked=True,recognition_disabled=True,recognized=False,notes=[]),dict(recognition_disabled=True)):
            with self.subTest(kwargs=kwargs):
                project=Project();project.chords=[Chord(0,3840,**kwargs)]
                with self.assertRaises(ValueError):project.validate()


class ExpandedAlternatingTests(unittest.TestCase):
    def test_rescanning_alternating_midi_preserves_pitches_and_events(self):
        for quality in QUALITIES:
            for pattern in ALTERNATING:
                with self.subTest(quality=quality,pattern=pattern):
                    project=Project();chord=Chord(0,3840,quality=quality,pattern=pattern)
                    allowed={pitch%12 for pitch in chord.pitches}
                    project.put_chord(chord);chord=project.chords[0]
                    before=events(chord)
                    self.assertEqual({note.pitch%12 for note in chord.render_notes()},allowed)
                    rescan_chord(project,chord)
                    self.assertEqual(chord.quality,quality)
                    self.assertTrue(chord.recognized)
                    self.assertEqual(chord.pattern,'block')
                    self.assertEqual(events(chord),before)

    def test_omitted_fifth_repeats_root_bass_instead_of_inserting_natural_fifth(self):
        for quality in ('no5','omit5','m(no5)','m(omit5)'):
            for pattern in ALTERNATING:
                with self.subTest(quality=quality,pattern=pattern):
                    chord=Chord(0,3840,quality=quality,pattern=pattern)
                    bass=[note.pitch for note in chord.render_notes() if note.pitch<48]
                    self.assertEqual(bass,[36]*4)
                    self.assertNotIn(7,{note.pitch%12 for note in chord.render_notes()})


if __name__=='__main__':unittest.main()
