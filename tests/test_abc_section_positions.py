"""Tune-wide ABC parts retain their location across voice mapping and editing."""
import json
import unittest

from lingfeng.audio.exporting import bounds
from lingfeng.music.abc_export import serialize_abc
from lingfeng.music.abc_import import parse_abc, project_from_abc
from lingfeng.music.model import PPQ, Project
from lingfeng.music.project_import import insert_project


TUNE = """%abc-2.1
X:1
P:(AB)2
M:4/4
L:1/8
V:tags
V:melody
K:D
V:tags
"^Section: Other" z "_SECTION: My part" "D"z3 [P:B] z4|
P:Last
Z|
z "_SECTION: My part" z3 [P:B] z4|
V:melody
"^Section: Intro" D8| A8| F8|
"""


class AbcSectionPositionTests(unittest.TestCase):
    def setUp(self):
        self.data = parse_abc(TUNE)
        self.options = dict(vocal='melody', instrument=None, harmony=None, symbols=None,
                            section_mapping={'My part': 'Chorus'})
        self.expected = [('intro', 0, 4*PPQ), ('Last', 4*PPQ, 8*PPQ),
                         ('chorus', 8*PPQ, 12*PPQ)]

    def test_parts_from_unselected_voice_and_header_play_order(self):
        self.assertNotIn('(AB)2', self.data.section_labels())
        self.assertEqual(list(self.data.voices['tags'].symbols.values()), ['D'])
        project = project_from_abc(self.data, **self.options)
        self.assertEqual(project.section_tick_ranges(), self.expected)
        self.assertEqual(bounds(project, 'section', section=1), (4*PPQ, 8*PPQ))
        self.assertEqual(project_from_abc(self.data, **self.options, sections=False).section_tick_ranges(), [])

    def test_save_insert_and_abc_round_trip(self):
        project = project_from_abc(self.data, **self.options)
        saved = Project.from_dict(json.loads(json.dumps(project.to_dict())))
        self.assertEqual(saved.section_tick_ranges(), self.expected)
        for sheetsage in (False, True):
            with self.subTest(sheetsage=sheetsage):
                data = parse_abc(serialize_abc(saved, sheetsage=sheetsage))
                restored = project_from_abc(data, **data.defaults())
                self.assertEqual(restored.section_tick_ranges(), self.expected)
                self.assertEqual([(n.start,n.duration,n.pitch) for n in restored.notes],
                                 [(n.start,n.duration,n.pitch) for n in saved.notes])
        destination = Project()
        origin, end = insert_project(destination, 1, saved)
        markers = [(name,a-origin) for name,a,_ in destination.section_tick_ranges()]
        self.assertEqual(markers, [(name,a) for name,a,_ in self.expected])
        self.assertEqual(end-origin, saved.end)
        saved.change_meter(0, 2, 4, allow_trim=True)
        self.assertEqual(saved.measures[0].section_points(), ((0, 'intro'),))

    def test_marker_at_barline_and_midbar_comment(self):
        data = parse_abc('X:1\nM:4/4\nL:1/4\nK:C\nC [P:A]| C4| [M:3/4] C\n% section: Bridge\nC2|')
        project = project_from_abc(data, **data.defaults())
        self.assertEqual(project.section_tick_ranges(), [('A', PPQ, 5*PPQ), ('bridge', 5*PPQ, 8*PPQ)])

    def test_mapped_midbar_comment_and_repeated_label(self):
        data = parse_abc('X:1\nM:4/4\nL:1/4\nK:C\nC2\n% My part\nC2| C [P:Chorus] C3|[P:After end]')
        project = project_from_abc(data, **data.defaults(), section_mapping={'My part': 'Chorus'})
        self.assertEqual(project.sections(), [('chorus', 0, 1), ('chorus', 1, 2)])
