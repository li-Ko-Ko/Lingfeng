import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication
from lingfeng.music.abc_export import serialize_abc
from lingfeng.music.abc_import import parse_abc, project_from_abc
from lingfeng.music.chord_aliases import parse_symbol
from lingfeng.music.model import Project, QUALITIES
from lingfeng.music.progressions import make_preset, resolve, search_recipe, tokens
from lingfeng.music.quality_catalog import TSUMUGI_ALIASES
from lingfeng.platform import chord_preferences as preferences
from lingfeng.ui.chord_library import ChordLibraryDialog
from lingfeng.ui.main_window import MainWindow


def imported(body):
    data=parse_abc('X:1\nK:C\nL:1/4\n'+body)
    return project_from_abc(data,**data.defaults())


class TsumugiAliasTests(unittest.TestCase):
    def setUp(self):
        saved=preferences.settings_dict(include_recognition=True)
        self.addCleanup(preferences.load_preferences,saved)
        preferences.load_preferences({})

    def test_all_symbols_and_harte_spellings_round_trip(self):
        self.assertEqual(sum(not s.startswith(':') for s in TSUMUGI_ALIASES),62)
        for suffix,expected in TSUMUGI_ALIASES.items():
            with self.subTest(suffix=suffix):
                text='Db'+suffix+('/b7' if suffix.startswith(':') else '/B')
                root,code,bass,flat=parse_symbol(text)
                self.assertEqual((root,QUALITIES[code],bass,flat),(1,QUALITIES[expected],11,True))
                project=imported(f'"{text}"C4 |]')
                chord=project.chords[0]
                self.assertEqual((chord.root%12,QUALITIES[chord.quality],chord.bass),(1,QUALITIES[expected],11))
                abc=parse_abc(serialize_abc(project))
                copy=project_from_abc(abc,**abc.defaults()).chords[0]
                self.assertEqual((QUALITIES[copy.quality],copy.bass),(QUALITIES[expected],11))
                self.assertEqual(QUALITIES[resolve(tokens(chord.roman(48))[0],48).quality],QUALITIES[expected])
        self.assertEqual(QUALITIES[parse_symbol('A7(b9,b13)')[1]],(0,4,7,10,13,20))
        self.assertEqual(QUALITIES[parse_symbol('A7b9b13')[1]],(0,4,7,10,13,17,20))

    def test_management_edits_are_atomic_searchable_and_durable(self):
        app=QApplication.instance() or QApplication([])
        with patch.object(MainWindow,'save_preferences') as saved:
            win=MainWindow(Project())
            win.timer.stop();win.autosave.stop()
            dialog=ChordLibraryDialog(win,'chords')
            try:
                dialog.quality.setCurrentIndex(dialog.quality.findData('m7'))
                dialog.name.setText('Unsaved voicing')
                dialog.alias_edit.setText('night; 星光');dialog.save_aliases()
                saved.assert_called()
                self.assertEqual(dialog.name.text(),'Unsaved voicing')
                self.assertEqual(dialog.quality.currentData(),'m7')
                self.assertEqual(parse_symbol('Fnight/Ab')[:3],(5,'m7',8))
                self.assertEqual(imported('"Fnight/Ab"C4 |]').chords[0].name,'Fm7/G#')
                dialog.index.search.setText('night')
                self.assertGreater(dialog.index.list.count(),0)
                self.assertEqual(search_recipe('Fnight G7(9,13)',0),'IV V')
                stored=make_preset('Inight IV','blue')
                for conflict in ('maj7','M7(9)', '7(13,9)','♭7','vibe','N.C.'):
                    with self.subTest(conflict=conflict),self.assertRaises(ValueError):
                        preferences.set_quality_aliases('m7',['new',conflict])
                    self.assertEqual(preferences.custom_aliases(),{'night':'m7','星光':'m7'})
                with self.assertRaises(ValueError):
                    preferences.set_quality_aliases('maj7',['night'])
                preferences.set_quality_aliases('m7',['moon'])
                self.assertIsNone(parse_symbol('Fnight'))
                self.assertEqual(resolve(tokens(stored['sequence'])[0],0).quality,'m7')
                on_disk=preferences.settings_dict(include_recognition=True)
                preferences.load_preferences({})
                preferences.load_preferences(on_disk)
                self.assertEqual(parse_symbol('Fmoon')[1],'m7')
            finally:
                dialog.close();win.dirty=False;win.close();win.deleteLater()
                app.processEvents()

    def test_natural_eleventh_is_explicit_in_notation_and_legacy_projects(self):
        from lingfeng.music.chord_aliases import aliases_for
        from lingfeng.music.chord_library import built_in_chords
        from lingfeng.music.chord_operations import contextual_chord_name, quality_items
        from lingfeng.ui.chord_settings_dialog import ChordQualityReference
        app=QApplication.instance() or QApplication([])
        project=imported('"A7(b9,b13)"C "A7b9b13"D "A7(b9,11,b13)"E2|]')
        source=project.to_dict()
        self.assertEqual([c['quality'] for c in source['chords']],['7(b9,b13)','7b9b13','7b9b13'])
        restored=Project.from_dict(source)
        names=['A7(b9,b13)','A7(b9,11,b13)','A7(b9,11,b13)']
        self.assertEqual([c.name for c in restored.chords],names)
        self.assertEqual([contextual_chord_name(restored,c) for c in restored.chords],names)
        self.assertEqual([c.roman(57) for c in restored.chords],['I'+s[1:] for s in names])
        abc=serialize_abc(restored)
        self.assertIn('"A7(b9,11,b13)"',abc)
        self.assertNotIn('"A7b9b13"',abc)
        data=parse_abc(abc)
        roundtrip=project_from_abc(data,**data.defaults())
        self.assertEqual([c.pitches for c in roundtrip.chords],[c.pitches for c in restored.chords])
        self.assertIn('7b9b13',aliases_for('7b9b13'))
        library=next(p for p in built_in_chords(9) if p.id=='quality:7b9b13')
        self.assertTrue(library.name.startswith(names[1]))
        reference=ChordQualityReference(dict(quality_items()),9)
        try:
            row=list(QUALITIES).index('7b9b13')
            self.assertEqual(reference.preview.item(row,0).text(),names[1])
            reference.search.setText('A7b9b13')
            self.assertFalse(reference.preview.isRowHidden(row))
        finally:
            reference.close()
