"""Exercise file-manager drops through Qt, including editor child widgets."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from lingfeng.audio.midi import export_midi
from lingfeng.music.abc_export import write_abc
from lingfeng.music.model import Context, Measure, Note, Project
from lingfeng.music.musicxml_export import export_musicxml
from lingfeng.ui.abc_import_dialog import AbcImportDialog
from lingfeng.ui.import_dialog import MidiImportDialog
from lingfeng.ui.main_window import MainWindow
from lingfeng.ui.musicxml_import_dialog import MusicXmlImportDialog
from lingfeng.ui.sound_library import SoundLibraryDialog


APP = QApplication.instance() or QApplication([])
COPY = Qt.DropAction.CopyAction
MOVE = Qt.DropAction.MoveAction


def file_urls(*paths):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
    return mime


class FileDropTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory(dir='tmp'))).resolve()
        self.enterContext(patch('lingfeng.ui.main_window.user_data_dir', return_value=self.folder))
        self.enterContext(patch.object(MainWindow, 'save_preferences'))
        self.file_picker = self.enterContext(patch.object(QFileDialog, 'getOpenFileName', return_value=('', '')))
        self.warning = self.enterContext(patch.object(QMessageBox, 'warning'))
        self.window = MainWindow(Project(title='Draft', measures=[Measure()], contexts=[Context(0, 3840)],
                                         notes=[Note(0, 480, 60)]))
        self.window.timer.stop()
        self.window.autosave.stop()
        self.window.show()
        APP.processEvents()

    def tearDown(self):
        self.window.dirty = False
        self.window.close()
        self.window.deleteLater()
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        APP.processEvents()
        self.file_picker.assert_not_called()

    def send_drop(self, target, mime):
        point = QPoint(5, 5)
        args = (COPY | MOVE, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
        for event in (QDragEnterEvent(point, *args), QDragMoveEvent(point, *args), QDropEvent(QPointF(point), *args)):
            APP.sendEvent(target, event)
            self.assertTrue(event.isAccepted(), event.type())
            self.assertEqual(event.dropAction(), COPY)
        APP.processEvents()

    def test_project_cancel_then_open(self):
        draft = self.window.project
        self.window.dirty = True
        for suffix in ('.LFS', '.leadsheet'):
            with self.subTest(suffix=suffix):
                path = self.folder / ('带 空格' + suffix)
                Project(title=suffix).save(path)
                contents = path.read_bytes()
                with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Cancel):
                    self.send_drop(self.window, file_urls(path))
                self.assertIs(self.window.project, draft)
                with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Discard):
                    self.send_drop(self.window, file_urls(path))
                self.assertEqual(self.window.project.title, suffix)
                self.assertEqual(self.window.path, path)
                self.assertFalse(self.window.dirty)
                self.assertEqual(path.read_bytes(), contents)
                draft = self.window.project
                self.window.dirty = True
        self.warning.assert_not_called()

    def test_import_dialogs_cancel_then_insert_and_undo(self):
        source = Project(notes=[Note(0, 480, 67)], measures=[Measure()], contexts=[Context(0, 3840)])
        before = self.window.project.to_dict()
        formats = (
            ('.ABC', write_abc, AbcImportDialog),
            ('.mid', export_midi, MidiImportDialog),
            ('.MIDI', export_midi, MidiImportDialog),
            ('.musicxml', export_musicxml, MusicXmlImportDialog),
            ('.xml', export_musicxml, MusicXmlImportDialog),
            ('.MXL', export_musicxml, MusicXmlImportDialog),
        )
        for suffix, write, dialog in formats:
            with self.subTest(suffix=suffix):
                path = self.folder / ('练习' + suffix)
                write(source, path)
                contents = path.read_bytes()
                with patch.object(dialog, 'exec', return_value=QDialog.DialogCode.Rejected) as rejected:
                    self.send_drop(self.window, file_urls(path))
                rejected.assert_called_once()
                self.assertEqual(self.window.project.to_dict(), before)
                with patch.object(dialog, 'exec', return_value=QDialog.DialogCode.Accepted):
                    self.send_drop(self.window, file_urls(path))
                self.assertEqual(self.window.project.title, 'Draft')
                self.assertEqual(len(self.window.project.measures), 2)
                self.assertIn(67, [note.pitch for note in self.window.project.notes])
                self.window.undo()
                self.assertEqual(self.window.project.to_dict(), before)
                self.assertEqual(path.read_bytes(), contents)
        self.warning.assert_not_called()

    def test_editor_and_floating_children_route_to_the_same_window(self):
        path = self.folder / 'source.abc'
        path.touch()
        self.window.switch_workspace('score')
        self.window.show_score_panel('lyrics')
        APP.processEvents()
        editor = self.window.lyric_panel.text
        lyrics = editor.toPlainText()
        with patch.object(self.window, 'handle_file_drop') as handle:
            self.send_drop(editor.viewport(), file_urls(path))
            handle.assert_called_once_with(path)
            self.assertEqual(editor.toPlainText(), lyrics)
            self.window.set_melody_floating(1, True)
            APP.processEvents()
            handle.reset_mock()
            self.send_drop(self.window.melody_floats[1].roll.viewport(), file_urls(path))
            handle.assert_called_once_with(path)

    def test_rejects_non_file_and_unsupported_drops(self):
        project = self.folder / 'a.lfs'
        project.touch()
        directory = self.folder / 'folder.mid'
        directory.mkdir()
        for filename in ('audio.mp3', 'sheet.pdf'):
            (self.folder / filename).touch()
        remote = QMimeData()
        remote.setUrls([QUrl('https://example.test/x.mid')])
        for mime in (remote, file_urls(directory), file_urls(project, project), file_urls(self.folder / 'missing.lfs'),
                     file_urls(self.folder / 'audio.mp3'), file_urls(self.folder / 'sheet.pdf')):
            with self.subTest(urls=mime.urls()):
                event = QDragEnterEvent(QPoint(5, 5), COPY, mime, Qt.MouseButton.LeftButton,
                                        Qt.KeyboardModifier.NoModifier)
                APP.sendEvent(self.window, event)
                self.assertFalse(event.isAccepted())

    def test_zip_install_requires_confirmation(self):
        path = self.folder / 'sound.ZIP'
        path.touch()
        with (
            patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.No) as confirm,
            patch.object(SoundLibraryDialog, 'start_install') as install,
            patch.object(SoundLibraryDialog, 'exec', return_value=QDialog.DialogCode.Rejected),
        ):
            self.send_drop(self.window, file_urls(path))
            confirm.assert_called_once()
            install.assert_not_called()
            confirm.return_value = QMessageBox.StandardButton.Yes
            self.send_drop(self.window, file_urls(path))
            install.assert_called_once_with(path)
