"""Route external file drops from the main editor and its floating panes."""
from os.path import isfile
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QApplication, QWidget

from lingfeng.ui.panes import FloatingPane


FILE_TYPES = {
    '.lfs': 'project', '.leadsheet': 'project',
    '.mid': 'midi', '.midi': 'midi', '.abc': 'abc',
    '.musicxml': 'musicxml', '.xml': 'musicxml', '.mxl': 'musicxml',
    '.zip': 'sound_pack',
}
DRAG_EVENTS = (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop)


class FileDropFilter(QObject):
    def eventFilter(self, widget, event):
        kind = event.type()
        if kind not in DRAG_EVENTS or not isinstance(widget, QWidget):
            return False
        owner = self.parent()
        window = widget.window()
        if window is not owner and not (isinstance(window, FloatingPane) and window.owner is owner):
            return False
        if event.source() is not None or not event.mimeData().hasUrls():
            return False

        # Consume external URI drops even over text fields, where Qt would
        # otherwise insert a rejected filename into the user's lyrics.
        event.ignore()
        urls = event.mimeData().urls()
        if (QApplication.activeModalWidget() is not None or len(urls) != 1
                or not urls[0].isLocalFile() or not event.possibleActions() & Qt.DropAction.CopyAction):
            return True
        path = Path(urls[0].toLocalFile())
        if path.suffix.lower() not in FILE_TYPES:
            return True
        if kind != QEvent.Type.DragMove and not isfile(path):
            return True

        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        if kind == QEvent.Type.Drop:
            # End the native drag before entering a modal import or save dialog.
            QTimer.singleShot(0, owner, lambda: owner.handle_file_drop(path))
        return True
