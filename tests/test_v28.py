"""Cross-key labels, bass actions, bar insertion and conservative edit scrolling."""
import copy,os,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from unittest.mock import patch
from PySide6.QtCore import Qt,QPoint,QPointF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QDialog
from lingfeng.music.model import Project, Chord, Note, Context, Measure, QUALITIES, PPQ
from lingfeng.music.chord_operations import change_chords, replace_bass, invert_chord, can_edit_chord_symbol, can_edit_chord_bass
from lingfeng.ui.dialogs import MarkerDialog
from lingfeng.ui.piano_roll import PianoRoll, KEY_W
from lingfeng.ui.main_window import MainWindow

APP=QApplication.instance() or QApplication([])

class MusicTests(unittest.TestCase):
    def test_implicit_transposition_and_incomplete_voicing_keep_upper_notes(self):
        chord=Chord(0,960,notes=[Note(0,960,p) for p in (64,67,72)],bass_unknown=True)
        project=Project(chords=[chord])
        change_chords(project,{chord.id},'root:5')
        self.assertEqual([n.pitch for n in chord.notes],[64,67,72])
        fragment=Chord(0,120,notes=[Note(0,120,64,89)])
        project.chords=[fragment]
        before=copy.deepcopy(fragment.notes)
        change_chords(project,{fragment.id},'inversion:2')
        self.assertEqual(fragment.notes,before)

    def test_bass_edit_requires_the_recognized_bass_class_in_both_ranges(self):
        from lingfeng.platform.chord_preferences import set_chord_scan_ranges, chord_scan_ranges
        self.addCleanup(set_chord_scan_ranges, chord_scan_ranges())
        cases = [
            ((38, 53, 57), False),       # D in the bass completes Dm, but no upper D.
            ((41, 62, 65, 69), True),    # Actual upper F is two octaves above the bass.
            ((38, 60, 64, 67), False),   # Nonchord D below a complete C major triad.
            ((33, 38, 50, 53, 57), True),# D-A bass pair, D present above.
            ((33, 38, 53, 57), False),   # Upper A alone does not confirm the root D.
            ((36, 38, 60, 64, 67), False),
            ((60, 64, 67), False),
        ]
        for pitches, allowed in cases:
            with self.subTest(pitches=pitches):
                c=Chord(0,960,notes=[Note(0,960,k) for k in pitches])
                # Neither an old saved root-position claim nor a stale unknown-bass flag decides.
                c.bass_unknown=allowed
                p=Project(chords=[c])
                saved=p.to_dict()
                saved['chords'][0].pop('bass_unknown',None)
                for row in (p,Project.from_dict(saved)):
                    block=row.chords[0]
                    self.assertTrue(can_edit_chord_symbol(block,row))
                    self.assertEqual(can_edit_chord_bass(block,row),allowed)
                    if not allowed:
                        before=copy.deepcopy(block)
                        for command in ('bass:7','inversion:2','root:5'):
                            change_chords(row,{block.id},command)
                            self.assertEqual(block,before)
        c=Chord(0,960,notes=[Note(0,960,p) for p in (38,41,45,65)])
        set_chord_scan_ranges((60,71,36,47))
        self.assertTrue(can_edit_chord_bass(c))
        replace_bass(c,2)
        self.assertEqual([n.pitch for n in c.notes],[38,41,45,62])
        set_chord_scan_ranges((24,35,48,71))
        self.assertFalse(can_edit_chord_bass(c))

    def test_unrecognized_or_marked_blocks_disallow_partial_symbol_commands(self):
        for pitches,marked,disabled in [([],False,False),([60,61],False,False),
                                         ([36,60,64,67],True,False),([36,60,64,67],False,True)]:
            with self.subTest(pitches=pitches,marked=marked,disabled=disabled):
                c=Chord(0,960,notes=[Note(0,960,k) for k in pitches],
                        marked=marked,recognition_disabled=disabled)
                p=Project(chords=[c]);before=copy.deepcopy(c)
                self.assertFalse(can_edit_chord_symbol(c,p))
                self.assertFalse(can_edit_chord_bass(c,p))
                for command in ('bass:7','inversion:2','root:5','quality:m'):
                    change_chords(p,{c.id},command)
                    self.assertEqual(c,before)
                change_chords(p,{c.id},'degree_chord:1:3')
                self.assertTrue(p.chords[0].notes)

    def test_upper_triad_menu_allows_only_quality_and_rebuilds_a_complete_chord(self):
        from lingfeng.music.meter import rescan_chord
        chord=Chord(0,960,notes=[Note(0,960,p,v) for p,v in ((60,64),(64,80),(67,96))])
        project=Project(chords=[chord])
        rescan_chord(project,chord)
        window=MainWindow(project)
        self.addCleanup(window.close)
        self.addCleanup(setattr,window,'dirty',False)
        chord=window.project.chord_at(0)
        self.assertEqual(chord.name,'C/?')
        before=window.project.to_dict()
        lane=window.chord_lane
        lane.editor.selected_chords={chord.id}
        menu=lane.context_menu(QPoint(round(lane.x_at(100)),18),preserve=True)
        for submenu in (menu.root_menu,menu.bass_menu,menu.inversion_menu):
            self.assertFalse(submenu.isEnabled())
        self.assertTrue(menu.quality_menu.isEnabled())
        next(a for a in menu.quality_menu.actions() if a.data()=='m').trigger()
        menu.close()
        rebuilt=window.project.chord_at(0)
        self.assertEqual((rebuilt.id,rebuilt.start,rebuilt.duration,rebuilt.name),
                         (chord.id,0,960,'Cm'))
        self.assertEqual([n.pitch for n in rebuilt.notes],[36,60,63,67])
        self.assertTrue(all(n.start==0 and n.duration==960 for n in rebuilt.notes))
        window.undo()
        self.assertEqual(window.project.to_dict(),before)

    def test_union_recognized_name_can_regenerate_a_root_position_quality(self):
        c=Chord(1920,1440,50,'m',bass=2,notes=[Note(50,200,p) for p in (38,65,69)])
        p=Project(chords=[c]);cid=c.id
        self.assertTrue(can_edit_chord_symbol(c,p))
        self.assertFalse(can_edit_chord_bass(c,p))
        change_chords(p,{cid},'quality:7')
        self.assertEqual((c.id,c.start,c.duration,c.root%12,c.quality,c.bass,c.bass_unknown),
                         (cid,1920,1440,2,'7',None,False))
        self.assertEqual([n.pitch for n in c.notes],[38,60,62,66,69])
        self.assertTrue(all((n.start,n.duration)==(0,1440) for n in c.notes))

    def test_twelve_basses_preserve_upper_voices_and_per_note_edits(self):
        for pc in range(12):
            p=Project();c=Chord(0,3840,quality='9',custom_rhythm=True);c.materialize()
            for i,n in enumerate(c.notes):n.velocity=70+i;n.flat=True
            upper=copy.deepcopy([n for n in c.notes if n.pitch!=min(x.pitch for x in c.notes)])
            p.chords=[c];change_chords(p,{c.id},'bass:'+str(pc));p.validate()
            self.assertEqual(min(n.pitch for n in c.notes)%12,pc)
            self.assertEqual([n for n in c.notes if n.pitch!=min(x.pitch for x in c.notes)],upper)
            self.assertEqual(c.bass,None if pc==0 else pc);self.assertTrue(c.custom_rhythm)
            self.assertEqual(c.quality,'9');self.assertEqual(c.root,48)

    def test_ninth_inversions_are_repeatable_bass_replacements(self):
        c=Chord(0,3840,quality='9')
        for i,pc in enumerate((0,4,7,10,2)):
            invert_chord(c,i);self.assertEqual(min(c.pitches)%12,pc)
            before=copy.deepcopy(c);invert_chord(c,i);self.assertEqual(c,before)
        c=Chord(0,3840,quality='m')
        with self.assertRaises(ValueError):invert_chord(c,3)
        with self.assertRaises(ValueError):replace_bass(c,12)

    def test_bulk_insert_cuts_once_keeps_later_music_and_markers(self):
        p=Project();p.notes=[Note(3000,2000,64),Note(5000,240,67)]
        p.chords=[Chord(0,7680)];p.set_context([[3840,p.end]],tonic=50,mode='Dorian')
        before=p.end;p.insert_measures(1,3,numerator=3,denominator=4,tonic=53,mode='Aeolian')
        self.assertEqual(len(p.measures),11);self.assertEqual(p.end,before+8640)
        self.assertEqual([(n.start,n.duration,n.pitch) for n in p.notes],[(3000,840,64),(12480,1160,64),(13640,240,67)])
        self.assertFalse(any(n.start<12480 and n.end>3840 for n in p.harmony_notes()))
        self.assertEqual((p.context_at(4000).tonic,p.context_at(12480).tonic),(53,50));p.validate()
        before=p.to_dict()
        for count in (0,-1,1000):
            with self.assertRaises(ValueError):p.insert_measures(0,count)
            self.assertEqual(before,p.to_dict())

