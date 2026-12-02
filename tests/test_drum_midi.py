from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from lingfeng.audio.events import AUDITION_CHANNELS, DRUM_CHANNEL
from lingfeng.audio.midi import event_list
from lingfeng.audio.midi_import import apply_midi, project_from_midi, read_midi
from lingfeng.audio.transport import Transport
from lingfeng.music.drums import DrumBlock, DrumHit
from lingfeng.music.model import Note, Project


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

    def test_play_revise_and_recording_apply_the_current_drum_filter(self):
        project = Project(notes=[Note(0, 240, 42, 80)])
        project.put_drum_block(DrumBlock(0, 960, hits=[DrumHit(0, 36), DrumHit(0, 42)]))
        full = event_list(project)
        melody = [event for event in full if event[2] != DRUM_CHANNEL]
        kick = [event for event in full if event[2] == DRUM_CHANNEL and event[3] == 36]
        self.assertEqual(len(full), 6)
        self.assertEqual(len(kick), 2)
        transport = Transport()
        transport.router_opener = MagicMock(return_value=MagicMock())
        self.addCleanup(transport.close)
        transport.hidden_drum_pitches = frozenset({42})
        with patch('lingfeng.audio.transport.threading.Thread.start'):
            transport.play(project, loop=True)
        self.assertEqual(transport.loop_events, sorted(melody + kick))
        transport.hidden_drum_pitches = frozenset({36, 42})
        transport.revise(project)
        self.assertEqual(transport.pending_revision[0], melody)
        transport.refresh_recording(project)
        self.assertEqual(transport.loop_events, melody)
        transport.hidden_drum_pitches = frozenset()
        transport.revise(project)
        self.assertEqual(transport.pending_revision[0], full)
        transport.refresh_recording(project)
        self.assertEqual(transport.loop_events, full)

    def test_selected_block_preview_follows_pieces_and_direct_pitch_audition_still_sounds(self):
        project = Project()
        block = project.put_drum_block(DrumBlock(0, 960, hits=[DrumHit(0, 36), DrumHit(0, 42)]))
        transport = Transport()
        transport.synth = MagicMock()
        self.addCleanup(transport.close)
        transport.hidden_drum_pitches = frozenset({42})
        callbacks = []
        with patch('lingfeng.audio.transport.QTimer.singleShot',
                   side_effect=lambda ms, receiver, callback: callbacks.append((ms, callback))):
            transport.audition_drum_blocks(project, [block])
            for _, callback in sorted(callbacks, key=lambda item: item[0]):
                callback()
            messages = [call.args for call in transport.synth.send.call_args_list]
            channel = AUDITION_CHANNELS['drums']
            self.assertEqual([(msg[0], msg[1]) for msg in messages], [(0x90 | channel, 36), (0x80 | channel, 36)])
            transport.audition([42], role='drums')
            transport.synth.send.assert_called_with(0x90 | channel, 42, 80)
