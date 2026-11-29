"""Audition a completed block-body click after distinguishing drags and double clicks."""
from time import monotonic

from PySide6.QtCore import QPointF, QTimer, Qt
from PySide6.QtWidgets import QApplication


class BlockClickAudition:
    def __init__(self,widget,play):
        self.play=play
        self.timer=QTimer(widget)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.finish)
        self.cancel()

    def cancel(self):
        self.timer.stop()
        self.block_id=None
        self.origin=None

    def press(self,block_id,pos):
        self.cancel()
        self.block_id=block_id
        self.origin=QPointF(pos)
        self.pressed_at=monotonic()

    def move(self,pos):
        if self.origin is not None and (pos-self.origin).manhattanLength()>=QApplication.startDragDistance():
            self.cancel()

    def release(self,pos,selection):
        if self.origin is None:return
        self.move(pos)
        if self.block_id not in selection:
            self.cancel()
            return
        self.origin=None
        self.held=monotonic()-self.pressed_at>=.32
        self.timer.start(QApplication.doubleClickInterval())

    def finish(self):
        block_id=self.block_id
        self.cancel()
        if block_id:self.play(block_id,self.held)
