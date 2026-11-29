import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from lingfeng.music.catalog_tags import set_catalog_tags
from lingfeng.music.model import Project
from lingfeng.music.progression_catalog import CATALOG_VERSION, HOOKTHEORY_RECIPES
from lingfeng.music.progressions import load_library, make_preset
from lingfeng.music.project_import import insert_project
from lingfeng.platform.i18n import tr
from lingfeng.ui.catalog_index import CatalogIndex
from lingfeng.ui.chord_library import ChordLibraryDialog
from lingfeng.ui.drum_pattern_manager import DrumPatternManager
from lingfeng.ui.main_window import MainWindow
from lingfeng.ui.progression_dialogs import ProgressionEntryDialog, ProgressionManagerDialog

APP = QApplication.instance() or QApplication([])


class CatalogTagTests(unittest.TestCase):
    def test_mouse_and_keyboard_filter_in_one_open_menu(self):
        index = CatalogIndex()
        index.set_entries([('one','First beat',['Latin','Live']), ('two','Second beat',['LATIN']),
                           ('three','Third beat',['Live'])])
        index.show()
        menu = index.tags.menu()
        menu.popup(index.mapToGlobal(QPoint(0,0)))
        APP.processEvents()
        latin = index.tags.actions_by_tag['latin']
        QTest.mouseClick(menu,Qt.MouseButton.LeftButton,pos=menu.actionGeometry(latin).center())
        self.assertTrue(menu.isVisible())
        self.assertEqual(index.list.count(),2)
        live = index.tags.actions_by_tag['live']
        menu.setActiveAction(live)
        QTest.keyClick(menu,Qt.Key.Key_Space)
        self.assertTrue(menu.isVisible())
        self.assertEqual(index.list.count(),1)
        self.assertEqual(index.current_id(),'one')
        QTest.keyClick(menu,Qt.Key.Key_Escape)
        index.search.setText('second')
        self.assertEqual(index.list.count(),0)
        live.trigger()
        self.assertEqual(index.current_id(),'two')
        index.tags.clear_action.trigger()
        index.search.clear()
        self.assertEqual(index.list.count(),3)
        index.close()

    def test_large_progression_filter_opens_nested_menus_and_keeps_checked_tags(self):
        labels = [f'Set {i:02d}' for i in range(20)]
        name, recipe, _ = HOOKTHEORY_RECIPES[0]
        manager = ProgressionManagerDialog([make_preset(recipe,name,labels),
                                            make_preset('I IV','Second',labels[:1])])
        manager.show()
        button = manager.tags
        top = button.menu()
        top.popup(button.mapToGlobal(QPoint(0,button.height())))
        APP.processEvents()
        category = next(a.menu() for a in top.actions() if a.text()==tr('自定义标签'))
        top.setActiveAction(category.menuAction())
        QTest.keyClick(top,Qt.Key.Key_Right)
        self.assertTrue(category.isVisible())
        first = category.actions()[0].menu()
        category.setActiveAction(first.menuAction())
        QTest.keyClick(category,Qt.Key.Key_Right)
        self.assertTrue(first.isVisible())
        action = button.actions_by_tag['set 00']
        QTest.mouseClick(first,Qt.MouseButton.LeftButton,pos=first.actionGeometry(action).center())
        self.assertTrue(first.isVisible())
        self.assertEqual(manager.table.rowCount(),2)
        QTest.keyClick(first,Qt.Key.Key_Down)
        QTest.keyClick(first,Qt.Key.Key_Return)
        self.assertTrue(first.isVisible())
        self.assertTrue(all(button.actions_by_tag[t].isChecked() for t in ('set 00','set 01')))
        self.assertEqual(manager.table.rowCount(),1)
        QTest.keyClick(first,Qt.Key.Key_Left)
        self.assertTrue(category.isVisible())
        self.assertFalse(first.isVisible())
        QTest.keyClick(category,Qt.Key.Key_Down)
        QTest.keyClick(category,Qt.Key.Key_Right)
        last = category.actions()[-1].menu()
        self.assertTrue(last.isVisible())
        last.setActiveAction(button.actions_by_tag['set 19'])
        QTest.keyClick(last,Qt.Key.Key_Space)
        self.assertTrue(last.isVisible())
        self.assertTrue(category.title().endswith('(3)'))
        top.close()
        manager.refresh_tags()
        self.assertEqual(button.chosen,{'set 00','set 01','set 19'})
        self.assertTrue(button.actions_by_tag['set 19'].isChecked())
        button.clear_action.trigger()
        self.assertEqual(manager.table.rowCount(),2)
        manager.close()

    def test_builtin_tags_in_three_managers_save_without_copies_and_can_be_removed(self):
        with patch.object(MainWindow,'save_preferences'):
            w = MainWindow(Project())
            w.timer.stop()
            w.autosave.stop()
            try:
                for kind, key, factory in [('chords','mode:Ionian:0:3',tr('自然大调')),
                                           ('rhythms','native:block',tr('内置节奏型')),
                                           ('drums','rock',tr('内置鼓型'))]:
                    with self.subTest(kind=kind):
                        if kind=='drums':
                            set_catalog_tags(w.project,kind,key,[f'Drum set {n}' for n in range(15)])
                        dialog = DrumPatternManager(w) if kind=='drums' else ChordLibraryDialog(w,kind)
                        dialog.show()
                        if kind=='drums':
                            dialog.refresh(key)
                            field = dialog.tags
                        else:
                            dialog.refresh(selected_id=key)
                            field = dialog.tag_edit
                        self.assertTrue(dialog.tag_button.isVisible())
                        first_menu=dialog.index.tags.menu()
                        if kind=='chords':
                            titles={a.menu().title() for a in first_menu.actions() if a.menu()}
                            self.assertTrue({tr('调式'),tr('风格'),tr('音乐特征')}<=titles)
                        elif kind=='rhythms':
                            self.assertFalse(any(a.menu() for a in first_menu.actions()))
                        elif kind=='drums':
                            titles={a.menu().title() for a in first_menu.actions() if a.menu()}
                            self.assertTrue({tr('拍号'),tr('风格与分类'),tr('循环长度')}<=titles)
                        field.setText('演出，Live; live')
                        dialog.tag_button.click()
                        self.assertEqual(w.project.catalog_tags[kind][key],['演出','Live'])
                        dialog.index.tags.actions_by_tag[factory.casefold()].trigger()
                        dialog.index.tags.actions_by_tag['live'].trigger()
                        self.assertEqual(dialog.index.list.count(),1)
                        self.assertEqual(dialog.index.current_id(),key)
                        field.clear()
                        dialog.tag_button.click()
                        self.assertNotIn(kind,w.project.catalog_tags)
                        self.assertNotIn('live',dialog.index.tags.actions_by_tag)
                        self.assertIn(factory.casefold(),dialog.index.tags.chosen)
                        w.undo()
                        self.assertEqual(w.project.catalog_tags[kind][key],['演出','Live'])
                        dialog.close()
                self.assertFalse(w.project.drum_patterns or w.project.chord_presets or w.project.chord_rhythm_presets)
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder)/'tagged.lfs'
                    w.project.save(path)
                    self.assertEqual(Project.load(path).catalog_tags,w.project.catalog_tags)
            finally:
                w.dirty=False
                w.close()
                w.deleteLater()
                APP.processEvents()

    def test_legacy_projects_import_and_invalid_tag_payload(self):
        legacy = Project().to_dict()
        self.assertNotIn('catalog_tags',legacy)
        project = Project.from_dict(legacy)
        self.assertEqual(project.catalog_tags,{})
        other = Project()
        set_catalog_tags(project,'drums','rock',['Live'])
        set_catalog_tags(other,'drums','rock',['LIVE','Finale'])
        insert_project(project,0,other)
        self.assertEqual(project.catalog_tags,{'drums':{'rock':['Live','Finale']}})
        legacy['catalog_tags'] = {'drums':{'rock':'invalid'}}
        with self.assertRaises(ValueError):Project.from_dict(legacy)

    def test_progression_tags_edit_existing_factory_entry_with_combined_search(self):
        name, recipe, _ = HOOKTHEORY_RECIPES[0]
        manager = ProgressionManagerDialog([make_preset(recipe,name),make_preset('I IV','Extra',['Live'])])
        manager.tags.actions_by_tag['hooktheory'].trigger()
        index = manager.current_index()
        def enter_tags(dialog):
            dialog.tags.setText('Live，副歌')
            return QDialog.DialogCode.Accepted
        with patch.object(ProgressionEntryDialog,'exec',enter_tags):
            manager.edit_button.click()
        self.assertEqual(manager.table.rowCount(),1)
        manager.tags.actions_by_tag['live'].trigger()
        manager.search.setText(recipe.split()[0])
        self.assertEqual(manager.table.rowCount(),1)
        self.assertEqual(manager.table.item(0,0).text(),name)
        saved = load_library(manager.value(),CATALOG_VERSION)
        self.assertEqual(len(saved),2)
        self.assertEqual(saved[index]['tags'],['Live','副歌'])
        manager.store_entry(make_preset(recipe,name),index)
        restored = load_library(manager.value(),CATALOG_VERSION)
        self.assertNotIn('tags',restored[index])
        self.assertIn('hooktheory',manager.tags.actions_by_tag)
        manager.close()
