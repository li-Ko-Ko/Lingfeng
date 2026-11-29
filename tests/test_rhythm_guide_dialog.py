import copy
import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QColorDialog, QDialogButtonBox

from lingfeng.ui.guide_dialog import RhythmGuideDialog
from lingfeng.ui.rhythm_guides import DEFAULT_COLOR, GUIDE_PIECES, guide_preferences


APP = QApplication.instance() or QApplication([])
LEFT = Qt.MouseButton.LeftButton
BUTTON = QDialogButtonBox.StandardButton


class RhythmGuideDialogTests(unittest.TestCase):
    def test_clicking_piece_name_toggles_only_its_checkbox(self):
        dialog=self.open_dialog(None)
        item=dialog.table.item(0,0)
        cell=dialog.table.visualItemRect(item)
        for expected in (Qt.CheckState.Unchecked,Qt.CheckState.Checked):
            QTest.mouseClick(dialog.table.viewport(),LEFT,pos=cell.center())
            self.assertEqual(item.checkState(),expected)
            self.assertEqual(dialog.value()['items'][0]['color'],DEFAULT_COLOR)

    def open_dialog(self, settings):
        dialog = RhythmGuideDialog(settings)
        dialog.show()
        APP.processEvents()
        self.addCleanup(dialog.close)
        return dialog

    def test_default_groups_general_midi_numbers_and_shared_color(self):
        dialog = self.open_dialog(None)
        items = dialog.value()['items']
        self.assertEqual([entry['piece'] for entry in items], ['snare', 'kick', 'sidestick'])
        self.assertTrue(all(entry['enabled'] and entry['color'].lower()==DEFAULT_COLOR.lower() for entry in items))
        self.assertEqual([dialog.table.item(row, 1).text() for row in range(3)], ['38, 40','35, 36','37'])
        self.assertEqual(dialog.choices.count(),len(GUIDE_PIECES)-3)

    def test_adding_disabling_coloring_and_removing_a_piece(self):
        settings = guide_preferences(None)
        original = copy.deepcopy(settings)
        dialog = self.open_dialog(settings)
        dialog.choices.setCurrentIndex(dialog.choices.findData('gm42'))
        QTest.mouseClick(dialog.add_button, LEFT)
        row = dialog.table.currentRow()
        self.assertEqual(dialog.table.item(row, 1).text(), '42')
        self.assertEqual(dialog.choices.findData('gm42'), -1)
        button = dialog.table.cellWidget(row, 2)
        with patch.object(QColorDialog, 'getColor', return_value=QColor('#cf681a')):
            QTest.mouseClick(button, LEFT)
        with patch.object(QColorDialog, 'getColor', return_value=QColor()):
            QTest.mouseClick(button, LEFT)
        item = dialog.table.item(row, 0)
        item.setCheckState(Qt.CheckState.Unchecked)
        self.assertEqual(dialog.value()['items'][row], dict(piece='gm42', enabled=False, color='#cf681a'))
        QTest.mouseClick(dialog.remove_button, LEFT)
        self.assertGreaterEqual(dialog.choices.findData('gm42'), 0)
        self.assertEqual(dialog.value(), original)
        dialog.table.selectRow(0)
        QTest.mouseClick(dialog.remove_button, LEFT)
        QTest.mouseClick(dialog.buttons.button(BUTTON.Cancel), LEFT)
        self.assertEqual(settings, original)

    def test_empty_list_master_switch_reset_and_accept(self):
        dialog = self.open_dialog(None)
        for _ in range(3):
            QTest.mouseClick(dialog.remove_button, LEFT)
        self.assertFalse(dialog.remove_button.isEnabled())
        self.assertEqual(dialog.value()['items'], [])
        QTest.mouseClick(dialog.enabled, LEFT)
        self.assertFalse(dialog.value()['enabled'])
        QTest.mouseClick(dialog.buttons.button(BUTTON.RestoreDefaults), LEFT)
        self.assertEqual(dialog.value(), guide_preferences(None))
        QTest.mouseClick(dialog.buttons.button(BUTTON.Ok), LEFT)
        self.assertEqual(dialog.result(), dialog.DialogCode.Accepted)


if __name__ == '__main__':
    unittest.main()
