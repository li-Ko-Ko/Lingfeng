"""A printed tonal analysis is independent of the staff's written key signature."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from lingfeng.music.abc_export import serialize_abc
from lingfeng.music.abc_import import parse_abc, project_from_abc
from lingfeng.music.model import MODES, PPQ, SHARP, Project
from lingfeng.music.musicxml_export import export_musicxml
from lingfeng.music.musicxml_import import read_musicxml, project_from_musicxml


class TonalAnnotationTests(unittest.TestCase):
    def test_all_108_refined_keys_roundtrip_with_exact_note_pitches(self):
        modes = {
            'major': 'Ionian', 'minor': 'Aeolian', 'dorian': 'Dorian', 'phrygian': 'Phrygian',
            'lydian': 'Lydian', 'mixolydian': 'Mixolydian', 'locrian': 'Locrian',
            'harmonic_minor': 'Harmonic minor', 'phrygian_dominant': 'Phrygian dominant',
        }
        expected = []
        music = []
        for slug, mode in modes.items():
            for tonic, name in enumerate(SHARP):
                expected.append((len(music) * PPQ, 48+tonic, mode))
                music.append(f'"^Key: {name}:{slug}"^G')
        bars = [' '.join(music[i:i+4]) for i in range(0,len(music),4)]
        data = parse_abc('X:1\nM:4/4\nL:1/4\nK:none\n' + ' | '.join(bars) + ' |]')
        project = project_from_abc(data, **data.defaults())
        abc = serialize_abc(project)
        self.assertIn('^Key: A:harmonic_minor', abc)
        self.assertIn('^Key: E:phrygian_dominant', abc)
        recovered = parse_abc(abc)
        for result in (project, Project.from_dict(project.to_dict()), project_from_abc(recovered, **recovered.defaults())):
            self.assertEqual([(c.start,c.tonic,c.mode) for c in result.contexts],expected)
            self.assertEqual([(n.start,n.pitch) for n in result.notes],[(tick,68) for tick,_,_ in expected])

    def test_variant_to_base_changes_with_same_written_signature(self):
        data = parse_abc('X:1\nL:1/4\nK:A:harmonic_minor\nG4 | [K:Am]G [K:Ephr]G '
                         '[K:E:phrygian_dominant]G [K:Ephr]G |')
        project = project_from_abc(data, **data.defaults())
        restored = parse_abc(serialize_abc(project))
        for result in (project,project_from_abc(restored, **restored.defaults())):
            self.assertEqual([c.mode for c in result.contexts],
                             ['Harmonic minor','Aeolian','Phrygian','Phrygian dominant','Phrygian'])
            self.assertEqual([n.pitch for n in result.notes],[68,67,67,68,67])
        self.assertEqual(set(MODES['Harmonic minor'])-set(MODES['Aeolian']),{11})
        self.assertEqual(set(MODES['Phrygian dominant'])-set(MODES['Phrygian']),{4})
        with TemporaryDirectory() as work:
            path = Path(work)/'modes.musicxml'
            export_musicxml(project,path)
            keys = ET.parse(path).findall('./part[1]/measure/attributes/key')
            self.assertEqual([(k.findtext('fifths'), k.findtext('mode')) for k in keys],
                             [('0','minor'),('0','minor'),('0','phrygian'),('0','phrygian'),('0','phrygian')])
            xml = read_musicxml(path)
            recovered = project_from_musicxml(xml, xml.default_mapping())
            self.assertEqual(project.contexts, recovered.contexts)

    def test_global_annotation_survives_voice_mapping_without_affecting_accidentals(self):
        data = parse_abc('''%abc-2.1
X:1
L:1/8
M:4/4
V:v1 name="Vocal"
V:v2 name="Instrumental"
K:none
[V:v1]"^Key: A#:minor""Ebm/F"F2 G2 "^Key: D♭:major"A2 c2 |
[V:v2]F2 ^F2 "_Key: Db:major"F2 =F2 |
''')
        project = project_from_abc(data, vocal=None, instrument='v2', harmony=None, symbols=None)
        self.assertEqual([(c.start,c.end,c.tonic,c.mode) for c in project.contexts],
                         [(0,1920,58,'Aeolian'),(1920,3840,49,'Ionian')])
        self.assertEqual([n.pitch for n in project.instrument_notes],[65,66,66,65])
        self.assertEqual(list(data.voices['v1'].symbols.values()),['Ebm/F'])

    def test_standard_inline_key_controls_pitches_and_wins_at_same_tick(self):
        data = parse_abc('X:1\nL:1/4\nK:C\n"^Key: Eb:dorian"F2 [K:G] "^Key: D:minor"F2 |')
        project = project_from_abc(data, **data.defaults())
        self.assertEqual([(c.start,c.tonic,c.mode) for c in project.contexts],
                         [(0,51,'Dorian'),(1920,55,'Ionian')])
        self.assertEqual([n.pitch for n in project.notes],[65,66])

    def test_written_key_in_unmapped_voice_and_inserted_context_boundaries(self):
        from lingfeng.music.model import Project
        from lingfeng.music.project_import import insert_project
        data = parse_abc('''X:1
L:1/4
K:none
[V:lead]"^Key: Bb:major"F2 "^Key: E:minor"A2 |
[V:initial][K:G]
[V:changes]z2 [K:D]z2 |
''')
        fragment = project_from_abc(data,vocal='lead',instrument=None,harmony=None,symbols=None)
        self.assertEqual([n.pitch for n in fragment.notes],[65,69])
        target = Project()
        start,end = insert_project(target,0,fragment)
        self.assertEqual((start,end),(0,3840))
        self.assertEqual([(c.start,c.tonic,c.mode) for c in target.contexts],
                         [(0,55,'Ionian'),(1920,50,'Ionian'),(3840,48,'Ionian')])
