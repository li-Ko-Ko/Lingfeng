import os
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter
from PySide6.QtWidgets import QApplication, QLabel

from lingfeng.music.model import DrumBlock, DrumHit, Project
from lingfeng.music.drums import render_hits
from lingfeng.platform.i18n import tr
from lingfeng.ui.drum_block_dialog import DrumBlockDialog
from lingfeng.ui.drum_thumbnail import DrumThumbnails, Thumbnail, paint_thumbnail, piece_color
from lingfeng.ui.main_window import MainWindow


APP=QApplication.instance() or QApplication([])


class DrumThumbnailTests(TestCase):
    def test_actual_multibar_performance_and_shared_piece_collection(self):
        first=DrumBlock(480,7680-480,'',hits=[DrumHit(0,36),DrumHit(960,38)],speed=2,
                        local_hits=[DrumHit(0,38,0),DrumHit(720,55,127)],fill='tom_pickup')
        last=DrumBlock(7680,3840,'',hits=[DrumHit(480,37,82)])
        project=Project(drum_blocks=[first,last])
        atlas=DrumThumbnails(project)
        notes=render_hits(project)
        for b in (first,last):
            dots=sorted((t,p,v) for p,row in atlas.blocks[b.id].rows.items() for t,v in row)
            self.assertEqual(dots,[(n.start,n.pitch,n.velocity) for n in notes if b.start<=n.start<b.end])
        self.assertNotIn((480,90),atlas.blocks[first.id].rows[38])
        self.assertIn((1200,127),atlas.blocks[first.id].rows[55])
        self.assertIn(50,atlas.pitches)
        self.assertEqual(atlas.pitches,tuple(sorted({n.pitch for n in notes},reverse=True)))
        no_fill=Thumbnail.from_block(project,replace(first,fill=None))
        preview=atlas.visible_pitches({55},{first.id:no_fill})
        self.assertNotIn(50,preview)
        self.assertNotIn(55,preview)
        self.assertIn(37,preview)
        project.drum_blocks=[last]
        self.assertFalse(atlas.matches(project))
        self.assertEqual(DrumThumbnails(project).pitches,(37,))

    def test_dense_clipped_events_and_subpixel_block_stay_inside_the_card(self):
        rows={p:[(t,127) for t in range(5000)] for p in (36,38,42)}
        events=Thumbnail(rows)
        image=QImage(50,30,QImage.Format.Format_ARGB32)
        white=QColor('white')
        image.fill(white)
        calls=[]
        def x_at(tick):
            calls.append(tick)
            return 8+tick*.0001
        painter=QPainter(image)
        paint_thumbnail(painter,QRectF(7.8,2,1.1,24),events,(42,38,36),x_at,2990,3010,False)
        self.assertLess(len(calls),450)
        calls.clear()
        paint_thumbnail(painter,QRectF(7.8,2,1.1,24),events,(42,38,36),x_at,2990,3010,False)
        painter.end()
        self.assertLessEqual(len(calls),4)
        painted={(x,y) for x in range(50) for y in range(30) if image.pixelColor(x,y)!=white}
        self.assertEqual({x for x,y in painted},{8})
        self.assertGreater(len({y for x,y in painted}),3)

    def test_both_lanes_align_shared_rows_and_leave_unplayed_cells_empty(self):
        first=DrumBlock(0,3840,'',hits=[DrumHit(480,38,127),DrumHit(960,36,127)])
        second=DrumBlock(3840,3840,'',hits=[DrumHit(480,38,127),DrumHit(960,46,127)])
        project=Project(drum_blocks=[first,second])
        with patch.object(MainWindow,'save_preferences'):
            window=MainWindow(project)
            self.addCleanup(lambda:window.deleteLater())
            window.resize(1200,760)
            window.show();window.timer.stop();window.autosave.stop()
            window.chord_lane.show_track(1)
            window.open_drum_roll(first.id)
            window.thumbnail_hidden_pitches=set()
            APP.processEvents()
            main=window.drum_lane
            floating=window.drum_window.arrangement.lane
            self.assertIs(main.thumbnails(),floating.thumbnails())
            try:
                for theme in ('light','dark'):
                    window.set_theme(theme)
                    for lane in (main,floating):
                        lane.selected={second.id}
                        image=lane.grab().toImage()
                        def pixel(block,offset,pitch):
                            rect=lane.rect_for(block)
                            row=(46,38,36).index(pitch)
                            y=round(rect.top()+2+(row+.5)*(rect.height()-4)/3)
                            return image.pixelColor(round(lane.lane.x_at(block.start+offset))+1,y)
                        for b in (first,second):
                            bright=theme=='dark' or b.id==second.id
                            self.assertEqual(pixel(b,480,38),piece_color(38,bright))
                        self.assertNotEqual(pixel(first,960,46),piece_color(46,theme=='dark'))
                        self.assertNotEqual(pixel(second,960,36),piece_color(36,True))
                        self.assertEqual(pixel(second,960,46),piece_color(46,True))
                        point=lane.rect_for(first).center()
                        hover=QMouseEvent(QEvent.Type.MouseMove,point,QPointF(lane.mapToGlobal(point.toPoint())),
                                          Qt.MouseButton.NoButton,Qt.MouseButton.NoButton,Qt.KeyboardModifier.NoModifier)
                        APP.sendEvent(lane,hover)
                        self.assertIn(tr('自定义鼓型'),lane.toolTip())
                panel=DrumBlockDialog(project,first,window)
                self.assertTrue(panel.bars.isEnabled() and panel.patterns.isEnabled())
                labels=[widget.text() for widget in panel.findChildren(QLabel)]
                self.assertNotIn(tr('识别鼓型'),labels)
                self.assertNotIn(tr('识别加花'),labels)
                panel.deleteLater()
            finally:
                window.set_theme('light')
                window.dirty=False
                window.close()
