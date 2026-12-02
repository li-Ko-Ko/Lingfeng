"""Module settings navigation and atomic saved dynamics preferences."""
import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QComboBox, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QLabel, QPushButton)
from PySide6.QtGui import QFont
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from lingfeng.audio import velocity
from lingfeng.music.model import Project
from lingfeng.platform import chord_preferences, context_menu_preferences, i18n, rhythm_preferences
from lingfeng.platform.preferences import load_preferences, save_preferences
from lingfeng.ui import theme
from lingfeng.ui.chord_settings_dialog import ChordSettingsDialog
from lingfeng.ui.velocity_dialog import DynamicsSettingsDialog

APP = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parents[1]


class ModuleSettingsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=ROOT / 'tmp')
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        environment = patch.dict(os.environ, {
            'LINGFENG_USER_DATA': str(self.folder / 'user-data'),
            'LINGFENG_SYNTH_CACHE': str(self.folder / 'synth-index' / 'current.json'),
        })
        environment.start(); self.addCleanup(environment.stop)
        self.user_data = self.folder / 'user-data'
        self.addCleanup(chord_preferences.set_preferences, chord_preferences.settings_dict())
        self.addCleanup(context_menu_preferences.set_preferences, context_menu_preferences.settings_dict())
        self.addCleanup(rhythm_preferences.load_preferences, rhythm_preferences.settings_dict())
        self.addCleanup(velocity.set_options, velocity.options())
        self.addCleanup(i18n.set_language, i18n.LANGUAGE)
        self.addCleanup(theme.apply_theme, theme.is_dark())
        self.addCleanup(theme.set_roll_palettes, copy.deepcopy(theme.CUSTOM_PALETTES))
        self.addCleanup(theme.set_roll_coloring, copy.deepcopy(theme.ROLL_COLORING))
        self.addCleanup(theme.set_note_degrees, theme.SHOW_NOTE_DEGREES)
        self.addCleanup(theme.set_accidental_preference, theme.ACCIDENTAL_PREFERENCE)
        self.windows = []
        self.menu_wrappers = []
        self.addCleanup(self.close_windows)

    def close_windows(self):
        for window in self.windows:
            if window.settings_dialog is not None:
                window.settings_dialog.close()
            window.dirty = False
            window.close()
            window.deleteLater()
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def window(self, language='zh'):
        from lingfeng.ui.main_window import MainWindow
        saved = load_preferences(self.user_data)
        save_preferences(self.user_data, {'language': language}, saved)
        window = MainWindow(Project())
        window.timer.stop(); window.autosave.stop()
        self.windows.append(window)
        return window

    def action(self, menu, *path):
        for index, source in enumerate(path):
            label = i18n.tr(source)
            if i18n.LANGUAGE == 'en' and source not in ('语言 / Language', '简体中文') and any('\u3400' <= c <= '\u9fff' for c in source):
                self.assertNotEqual(label, source, source)
            # Qt hands Python temporary wrappers when interrogating a native menu.
            actions = menu.actions()
            self.menu_wrappers.extend([menu, *actions])
            action = next((a for a in actions if a.text() == label), None)
            self.assertIsNotNone(action, ' / '.join(path[:index + 1]))
            self.assertTrue(action.isVisible()); self.assertTrue(action.isEnabled())
            if index < len(path) - 1:
                menu = action.menu(); self.assertIsNotNone(menu)
        return action

    def test_drum_display_preferences_survive_reopening(self):
        window=self.window()
        self.assertEqual(window.drum_note_label,'off')
        self.assertTrue(window.drum_label_actions['off'].isChecked())
        self.assertFalse(window.drum_show_pitch)
        before=window.project.to_dict()
        window.drum_label_actions['velocity'].trigger()
        window.drum_pitch_action.trigger();window.drum_velocity_action.setChecked(False)
        restored=self.window('en')
        self.assertTrue(restored.drum_label_actions['velocity'].isChecked())
        self.assertTrue(restored.drum_pitch_action.isChecked())
        self.assertFalse(restored.drum_velocity_action.isChecked())
        for mode in ('name','off'):
            restored.drum_label_actions[mode].trigger()
            restored=self.window()
            self.assertEqual(restored.drum_note_label,mode)
            self.assertEqual([k for k,a in restored.drum_label_actions.items() if a.isChecked()],[mode])
        self.assertEqual(window.project.to_dict(),before)

    def test_repeat_project_defaults_on_and_persists_in_both_languages(self):
        window=self.window()
        self.assertTrue(window.repeat_project_action.isChecked())
        window.repeat_project_action.trigger()
        restored=self.window('en')
        self.assertFalse(restored.repeat_project)
        self.assertEqual(restored.repeat_project_action.text(),'Repeat from the first bar at the end of the song')

    def test_view_and_floating_roll_share_the_velocity_toggle_after_workspace_switch(self):
        window = self.window()
        window.show()
        self.action(window.title_bar.menu, '视图', '节奏卷帘').trigger()
        roll = window.drum_window
        local = self.action(roll.transport_controls.options.menu(), '显示力度窗格')
        def global_toggle():
            return self.action(window.title_bar.menu, '视图', '卷帘显示', '节奏卷帘', '显示力度窗格')
        global_toggle().trigger()
        self.assertFalse(local.isChecked())
        self.assertTrue(roll.velocity_lane.isHidden())
        local.trigger()
        self.assertTrue(global_toggle().isChecked())
        self.assertTrue(roll.velocity_lane.isVisible())
        window.switch_workspace('score')
        self.assertTrue(global_toggle().isChecked())
        global_toggle().trigger()
        window.switch_workspace('compose')
        self.assertFalse(global_toggle().isChecked())
        self.assertFalse(load_preferences(self.user_data)['drum_velocity_visible'])

    def open_settings(self, window, *, click_menu=False):
        window.show()
        menu_bar = window.title_bar.menu
        settings = self.action(menu_bar, '编辑', '设置…')
        if click_menu:
            edit = self.action(menu_bar, '编辑')
            APP.processEvents()
            QTest.mouseClick(menu_bar, Qt.MouseButton.LeftButton, pos=menu_bar.actionGeometry(edit).center())
            menu = edit.menu()
            self.assertTrue(menu.isVisible())
            QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(settings).center())
        else:
            settings.trigger()
        APP.processEvents()
        dialog = window.settings_dialog
        self.assertTrue(dialog.isVisible())
        return dialog

    def choose_category(self, dialog, title):
        matches = dialog.list.findItems(i18n.tr(title), Qt.MatchFlag.MatchExactly)
        self.assertEqual(len(matches), 1, title)
        item = matches[0]
        self.assertFalse(item.isHidden())
        dialog.list.scrollToItem(item)
        QTest.mouseClick(dialog.list.viewport(), Qt.MouseButton.LeftButton,
                         pos=dialog.list.visualItemRect(item).center())
        self.assertIs(dialog.list.currentItem(), item)

    def setting_button(self, dialog, kind, source):
        label = i18n.tr(source)
        buttons = [item for item in dialog.scroll.findChildren(kind) if item.text() == label and item.isVisible()]
        self.assertEqual(len(buttons), 1, label)
        return buttons[0]

    def test_all_visual_settings_are_reachable_in_both_languages(self):
        paths = [('轨道与导航', '和弦轨'), ('轨道与导航', '节奏轨'),
                 ('轨道与导航', '和弦／节奏轨高度…'), ('轨道与导航', '节奏块缩略图鼓件'),
                 ('卷帘显示', '显示音符音级数字'), ('外观', '显示底部信息提示')]
        paths += [('卷帘显示', '节奏卷帘', '鼓点标签', label)
                  for label in ('隐藏音符注释', '鼓件名称', '力度值')]
        paths += [('卷帘显示', '节奏卷帘', label) for label in ('显示力度窗格', '显示鼓件 MIDI 音高')]
        paths += [('卷帘显示', '轨道高亮', label)
                  for label in ('启用和弦高亮', '启用节奏高亮', '始终显示已启用的高亮', '高亮跟随当前和弦轨或节奏轨')]
        paths += [('卷帘显示', '轨道高亮', '节奏组提示', label)
                  for label in ('显示节奏组提示', '设置提示线…', '小鼓', '大鼓', '鼓边')]
        paths += [('轨道与导航', '和弦轨辅助时间尺', label)
                  for label in ('关闭', '1/4 拍', '1/2 拍', '1 拍', '2 拍', '1 小节')]
        paths += [('轨道与导航', '导航器', label)
                  for label in ('人声', '乐器', '和弦', '按轨道数量自动调整高度', '导航器高度…')]
        paths += [('卷帘显示', '卷帘染色', roll, label)
                  for roll, labels in [('旋律卷帘', ('按和弦音染色', '按调内音染色')),
                                       ('和弦卷帘', ('按旋律音染色', '按调内音染色'))]
                  for label in labels]
        paths += [('卷帘显示', '卷帘染色', '和弦卷帘', '背景颜色提示', label)
                  for label in ('仅人声旋律', '仅乐器旋律', '人声与乐器旋律')]
        paths += [('卷帘显示', '卷帘升降号偏好', label) for label in ('升号 #', '降号 b')]
        paths += [('外观', label) for label in ('浅色', '深色', '自定义色彩方案')]
        for language in ('zh', 'en'):
            window = self.window(language)
            for mode in ('compose', 'score', 'compose'):
                with self.subTest(language=language, mode=mode):
                    window.switch_workspace(mode)
                    view = self.action(window.title_bar.menu, '视图').menu()
                    for path in paths:
                        with self.subTest(path=path):self.action(view, *path)
                    for role, label in [('vocal', '人声'), ('instrument', '乐器'), ('chords', '和弦')]:
                        self.assertIs(self.action(view, '轨道与导航', '导航器', label), window.navigator_track_actions[role])
                    self.assertIs(self.action(view, '轨道与导航', '导航器', '按轨道数量自动调整高度'),
                                  window.navigator_auto_height_action)
                    self.assertIs(self.action(view, '卷帘显示', '显示音符音级数字'), window.note_degrees_action)
                    self.assertIs(self.action(view, '外观', '显示底部信息提示'), window.information_action)
                    for value, action in window.chord_ruler_actions.items():
                        self.assertEqual(action.isChecked(), value == window.chord_ruler_scale)

    def test_file_commands_are_grouped_and_workspace_navigation_stays_in_view(self):
        window = self.window()
        menu_bar = window.title_bar.menu
        file_menu = self.action(menu_bar, '文件').menu()
        self.assertEqual([None if action.isSeparator() else action.text() for action in file_menu.actions()],
                         ['新建', '打开项目…', '恢复上次自动保存', None, '保存', '另存为…', None, '导入', '导出'])
        self.action(menu_bar, '帮助', '载入演示练习')
        for mode in ('compose', 'score'):
            window.switch_workspace(mode)
            cycle = self.action(menu_bar, '视图', '在已打开的卷帘间切换')
            self.assertEqual(cycle.property('shortcutCommand'), 'cycle_roll')

    def test_function_settings_are_reachable_from_edit_in_both_languages(self):
        sections = {
            '音源与输入': ('音源与音色…', 'MIDI 键盘输入…'),
            '播放与音符': ('音符与力度…', '播放到曲末后从第一小节继续'),
            '节奏': ('节奏块缩略图鼓件', '播放跟随节奏块缩略图'),
            '和弦': ('和弦性质…', '和弦音级快捷键…', '管理和弦进行…', '和弦识别音域…', '和弦识别包含旋律 2'),
            '编辑与导航': ('右键菜单…', '快捷键设置…'),
        }
        for language in ('zh', 'en'):
            with self.subTest(language=language):
                window = self.window(language)
                self.assertNotIn(i18n.tr('设置'), [item.text() for item in window.title_bar.menu.actions()])
                dialog = self.open_settings(window)
                categories = [dialog.list.item(i).text() for i in range(dialog.list.count())]
                self.assertCountEqual(categories, [i18n.tr(key) for key in (*sections, '导航器', '语言 / Language')])
                for category, labels in sections.items():
                    self.choose_category(dialog, category)
                    for label in labels:
                        with self.subTest(label=label):
                            self.setting_button(dialog, QAbstractButton, label)
                self.choose_category(dialog, '编辑与导航')
                speed = next(c for c in dialog.scroll.findChildren(QDoubleSpinBox) if c.isVisible())
                speed.setValue(1.75)
                self.assertEqual(window.roll_wheel_speed, 1.75)
                self.choose_category(dialog, '语言 / Language')
                combo = next(c for c in dialog.scroll.findChildren(QComboBox) if c.isVisible())
                self.assertEqual([combo.itemText(i) for i in range(combo.count())], [i18n.tr('简体中文'), 'English'])
                self.assertEqual(combo.currentIndex(), int(language == 'en'))
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
                self.assertFalse(dialog.isVisible())

    def test_chord_lane_height_setting_is_applied_and_saved(self):
        window = self.window()
        height_action = self.action(window.title_bar.menu, '视图', '轨道与导航', '和弦／节奏轨高度…')
        with patch('lingfeng.ui.main_window.QInputDialog.getInt', return_value=(88, True)):
            height_action.trigger()
        self.assertEqual(window.chord_lane_height, 88)
        self.assertEqual(window.chord_lane.card_height(), 88)
        self.assertEqual(load_preferences(self.user_data)['chord_lane_height'], 88)
        reopened = self.window()
        self.assertEqual(reopened.chord_lane_height, 88)
        self.assertEqual(reopened.chord_lane.card_height(), 88)

    def test_rhythm_settings_apply_or_cancel_multiple_kit_piece_choices(self):
        window = self.window()
        settings = self.open_settings(window)
        self.choose_category(settings, '节奏')
        button = self.setting_button(settings, QPushButton, '节奏块缩略图鼓件')
        follow = self.setting_button(settings, QCheckBox, '播放跟随节奏块缩略图')
        defaults = set(window.thumbnail_hidden_pitches)
        self.assertTrue(follow.isChecked())
        kinds = QDialogButtonBox.StandardButton
        for outcome in (kinds.Cancel, kinds.Ok):
            button.click()
            editor = settings.editor
            for pitch in (37, 42, 49):
                item = editor.items[pitch]
                editor.pieces.scrollToItem(item)
                QTest.mouseClick(editor.pieces.viewport(), Qt.MouseButton.LeftButton,
                                 pos=editor.pieces.visualItemRect(item).center())
            self.assertEqual(editor.hidden_pitches(), (defaults | {37}) - {42, 49})
            editor.findChild(QDialogButtonBox).button(outcome).click()
            self.assertIsNone(settings.editor)
            expected = defaults if outcome == kinds.Cancel else (defaults | {37}) - {42, 49}
            self.assertEqual(window.thumbnail_hidden_pitches, expected)
            self.assertEqual(window.transport.hidden_drum_pitches, expected)
        QTest.mouseClick(follow, Qt.MouseButton.LeftButton)
        restored = self.window()
        self.assertFalse(restored.transport.hidden_drum_pitches)
        self.assertEqual(restored.thumbnail_hidden_pitches, (defaults | {37}) - {42, 49})

    def test_checkbox_sync_and_restart_do_not_edit_the_project(self):
        window = self.window()
        before = copy.deepcopy(window.project.to_dict())
        dialog = self.open_settings(window, click_menu=True)
        self.assertIs(self.open_settings(window), dialog)
        self.choose_category(dialog, '播放与音符')
        checkbox = self.setting_button(dialog, QCheckBox, '播放到曲末后从第一小节继续')
        action = window.repeat_project_action
        self.assertTrue(checkbox.isChecked())
        QTest.mouseClick(checkbox, Qt.MouseButton.LeftButton)
        self.assertFalse(action.isChecked())
        self.assertFalse(window.repeat_project)
        self.assertFalse(load_preferences(self.user_data)['repeat_project'])
        action.trigger()
        self.assertTrue(checkbox.isChecked())
        QTest.mouseClick(checkbox, Qt.MouseButton.LeftButton)
        dialog.close()
        reopened = self.open_settings(window)
        self.choose_category(reopened, '播放与音符')
        self.assertFalse(self.setting_button(reopened, QCheckBox, '播放到曲末后从第一小节继续').isChecked())
        self.assertEqual(window.project.to_dict(), before)
        self.assertFalse(window.undo_history)
        self.assertFalse(window.dirty)

    def test_language_choice_reopens_same_category_and_cross_language_search(self):
        w = self.window()
        dialog = self.open_settings(w)
        dialog.resize(660, 470)
        size = dialog.size()
        for language, key, query in [('en', Qt.Key.Key_End, '键盘 输入'), ('zh', Qt.Key.Key_Home, 'keyboard MIDI')]:
            self.choose_category(dialog, '语言 / Language')
            combo = next(c for c in dialog.scroll.findChildren(QComboBox) if c.isVisible())
            QTest.keyClick(combo, key)
            APP.processEvents()
            dialog = w.settings_dialog
            self.assertTrue(dialog.isVisible())
            self.assertEqual(w.language, language)
            self.assertEqual(dialog.size(), size)
            self.assertEqual(dialog.list.currentItem().text(), i18n.tr('语言 / Language'))
            dialog.search.setText(query)
            self.assertEqual(dialog.list.currentItem().text(), i18n.tr('音源与输入'))
            self.setting_button(dialog, QPushButton, 'MIDI 键盘输入…')
            dialog.search.setText('this-string-does-not-match-any-setting')
            self.assertEqual(dialog.list.currentRow(), -1)
            self.assertTrue(any(label.text()==i18n.tr('没有匹配的设置。') and label.isVisible()
                                for label in dialog.findChildren(QLabel)))
            dialog.search.clear()
            self.assertTrue(all(not dialog.list.item(i).isHidden() for i in range(dialog.list.count())))
        self.assertEqual(load_preferences(self.user_data)['language'], 'zh')

    def test_sound_and_midi_editors_share_the_settings_window(self):
        from lingfeng.audio.midi_input import MidiInputDialog
        from lingfeng.ui.sound_dialog import SoundSettingsDialog
        window = self.window()
        settings = self.open_settings(window)
        self.choose_category(settings, '音源与输入')
        with patch('lingfeng.audio.midi_input.devices', return_value=[(3, 'Test MIDI keyboard')]):
            for title, kind in (('音源与音色…', SoundSettingsDialog), ('MIDI 键盘输入…', MidiInputDialog)):
                QTest.mouseClick(self.setting_button(settings, QPushButton, title), Qt.MouseButton.LeftButton)
                editor = settings.editor
                self.assertIsInstance(editor, kind)
                self.assertTrue(editor.isVisible())
                self.assertIs(editor.window(), settings)
                if kind is MidiInputDialog:
                    self.assertEqual(editor.device.currentText(), 'Test MIDI keyboard')
                else:
                    self.assertEqual(sorted(editor.fields), ['chords', 'drums', 'instrument', 'melody'])
                editor.reject()
                self.assertIsNone(settings.editor)
                self.assertTrue(self.setting_button(settings, QPushButton, title).isVisible())

    def test_embedded_dynamics_can_apply_cancel_and_close(self):
        window = self.window()
        dialog = self.open_settings(window)
        self.choose_category(dialog, '播放与音符')
        for apply, value in [(True, 57), (False, 63)]:
            self.setting_button(dialog, QPushButton, '音符与力度…').click()
            editor = dialog.editor
            editor.melody_velocity.setValue(value)
            if apply:
                editor.accept()
            else:
                editor.reject()
            self.assertIsNone(dialog.editor)
            self.assertEqual(load_preferences(self.user_data)['default_velocities']['melody'], 57)
        self.setting_button(dialog, QPushButton, '音符与力度…').click()
        dialog.close()
        self.assertIsNone(window.settings_dialog)

    def test_nested_progression_editor_returns_to_its_list(self):
        from lingfeng.ui.progression_dialogs import ProgressionEntryDialog
        window = self.window()
        settings = self.open_settings(window)
        self.choose_category(settings, '和弦')
        self.setting_button(settings, QPushButton, '管理和弦进行…').click()
        manager = settings.editor
        manager.add_button.click()
        self.assertIsInstance(settings.editor, ProgressionEntryDialog)
        self.assertIs(settings.editor.window(), settings)
        settings.editor.reject()
        self.assertIs(settings.editor, manager)
        self.assertTrue(manager.isVisible())
        manager.add_button.click()
        settings.close()
        self.assertIsNone(window.settings_dialog)

    def test_long_page_scrolls_to_last_control_and_short_page_resets_in_both_themes(self):
        w = self.window()
        long_page = w.settings_menu.addMenu('Long page')
        for index in range(32):
            option = long_page.addAction(f'Option {index + 1}')
            option.setCheckable(True)
        lightness = []
        for style in ('light', 'dark'):
            self.action(w.view_menu, '外观', '浅色' if style=='light' else '深色').trigger()
            dialog = self.open_settings(w)
            dialog.resize(595, 425)
            self.choose_category(dialog, 'Long page')
            APP.processEvents()
            lightness.append(dialog.palette().window().color().lightness())
            bar = dialog.scroll.verticalScrollBar()
            self.assertGreater(bar.maximum(), 0)
            bar.setValue(bar.maximum())
            last = self.setting_button(dialog, QCheckBox, 'Option 32')
            self.assertTrue(dialog.scroll.viewport().rect().contains(last.mapTo(dialog.scroll.viewport(), last.rect().center())))
            was_checked = option.isChecked()
            QTest.mouseClick(last, Qt.MouseButton.LeftButton)
            self.assertNotEqual(option.isChecked(), was_checked)
            self.choose_category(dialog, '语言 / Language')
            APP.processEvents()
            bar = dialog.scroll.verticalScrollBar()
            self.assertEqual((bar.value(), bar.maximum()), (0, 0))
            buttons = dialog.findChild(QDialogButtonBox)
            close = buttons.button(QDialogButtonBox.StandardButton.Close)
            self.assertTrue(dialog.rect().contains(close.mapTo(dialog, close.rect().center())))
            QTest.mouseClick(close, Qt.MouseButton.LeftButton)
            self.assertIsNone(w.settings_dialog)
        self.assertGreater(lightness[0], lightness[1])

    def test_combined_dialog_cancel_preserves_defaults_and_presets(self):
        chord_preferences.load_preferences({'default_velocities': {'melody': 41, 'harmony': 83},
                                            'quick_chord_qualities': ['m', 'maj9']})
        velocity.set_options([45, 81, 119])
        before = chord_preferences.settings_dict(); presets = velocity.options()
        with patch('lingfeng.ui.velocity_dialog.detect_options') as detect:
            dialog = DynamicsSettingsDialog(presets, dict(device='default', program=0))
            self.addCleanup(dialog.close)
            self.assertFalse(hasattr(dialog, 'bass_velocity'))
            self.assertEqual((dialog.melody_velocity.value(), dialog.chord_velocity.value()), (41, 83))
            self.assertEqual(dialog.instrument_velocity.value(), 41)
            dialog.melody_velocity.setValue(27); dialog.instrument_velocity.setValue(56); dialog.chord_velocity.setValue(111)
            dialog.values.setText('32, 96, 127'); dialog.reject()
            detect.assert_not_called()
        self.assertEqual(chord_preferences.settings_dict(), before)
        self.assertEqual(velocity.options(), presets)

    def test_main_window_confirm_saves_all_dynamics_and_restart_keeps_qualities(self):
        save_preferences(self.user_data, {'default_velocities': {'melody': 48, 'harmony': 79},
                                         'quick_chord_qualities': ['maj9', 'm', '7'],
                                         'chord_velocity_options': [40, 80, 120]})
        with patch('lingfeng.ui.velocity_dialog.detect_options', side_effect=AssertionError('Detection must be requested')):
            window = self.window()
            dialog = DynamicsSettingsDialog(velocity.options(), window.project.audio['chords'])
            self.addCleanup(dialog.close)
            dialog.melody_velocity.setValue(51); dialog.instrument_velocity.setValue(68); dialog.chord_velocity.setValue(103)
            dialog.values.setText('35, 75, 115')
            with patch.object(dialog, 'exec', return_value=QDialog.DialogCode.Accepted), \
                    patch('lingfeng.ui.velocity_dialog.DynamicsSettingsDialog', return_value=dialog):
                window.velocity_preferences()
            saved = load_preferences(self.user_data)
            self.assertEqual(saved['default_velocities'], {'melody': 51, 'instrument': 68, 'harmony': 103})
            self.assertEqual(saved['chord_velocity_options'], [35, 75, 115])
            self.assertEqual(saved['quick_chord_qualities'], ['maj9', 'm', '7'])
            window.close(); chord_preferences.load_preferences({}); velocity.set_options(None)
            reopened = self.window()
        self.assertEqual(chord_preferences.settings_dict(), {
            'default_velocities': {'melody': 51, 'instrument': 68, 'harmony': 103},
            'quick_chord_qualities': ['maj9', 'm', '7']})
        self.assertEqual(velocity.options(), [35, 75, 115])
        dialog.values.setText('1, 2, 3'); dialog.chord_velocity.setValue(22)
        with patch.object(dialog, 'exec', return_value=QDialog.DialogCode.Rejected), \
                patch.object(dialog, 'value', side_effect=AssertionError('Cancelled values must not be read')), \
                patch('lingfeng.ui.velocity_dialog.DynamicsSettingsDialog', return_value=dialog), \
                patch.object(reopened, 'save_preferences') as save:
            reopened.velocity_preferences(); save.assert_not_called()
        self.assertEqual(load_preferences(self.user_data), saved)
        self.assertEqual(velocity.options(), [35, 75, 115])

    def test_compact_dynamics_keeps_buttons_visible_and_scrolls_to_long_detection_results(self):
        from lingfeng.ui.fonts import ensure_fonts
        ensure_fonts(); self.addCleanup(APP.setFont, APP.font())
        APP.setFont(QFont('Microsoft YaHei', 9)); i18n.set_language('en')
        dialog = DynamicsSettingsDialog([32, 64, 96], dict(device='default', program=0))
        self.addCleanup(dialog.close)
        dialog.resize(520, 500); dialog.show(); APP.processEvents()
        report = {'options': [32, 64, 96], 'bands': [(value, value) for value in range(1, 128)]}
        with patch('lingfeng.ui.velocity_dialog.detect_options', return_value=report):
            dialog.detect_button.click()
        QTest.qWait(30)
        self.assertIn('127', dialog.notice.text())
        self.assertEqual(dialog.value()['chord_velocity_options'], [32, 64, 96])
        for label in dialog.findChildren(QLabel):
            if label.isVisible() and label.hasHeightForWidth():
                self.assertGreaterEqual(label.height() + 1, label.heightForWidth(label.width()), label.text())
        scroll = dialog.scroll; bar = scroll.verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        bottom_label = next(label for label in dialog.findChildren(QLabel)
                            if label.text().startswith('Sampled instruments'))
        bar.setValue(bar.maximum()); APP.processEvents()
        bottom = bottom_label.mapTo(scroll.viewport(), bottom_label.rect().bottomLeft())
        self.assertTrue(scroll.viewport().rect().contains(bottom))
        for button in dialog.buttons.buttons():
            rect = button.rect().translated(button.mapTo(dialog, QPoint()))
            self.assertTrue(dialog.rect().contains(rect)); self.assertTrue(button.isVisible())
        self.assertIsNotNone(dialog.buttons.button(QDialogButtonBox.StandardButton.Ok))
        self.assertIsNotNone(dialog.buttons.button(QDialogButtonBox.StandardButton.Cancel))

    def test_quality_confirmation_does_not_reset_saved_dynamics(self):
        save_preferences(self.user_data, {'default_velocities': {'melody': 39, 'instrument': 55, 'harmony': 108},
                                         'chord_velocity_options': [34, 71, 113]})
        window = self.window()
        dialog = ChordSettingsDialog(); self.addCleanup(dialog.close)
        dialog.set_all(False)
        first = dialog.list.item(0)
        from PySide6.QtCore import Qt
        first.setCheckState(Qt.CheckState.Checked)
        chosen = dialog.value()['quick_chord_qualities']
        self.assertFalse(hasattr(dialog, 'chord_velocity'))
        with patch.object(dialog, 'exec', return_value=QDialog.DialogCode.Accepted), \
                patch('lingfeng.ui.chord_settings_dialog.ChordSettingsDialog', return_value=dialog):
            window.chord_preferences()
        saved = load_preferences(self.user_data)
        self.assertEqual(saved['default_velocities'], {'melody': 39, 'instrument': 55, 'harmony': 108})
        self.assertEqual(saved['chord_velocity_options'], [34, 71, 113])
        self.assertEqual(saved['quick_chord_qualities'], chosen)


if __name__ == '__main__':
    unittest.main()
