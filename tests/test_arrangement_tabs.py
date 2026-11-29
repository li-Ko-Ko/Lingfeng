"""Compare the painted chord/drum tab rail with the melody tab rail."""
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from lingfeng.ui.fonts import ensure_fonts
from lingfeng.ui.piano_roll import CHORD_LANE_DEFAULT_HEIGHT, KEY_W
from lingfeng.ui.theme import PANEL_RAISED, PANEL_SURFACES, apply_theme, is_dark
from lingfeng.ui.workspace_tabs import WorkspaceTabBar


APP = QApplication.instance() or QApplication([])


class ArrangementTabTests(unittest.TestCase):
    def setUp(self):
        ensure_fonts()
        self.addCleanup(apply_theme, is_dark())

    def bar(self, stacked, dark, labels):
        bar = WorkspaceTabBar(stacked=stacked)
        self.addCleanup(bar.close)
        if stacked:
            bar.setFixedWidth(KEY_W)
        for label in labels:
            bar.addTab(label)
        palette = bar.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(PANEL_SURFACES[dark]))
        bar.setPalette(palette)
        bar.setAutoFillBackground(True)
        bar.resize(bar.sizeHint())
        bar.show()
        APP.processEvents()
        return bar

    @staticmethod
    def capture(bar, active):
        bar.setCurrentIndex(active)
        bar.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, False)
        image = QImage(bar.size(), QImage.Format.Format_RGB32)
        bar.render(image)
        return image

    def compare_transition(self, horizontal, vertical, reference, image, x, y, offsets, rows):
        # Compare along the tab axis at corresponding distances from the outer
        # edge or the inner rail. The two controls have different track widths.
        for offset in offsets:
            for row in rows:
                a = reference.pixelColor(x + offset, row if row >= 0 else horizontal.height() + row)
                b = image.pixelColor(row if row >= 0 else vertical.width() + row, y + offset)
                self.assertLessEqual(max(abs(i-j) for i,j in zip(a.getRgb(), b.getRgb())), 4,
                                     (offset, row, a.name(), b.name()))

    def test_transposed_join_and_full_height_tab_faces_in_both_themes(self):
        for dark in (False, True):
            apply_theme(dark)
            horizontal = self.bar(False, dark, ('Melody 1', 'Melody 2'))
            vertical = self.bar(True, dark, ('和弦', '鼓组'))
            minimum = vertical.sizeHint().height()
            natural = max(minimum, CHORD_LANE_DEFAULT_HEIGHT)
            for height in sorted({minimum, natural, natural + 20}):
                vertical.resize(KEY_W, height)
                for active in (0, 1):
                    with self.subTest(dark=dark, height=height, active=active):
                        reference = self.capture(horizontal, active)
                        image = self.capture(vertical, active)
                        x = horizontal.tabRect(1).left()
                        y = vertical.tabRect(1).top()
                        self.compare_transition(horizontal, vertical, reference, image, x, y,
                                                range(-11,12), range(-11,0))
                        first, last = vertical.tabRect(0), vertical.tabRect(1)
                        self.assertEqual((first.top(),last.bottom()), (0,height-1))
                        self.assertLessEqual(abs(first.height()-last.height()),1)
                        # The outer face reaches the top or bottom. Its left
                        # corner curves away while the middle stays filled.
                        outer_y = 1 if active==0 else height-2
                        self.assertEqual(image.pixelColor(20,outer_y), QColor(PANEL_RAISED[dark]))
                        self.assertEqual(image.pixelColor(0,outer_y), QColor(PANEL_SURFACES[dark]))
                        # The active face extends across the neighbor's nominal
                        # click boundary, and covers the rail at the join.
                        side = 2 if active == 0 else -3
                        self.assertEqual(image.pixelColor(KEY_W-1, y+side), QColor(PANEL_RAISED[dark]))

    def test_full_width_hit_targets_and_horizontal_english_labels(self):
        for dark in (False, True):
            apply_theme(dark)
            bar = self.bar(True, dark, ('Chords', 'Drums'))
            for height in (bar.sizeHint().height(), bar.sizeHint().height()+22):
                bar.resize(KEY_W, height)
                for index in (1, 0):
                    with self.subTest(dark=dark, height=height, index=index):
                        rect = bar.tabRect(index)
                        self.assertEqual((rect.left(),rect.right()), (0, KEY_W-1))
                        for x in (0, KEY_W//2, KEY_W-1):
                            point = QPoint(x, rect.center().y())
                            self.assertEqual(bar.tabAt(point), index)
                            QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=point)
                            self.assertEqual(bar.currentIndex(), index)
                        image = self.capture(bar, index)
                        caption = bar.tabText(index)
                        bar.setTabText(index,'')
                        blank = self.capture(bar, index)
                        self.assertEqual(bar.tabRect(index), rect)
                        bar.setTabText(index, caption)
                        glyph = [(x,y) for x in range(KEY_W) for y in range(rect.top(),rect.bottom()+1)
                                 if image.pixel(x,y) != blank.pixel(x,y)]
                        self.assertTrue(glyph)
                        xs, ys = zip(*glyph)
                        self.assertGreater(max(xs)-min(xs), 2*(max(ys)-min(ys)))
                        self.assertLessEqual(abs(max(xs)+min(xs)-(KEY_W-1)), 4)