class RollTests(unittest.TestCase):
    def setUp(self):
        self.p=Project();self.r=PianoRoll(self.p)
        for panel in ('chords','velocity','navigator'):self.r.set_panel(panel,False)
        self.r.resize(760,400);self.r.show();APP.processEvents();self.r.center_pitch(60)
    def tearDown(self):
        self.r.close();self.r.deleteLater();APP.processEvents()
    def select(self,notes):
        self.p.notes=notes;self.r.set_project(self.p);self.r.selected_ids={n.id for n in notes}
    def test_cross_key_label_uses_time_order_and_exact_end_boundary(self):
        self.p.contexts=[Context(0,3840,48),Context(3840,7680,56,'Aeolian'),Context(7680,self.p.end,58,'Dorian')]
        self.assertEqual(self.r.note_degree_label(60,0,9600),'1 (♯1, 3)')
        self.assertEqual(self.r.note_degree_label(60,0,3840),'1')
        self.assertEqual(self.r.note_degree_label(60,3840,9600),'♯1 (3)')
        self.p.contexts=[Context(0,3840),Context(3840,self.p.end)]
        self.assertEqual(self.r.note_degree_label(60,0,9600),'1')

    def test_vertical_follow_waits_for_last_visible_note_both_directions(self):
        r=self.r;self.select([Note(0,PPQ,60),Note(0,PPQ,48)]);r.center_pitch(60)
        before=r.verticalScrollBar().value();r.ensure_selection_visible(dy=-1);self.assertEqual(r.verticalScrollBar().value(),before)
        for n in self.p.notes:n.pitch-=14
        r.ensure_selection_visible(dy=-1)
        self.assertGreater(r.verticalScrollBar().value(),before)
        self.assertLessEqual(r.y_at(46)+r.row_height,r.viewport().height())
        before=r.verticalScrollBar().value();r.ensure_selection_visible(dy=-1);self.assertEqual(r.verticalScrollBar().value(),before)
        for n in self.p.notes:n.pitch+=35
        r.ensure_selection_visible(dy=1);self.assertGreaterEqual(r.y_at(69),r.ruler_height)

    def test_horizontal_follow_short_note_and_one_meter_beat(self):
        r=self.r;self.select([Note(0,4*PPQ,60),Note(5*PPQ,PPQ//4,64)])
        before=r.horizontalScrollBar().value();r.ensure_selection_visible(dx=1);self.assertEqual(before,r.horizontalScrollBar().value())
        for n in self.p.notes:n.start+=9*PPQ
        r.ensure_selection_visible(dx=1)
        self.assertAlmostEqual(r.x_at(9*PPQ)+r.zoom,r.viewport().width(),delta=1)
        r.horizontalScrollBar().setValue(1000)
        r.ensure_selection_visible(dx=-1)
        last=self.p.notes[-1];self.assertGreaterEqual(r.x_at(last.end)-last.duration/PPQ*r.zoom,KEY_W-1)
        r.horizontalScrollBar().setValue(0);self.p.measures[0]=Measure(4,8);self.p.contexts=[Context(0,self.p.end)]
        self.select([Note(PPQ,4*PPQ,60)]);r.zoom=600;r.update_ranges();r.ensure_selection_visible(dx=1)
        self.assertAlmostEqual(r.x_at(PPQ)+300,r.viewport().width(),delta=1)

    def test_drag_edges_scroll_slowly_and_release_stops(self):
        r=self.r;self.select([Note(PPQ,PPQ,60)])
        pos=QPoint(round(r.x_at(1440)),round(r.y_at(60)+r.row_height/2))
        edge=QPoint(r.viewport().width()-2,r.viewport().height()-2)
        QTest.mousePress(r.viewport(),Qt.MouseButton.LeftButton,pos=pos);QTest.mouseMove(r.viewport(),edge)
        self.assertTrue(r.edge_timer.isActive());before=(r.horizontalScrollBar().value(),r.verticalScrollBar().value())
        r.scroll_drag_edge()
        self.assertTrue(0<r.horizontalScrollBar().value()-before[0]<=12)
        self.assertTrue(0<r.verticalScrollBar().value()-before[1]<=8)
        self.assertTrue(r.previews)
        QTest.mouseRelease(r.viewport(),Qt.MouseButton.LeftButton,pos=edge)
        self.assertFalse(r.edge_timer.isActive());before=r.horizontalScrollBar().value();QTest.qWait(65)
        self.assertEqual(before,r.horizontalScrollBar().value())

    def test_hover_and_unmoved_press_never_scroll_escape_cancels_drag(self):
        r=self.r;self.select([Note(0,PPQ,60)])
        edge=QPoint(r.viewport().width()-2,r.viewport().height()-2);before=r.horizontalScrollBar().value()
        QTest.mouseMove(r.viewport(),edge);QTest.qWait(40);self.assertEqual(before,r.horizontalScrollBar().value())
        pos=QPoint(round(r.x_at(480)),round(r.y_at(60)+r.row_height/2))
        QTest.mousePress(r.viewport(),Qt.MouseButton.LeftButton,pos=pos);self.assertFalse(r.edge_timer.isActive())
        QTest.mouseMove(r.viewport(),edge);QTest.keyClick(r,Qt.Key.Key_Escape);self.assertFalse(r.edge_timer.isActive());self.assertIsNone(r.drag)
        QTest.mouseRelease(r.viewport(),Qt.MouseButton.LeftButton,pos=edge)

class InterfaceTests(unittest.TestCase):
    def setUp(self):
        self.save=patch.object(MainWindow,'save_preferences');self.save.start()
        self.w=MainWindow(Project());self.w.change_language('zh',False);self.w.show();self.w.resize(1200,900)
        self.w.timer.stop();self.w.autosave.stop()
        for b in self.w.mute_buttons.values():b.setChecked(True)
        APP.processEvents()
    def tearDown(self):
        self.w.dirty=False;self.w.close();self.w.deleteLater();APP.processEvents();self.save.stop()
    def test_hide_buttons_match_view_checkboxes_and_can_restore(self):
        w=self.w;track=w.roll.melody_track;w.melody_hide.activated.emit()
        self.assertFalse(w.melody_view_actions[track].isChecked());self.assertTrue(w.melody_window.isVisible())
        w.melody_view_actions[track].setChecked(True);self.assertTrue(w.melody_tabs.isVisible())
        w.open_harmony();w.harmony_window.hide_button.activated.emit();self.assertFalse(w.visibility_actions['harmony'].isChecked())
        self.assertTrue(w.visibility_actions['chords'].isChecked());w.open_harmony();self.assertTrue(w.harmony_window.isVisible())

    def test_bass_and_inversion_menu_availability_and_undo(self):
        w=self.w
        for quality in ('','7','9','5'):
            c=Chord(0,3840,quality=quality);w.project.chords=[c];w.refresh();APP.processEvents()
            menu=w.chord_lane.context_menu(QPoint(round(w.chord_lane.x_at(240)),20))
            self.assertEqual(len(menu.bass_menu.actions()),12);self.assertEqual(len(menu.inversion_menu.actions()),5)
            self.assertEqual(sum(a.isEnabled() for a in menu.inversion_menu.actions()),len(QUALITIES[quality]))
            self.assertFalse(any(a.isCheckable() for a in menu.bass_menu.actions()+menu.inversion_menu.actions()))
            menu.bass_menu.actions()[1].trigger();self.assertEqual(w.project.chords[0].bass,1);w.undo();self.assertIsNone(w.project.chords[0].bass)
            menu.deleteLater()
        c.recognized=False;w.project.chords=[c];w.refresh();menu=w.chord_lane.context_menu(QPoint(round(w.chord_lane.x_at(240)),20))
        self.assertFalse(menu.bass_menu.isEnabled());self.assertFalse(menu.inversion_menu.isEnabled());menu.deleteLater()

    def test_batch_insert_dialog_is_one_undo_and_selects_inserted_bars(self):
        w=self.w;before=w.project.to_dict()
        def accept(dialog):dialog.count.setValue(4);return QDialog.DialogCode.Accepted
        with patch.object(MarkerDialog,'exec',accept):w.insert_measure(1)
        self.assertEqual(len(w.project.measures),12);self.assertEqual(w.roll.selection,[[3840,19200]])
        w.undo();self.assertEqual(w.project.to_dict(),before);w.redo();self.assertEqual(len(w.project.measures),12)

    def test_keyboard_and_context_move_scroll_same_roll_without_seeking(self):
        w=self.w;r=w.roll;w.project.notes=[Note(0,PPQ,60),Note(0,PPQ,48)];w.refresh();r.selected_ids={n.id for n in r.notes};r.center_pitch(60);r.setFocus();APP.processEvents()
        head=w.playhead;before=r.verticalScrollBar().value();w.note_command(r,'chromatic:-24')
        self.assertGreater(r.verticalScrollBar().value(),before);self.assertLessEqual(r.y_at(36)+r.row_height,r.viewport().height());self.assertEqual(w.playhead,head)
        w.melody_window.setFloating(True);APP.processEvents();r.zoom=600;r.update_ranges();r.setFocus();r.grid=960
        for _ in range(4):w.editor_key_command('right')
        self.assertGreater(r.horizontalScrollBar().value(),0);self.assertEqual(w.playhead,head)

if __name__=='__main__':unittest.main()
