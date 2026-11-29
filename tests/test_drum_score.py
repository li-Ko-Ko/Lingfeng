"""Percussion cues use the displayed time columns in screen and vector scores."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtGui import QImage,QPainter
from PySide6.QtWidgets import QApplication
from lingfeng.engraving.notation import PAPER_H,PAPER_W,ScoreLayout,export_pdf
from lingfeng.engraving.presentation import compression_candidate
from lingfeng.music.model import DrumBlock,DrumHit,Note,PPQ,Project
from lingfeng.ui.score_view import ScoreCanvas

APP=QApplication.instance() or QApplication([])


def drum_score(style='spatial'):
    p=Project()
    p.notation.update(style=style,per_line=1)
    p.notes=[Note(beat*PPQ,PPQ,60+beat) for beat in range(8)]
    p.drum_blocks=[
        DrumBlock(0,4*PPQ,hits=[DrumHit(0,35),DrumHit(0,36),DrumHit(PPQ,38),
            DrumHit(PPQ,37),DrumHit(3*PPQ//2,40),DrumHit(3*PPQ,42)]),
        DrumBlock(4*PPQ,4*PPQ,hits=[DrumHit(PPQ,49)])]
    return p


class DrumScoreTests(unittest.TestCase):
    def test_filtered_simultaneous_and_offbeat_cues_render_in_each_style(self):
        for style in ('spatial','compact','traditional'):
            with self.subTest(style=style):
                p=drum_score(style)
                layout=ScoreLayout(p)
                self.assertEqual(layout.drum_cues,{0:{0:{'大鼓'},PPQ:{'小鼓','鼓边'},3*PPQ//2:{'小鼓'}}})
                row=layout.systems[0]
                self.assertEqual(row.drum_rows,('大鼓','小鼓','鼓边'))
                self.assertFalse(layout.systems[1].drum_rows)
                image=QImage(PAPER_W,PAPER_H,QImage.Format.Format_ARGB32)
                painter=QPainter(image)
                try:layout.draw(painter,0)
                finally:painter.end()
                points,positions,*_=layout.bar_map(row,0,row.left,row.bar_widths[0])
                for tick,parts in layout.drum_cues[0].items():
                    cell=row.traditional_cells.get((0,tick))
                    x=round(row.left+sum(cell)/2 if cell else layout.interpolate(points,positions,tick))
                    for part in parts:
                        y=round(row.top+9+12*row.drum_rows.index(part))
                        self.assertLess(image.pixelColor(x,y).lightness(),190)
                p.notation['show_drums']=False
                hidden=ScoreLayout(p)
                self.assertFalse(hidden.drum_cues)
                self.assertGreater(row.height,hidden.systems[0].height)

    def test_rebuilding_cached_score_refreshes_drum_cues(self):
        project=drum_score()
        canvas=ScoreCanvas(project)
        self.addCleanup(canvas.close)
        canvas.resize(900,800);canvas.show();canvas.grab()
        self.assertTrue(canvas.page_cache)
        project.drum_blocks.clear()
        self.assertTrue(canvas.layout.drum_cues)
        canvas.rebuild(project)
        self.assertFalse(canvas.page_cache)
        self.assertFalse(canvas.layout.drum_cues)

    def test_repeats_respect_percussion_and_variations(self):
        p=Project()
        p.drum_blocks=[DrumBlock(0,8*PPQ)]
        self.assertIsNotNone(compression_candidate(p,[0,1]))
        p.drum_blocks=[DrumBlock(0,4*PPQ),DrumBlock(4*PPQ,4*PPQ,pattern='shuffle')]
        self.assertIsNone(compression_candidate(p,[0,1]))

    def test_piano_roll_guide_settings_do_not_change_score_pixels_or_cues(self):
        from lingfeng.ui.rhythm_guides import guide_preferences
        project=drum_score('traditional')
        canvas=ScoreCanvas(project)
        self.addCleanup(canvas.close)
        canvas.resize(900,900);canvas.show()
        canvas.rhythm_guides=guide_preferences({})
        paper=canvas.grab().toImage()
        self.assertEqual(canvas.layout.drum_cues[0][PPQ],{'小鼓','鼓边'})
        canvas.rhythm_guides['items'].append(dict(piece='gm42',enabled=True,color='#ff00ff'))
        canvas.page_cache.clear()
        self.assertEqual(canvas.grab().toImage(),paper)
        canvas.rhythm_guides['enabled']=False
        canvas.page_cache.clear()
        self.assertEqual(canvas.grab().toImage(),paper)

    def test_pdf_keeps_onset_cues_for_three_scored_pieces(self):
        project=drum_score()
        draw=ScoreLayout.draw_drum_cues
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(ScoreLayout,'draw_drum_cues',autospec=True,side_effect=draw) as paint:
                self.assertEqual(export_pdf(project,Path(folder)/'drums.pdf',[0]),1)
            self.assertTrue(paint.called)
            printed=paint.call_args.args[0]
            self.assertEqual(printed.drum_cues,{0:{0:{'大鼓'},PPQ:{'小鼓','鼓边'},3*PPQ//2:{'小鼓'}}})
