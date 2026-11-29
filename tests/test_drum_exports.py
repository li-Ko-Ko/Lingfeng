from pathlib import Path
import json
import sys
import threading
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from zipfile import ZipFile

import numpy as np

from lingfeng.audio import soundbanks
from lingfeng.audio.events import DRUM_CHANNEL, DRUM_DEVICE, window_events
from lingfeng.audio.exporting import offline_pcm
from lingfeng.audio.midi import event_list, export_daw_bundle, export_midi
from lingfeng.music.model import DrumBlock, DrumHit, Note, Project
from tests.test_music import read_midi


class DrumExportTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        # Use only the bundled melodic catalog. Its SF2 also contains bank 128.
        self.bank=Path(__file__).resolve().parents[1]/'synths'/'generaluser-gs'
        for name,value in (('default_root',lambda:self.folder), ('cache_path',lambda:self.folder/'index.json'),
                           ('_state',None), ('_identity',None)):
            context=patch.object(soundbanks,name,value)
            context.start()
            self.addCleanup(context.stop)
        soundbanks.rescan([self.bank],persist=False)
        self.project=Project(notes=[Note(0,960,64)])
        self.project.drum_volume=84
        hits=[DrumHit(0,36,113,240),DrumHit(240,37,62,150),DrumHit(960,38,99,120)]
        self.project.put_drum_block(DrumBlock(0,3840,hits=hits))

    def test_drum_only_range_exports_channel_ten_original_attacks_and_cc7(self):
        file=self.folder/'drums.mid'
        export_midi(self.project,file,'drums',start=120,end=1000)
        fmt,ppq,tracks=read_midi(file)
        self.assertEqual((fmt,ppq,len(tracks)),(1,960,2))
        track=tracks[1]
        self.assertEqual(track[-1][0],880)
        self.assertIn((0,0xb9,bytes([7,84])),track)
        self.assertEqual([(e[0],e[2][0],e[2][1]) for e in track if e[1]==0x99],
                         [(120,37,62),(840,38,99)])
        self.assertEqual([(e[0],e[2][0]) for e in track if e[1]==0x89],[(270,37),(880,38)])
        live=window_events(event_list(self.project),120,1000)
        self.assertEqual([(t,p) for t,on,ch,p,_ in live if on and ch==DRUM_CHANNEL],[(240,37),(960,38)])
        self.assertIn((120,1,0,64,92),live)

    def test_daw_drum_stem_uses_full_shared_timeline(self):
        for which in ('both','drums'):
            with self.subTest(which=which):
                path=self.folder/'stems.zip'
                export_daw_bundle(self.project,path,which)
                with ZipFile(path) as archive:
                    self.assertIn('04_Drums.mid',archive.namelist())
                    timeline=json.loads(archive.read('timeline.json'))
                    self.assertIn(dict(name='Drums',role='drums',channel=10),timeline['tracks'])
                    self.assertEqual(timeline['volumes_cc7']['drums'],84)
                    self.assertEqual(timeline['end_tick'],self.project.end)
                    self.assertEqual(archive.read('04_Drums.mid'),export_midi(self.project,None,'drums'))
                    if which=='drums':
                        self.assertEqual(archive.read('00_Full.mid'),archive.read('04_Drums.mid'))
                        self.assertNotIn('01_Melody.mid',archive.namelist())

    def test_fallback_credits_identify_the_soundfont_actually_used(self):
        packs=soundbanks.registry()['packs']
        self.assertNotIn('generaluser-gs-drums',packs)
        resolved=soundbanks.pack(DRUM_DEVICE)
        self.assertEqual(Path(resolved['path']),self.bank)
        self.assertEqual(resolved['presets'][0]['bank'],128)
        credits=soundbanks.credits_text(self.project,'drums',0,960,'offline')
        self.assertIn('Standard 1',credits)
        self.assertIn('Pack: generaluser-gs '+resolved['version'],credits)
        self.assertIn((self.bank/'GeneralUser-GS-LICENSE.txt').read_text('utf-8').strip(),credits)
        self.assertNotIn('Pack: generaluser-gs-drums',credits)
        self.assertFalse(soundbanks.export_instruments(self.project,'drums',48,100))

    def test_shared_rhythm_tab_selects_a_real_bank_128_program_and_restores_it(self):
        from lingfeng.ui.sound_dialog import SoundSettingsDialog
        from lingfeng.ui.audio_loading import AudioLoadingDialog
        from lingfeng.platform.i18n import tr
        from PySide6.QtWidgets import QWidget
        parent=QWidget();parent.project=self.project
        self.addCleanup(parent.deleteLater)
        original=self.project.to_dict()
        with patch('lingfeng.audio.routing.midi_devices',return_value=[]):
            dialog=SoundSettingsDialog(self.project.audio,parent)
        try:
            self.assertEqual(dialog.track_tabs.tabText(3),tr('节奏'))
            device,kit=dialog.fields['drums']
            self.assertEqual(device.count(),1)
            self.assertEqual(device.currentData(),DRUM_DEVICE)
            self.assertEqual([kit.itemData(i) for i in range(kit.count())],
                             [0,1,2,8,16,24,25,26,32,40,48,56,127])
            kit.setCurrentIndex(kit.findData(24))
            dialog.gain_fields['drums'].setValue(-4.5)
            spec=dict(device=DRUM_DEVICE, program=24, gain_db=-4.5)
            self.assertEqual(dialog.value()['drums'],spec)
            with patch.object(AudioLoadingDialog,'open_router',return_value=Mock()) as opener:
                dialog.preview('drums')
                opener.assert_called_once_with({'drums':spec},dialog)
                opener.return_value.send.assert_any_call(0x9a,36,90)
            self.project.audio=dialog.value()
            dialog.accept()
            self.assertEqual(Project().audio_for('drums'),spec)
            path=self.folder/'kit.lfs'
            self.project.save(path)
            self.assertEqual(Project.load(path).audio_for('drums'),spec)
            self.assertEqual(Project.from_dict(original).audio_for('drums'),dict(device=DRUM_DEVICE,program=0))
            file=self.folder/'kit.mid';export_midi(self.project,file,'drums')
            self.assertIn((0,0xc9,bytes([24])),read_midi(file)[2][1])
            self.assertIn('Electronic',soundbanks.credits_text(self.project,'drums',0,960,'offline'))
        finally:
            dialog.close()

    def test_selected_kit_reaches_playback_and_audition_channels_with_its_gain(self):
        from lingfeng.audio.routing import MidiRouter
        from lingfeng.audio.transport import Transport
        spec=dict(device=DRUM_DEVICE,program=40,gain_db=2.5)
        self.project.audio['drums']=spec
        transport=Transport()
        self.addCleanup(transport.close)
        transport.router_opener=Mock(return_value=Mock())
        transport.configure(self.project.audio);transport.open(drums=True)
        self.assertEqual(transport.router_opener.call_args.args[0]['drums'],spec)
        with patch('lingfeng.audio.routing.midi_devices',return_value=[]), \
                patch('lingfeng.audio.synthesis.NativeSynth') as native:
            router=MidiRouter({'drums':spec})
            try:
                native.assert_called_once_with({9:DRUM_DEVICE,10:DRUM_DEVICE},{9:40,10:40})
                native.return_value.set_source_gains.assert_called_once_with({9:2.5,10:2.5})
            finally:router.close()

    def test_optional_percussion_pack_reuses_saved_kit_program(self):
        separate=self.bank.parent/'generaluser-gs-drums'
        if not (separate/'synth.json').is_file():
            self.skipTest('Optional dedicated GeneralUser drum pack is not installed')
        kit=40
        self.project.audio['drums']=dict(device=DRUM_DEVICE,program=kit)
        self.assertEqual(soundbanks.instrument(kit,DRUM_DEVICE)['name_en'],'Brush')
        soundbanks.rescan([self.bank,separate],persist=False)
        sources=soundbanks.percussion_sources(soundbanks.installed_packs())
        self.assertEqual(set(sources),{DRUM_DEVICE})
        self.assertEqual(Path(sources[DRUM_DEVICE]['path']),separate)
        self.assertEqual(soundbanks.instrument(kit,DRUM_DEVICE)['bank'],128)
        self.assertIn('Pack: generaluser-gs-drums ',soundbanks.credits_text(self.project,'drums',0,960,'offline'))

    @unittest.skipUnless(sys.platform=='win32','Native bundled synth uses Windows DLLs')
    def test_bundled_generaluser_percussion_bank_renders_and_follows_mixer_volume(self):
        def render(volume):
            self.project.drum_volume=volume
            data=b''.join(offline_pcm(self.project,'drums',0,480,threading.Event(),lambda _:None))
            return np.frombuffer(data,dtype='<i2').astype(np.float64)
        full=render(126)
        quiet=render(42)
        self.assertGreater(np.max(np.abs(full)),100)
        self.assertAlmostEqual(np.linalg.norm(quiet)/np.linalg.norm(full),1/3,delta=.005)
        self.assertFalse(render(0).any())
        self.project.audio['drums']=dict(device=DRUM_DEVICE,program=24)
        electronic=render(126)
        self.assertGreater(np.max(np.abs(electronic)),100)
        self.assertGreater(np.linalg.norm(electronic-full),np.linalg.norm(full)*.2)
