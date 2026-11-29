from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from lingfeng.audio.events import AUDITION_CHANNELS
from lingfeng.audio.midi_import import apply_midi, project_from_midi, read_midi
from lingfeng.audio.transport import Transport
from lingfeng.music.drums import DrumBlock, DrumHit
from lingfeng.music.model import Project


class DrumMidiTests(unittest.TestCase):
    def read_smf(self, events):
        data = events + bytes([0,255,47,0])
        header = b'MThd' + struct.pack('>IHHH',6,0,1,960)
        with TemporaryDirectory() as folder:
            file = Path(folder)/'GM.mid'
            file.write_bytes(header + b'MTrk' + len(data).to_bytes(4,'big') + data)
            return read_midi(file)

    def test_gm_channel_ten_separates_from_pitched_notes_in_type_zero(self):
        data = self.read_smf(bytes([0,0x90,60,75, 0,0x99,36,102, 120,0x89,36,0,
                                    0,0x99,37,73, 0,0x89,37,0, 120,0x80,60,0]))
        mapping = data.default_mapping()
        self.assertEqual(mapping, dict(melody=[0], instrument=[], chords=[], drums=[1]))
        project = project_from_midi(data,mapping)
        self.assertEqual([(n.start,n.pitch,n.velocity) for n in project.notes], [(0,60,75)])
        self.assertEqual([(n.start,n.duration,n.pitch,n.velocity) for n in project.drum_hits()],
                         [(0,120,36,102),(120,1,37,73)])
        self.assertEqual(project_from_midi(data,{'melody':[0]}).drum_blocks, [])

    def test_drum_only_smf_defaults_to_kit_and_overwrite_preserves_neighboring_blocks(self):
        data = self.read_smf(bytes([0,0x99,36,88,120,0x89,36,0]))
        self.assertEqual(data.default_mapping(), dict(melody=[], instrument=[], chords=[], drums=[0]))
        project = Project()
        project.put_drum_block(DrumBlock(0,3840))
        apply_midi(project,data,[0],'drums',960)
        self.assertEqual([(b.start,b.end) for b in project.drum_blocks], [(0,960),(960,1080),(1080,3840)])
        self.assertEqual([(n.start,n.pitch,n.velocity) for n in project.drum_hits() if 960<=n.start<1080],
                         [(960,36,88)])

    def test_import_dialog_exposes_percussion_source_and_can_omit_it(self):
        import os
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from lingfeng.ui.import_dialog import MidiImportDialog
        app=QApplication.instance() or QApplication([])
        data=self.read_smf(bytes([0,0x99,36,88,120,0x89,36,0]))
        dialog=MidiImportDialog(Project(),data)
        try:
            self.assertEqual(dialog.mapping(),data.default_mapping())
            dialog.sources['drums'].item(0).setCheckState(Qt.CheckState.Unchecked)
            self.assertEqual(dialog.mapping()['drums'],[])
            self.assertFalse(dialog.confirm.isEnabled())
        finally:
            dialog.close()

    def test_selected_audition_uses_clipped_bar_phase_velocities_and_cancels_stale_callbacks(self):
        transport = Transport()
        transport.synth = MagicMock()
        project = Project(bpm=120)
        hits = [DrumHit(0,36,77,240),DrumHit(960,37,101,240)]
        first = project.put_drum_block(DrumBlock(480,960,hits=hits))
        next_bar = project.put_drum_block(DrumBlock(3840,480,hits=hits))
        callbacks = []
        def later(ms,obj,callback):
            callbacks.append((ms,callback))
        with patch('lingfeng.audio.transport.QTimer.singleShot',side_effect=later), \
                patch('lingfeng.audio.transport.time.monotonic',return_value=1):
            transport.audition_drum_blocks(project,[next_bar,first])
        self.assertEqual([ms for ms,_ in callbacks], [250,375,500,625,750])
        ch = AUDITION_CHANNELS['drums']
        callbacks[0][1]();callbacks[1][1]();callbacks[2][1]()
        self.assertEqual([call.args for call in transport.synth.send.call_args_list],
                         [(0x90|ch,37,101),(0x80|ch,37),(0x90|ch,36,77)])
        transport.cancel_auditions()
        count = transport.synth.send.call_count
        for _,callback in callbacks:callback()
        self.assertEqual(transport.synth.send.call_count,count)
        transport.synth.send.assert_called_with(0x80|ch,36)
        transport.synth=None
