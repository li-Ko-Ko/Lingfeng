"""Reusable pane chrome and transport controls, independent of workspace wiring."""
from PySide6.QtCore import Qt, Signal, QEvent, QSignalBlocker, QPointF
from PySide6.QtGui import QFont, QAction, QPainter, QColor
from PySide6.QtWidgets import (QWidget, QFrame, QHBoxLayout, QVBoxLayout, QPushButton,
    QLabel, QToolButton, QMenu, QSizePolicy, QCheckBox, QSlider, QSpinBox, QAbstractSpinBox)

from lingfeng.platform.i18n import tr
from lingfeng.ui.controls import SizeControl, IconButton


class FloatingPane(QFrame):
    topLevelChanged=Signal(bool)
    def __init__(self,title,owner,key):
        super().__init__(owner);self.owner=owner;self.key=key;self.floating=False;self.floating_visible=False;self.body=None
        self.setAcceptDrops(True)
        self.setWindowTitle(title);self.setObjectName('editorCard');self.box=QVBoxLayout(self);self.box.setContentsMargins(0,0,0,0);self.box.setSpacing(0)
        self.setWindowIcon(owner.windowIcon());self.title_bar=PaneTitleBar(self,title);self.box.addWidget(self.title_bar);self.title_bar.hide()
        # Floating panes are peer native windows, while Python keeps the shared
        # project owner. Dispose them even when they are currently parentless.
        owner.destroyed.connect(self.deleteLater)
    def setWidget(self,body):self.body=body;self.box.addWidget(body)
    def widget(self):return self.body
    def isFloating(self):return self.floating
    def isModal(self):return False
    def setFloating(self,value):
        if self.floating==bool(value):return
        self.floating=bool(value);self.floating_visible=bool(value);self.hide()
        self.setWindowState(Qt.WindowState.WindowNoState)
        # A native owner forces its windows above it and hides them on minimize.
        # Taskbar grouping comes from the process AppUserModelID, not ownership.
        self.setParent(None if value else self.owner,(Qt.WindowType.Window|Qt.WindowType.FramelessWindowHint|Qt.WindowType.WindowMinMaxButtonsHint|Qt.WindowType.WindowCloseButtonHint) if value else Qt.WindowType.Widget)
        self.title_bar.setVisible(bool(value));self._native_frame=False
        if value:
            from lingfeng.ui.windowing import enable_frame
            enable_frame(self,taskbar=True)
        if value:self.resize(1000,560)
        if self.key=='melody' and getattr(self.owner,'workspace_ready',False) and not getattr(self.owner,'switching_workspace',False):
            action=self.owner.visibility_actions[self.key];blocked=action.blockSignals(True)
            action.setChecked(not value);action.blockSignals(blocked)
        self.topLevelChanged.emit(value)
        if getattr(self.owner,'workspace_ready',False):self.owner.chord_layout_changed()
    def closeEvent(self,event):
        if self.key.startswith('score_'):
            self.owner.set_score_panel_visible(self.key[6:],False);event.ignore();return
        if self.key in ('melody','harmony') and self.isFloating():
            if self.key=='harmony':self.owner.visibility_actions['harmony'].setChecked(False)
            self.floating_visible=False;event.ignore();self.hide();self.owner.chord_layout_changed();return
        if self.key=='score':self.owner.edit_toggle.setChecked(False);self.owner.toggle_editor()
        else:self.owner.visibility_actions[self.key].setChecked(False)
        event.ignore();self.hide()

    def nativeEvent(self,eventType,message):
        from lingfeng.ui.windowing import native_frame_event
        return native_frame_event(self,message) or super().nativeEvent(eventType,message)

    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type()==QEvent.Type.WindowStateChange and hasattr(self,'title_bar'):self.title_bar.update_maximize()


class PaneTitleBar(QWidget):
    def __init__(self,pane,title):
        super().__init__(pane);self.pane=pane;row=QHBoxLayout(self);row.setContentsMargins(8,2,2,2);row.setSpacing(2)
        self.caption=QLabel(title);self.caption.setStyleSheet('font-weight:600');row.addWidget(self.caption);row.addStretch()
        self.dock=IconButton('dock');self.dock.activated.connect(lambda:pane.owner.toggle_roll_floating(pane));row.addWidget(self.dock)
        self.buttons=[]
        for kind,slot in [('minimize',pane.showMinimized),('maximize',self.maximize),('close',pane.close)]:
            button=IconButton(kind);button.setFixedSize(38,30);button.setObjectName('windowControl');button.activated.connect(slot);row.addWidget(button);self.buttons.append(button)
        self.dock.setFixedSize(38,30);self.dock.setObjectName('windowControl')
        self.minimize_button,self.maximize_button,self.close_button=self.buttons
    def maximize(self):
        self.pane.showNormal() if self.pane.isMaximized() else self.pane.showMaximized()
        self.update_maximize()
    def update_maximize(self):self.maximize_button.set_kind('restore' if self.pane.isMaximized() else 'maximize')
    def paintEvent(self,event):
        super().paintEvent(event)
        tabs=getattr(self.pane.owner,'melody_tabs',None)
        if tabs is not None and tabs.parentWidget() is self and tabs.isVisible():
            painter=QPainter(self)
            tabs.paint_rail_outside(painter,self.width())
    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.pane.windowHandle():self.pane.windowHandle().startSystemMove()
    def mouseDoubleClickEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:self.maximize()


class TitleBar(QWidget):
    def __init__(self,owner,menu):
        super().__init__(owner);self.owner=owner;self.menu=menu;self.setFixedHeight(34)
        layout=QHBoxLayout(self);layout.setContentsMargins(5,0,0,0);layout.setSpacing(0)
        # Brand and commands share the same text renderer and baseline.
        font=QFont('Microsoft YaHei');font.setPixelSize(12);font.setBold(True);menu.setFont(font)
        self.brand=QAction('Lingfeng' if owner.language=='en' else '伶风',menu);self.brand.setFont(font);self.brand.setEnabled(False)
        menu.insertAction(menu.actions()[0],self.brand);menu.setFixedHeight(30);layout.addWidget(menu);layout.addStretch()
        self.window_buttons=[]
        for kind,slot in [('minimize',owner.showMinimized),('maximize',self.maximize),('close',owner.close)]:
            b=IconButton(kind);b.setFixedSize(38,30);b.setObjectName('windowControl');b.activated.connect(slot);layout.addWidget(b);self.window_buttons.append(b)
        owner.installEventFilter(self)
    def eventFilter(self,obj,event):
        if obj is self.owner and event.type()==QEvent.Type.WindowStateChange:self.window_buttons[1].set_kind('restore' if self.owner.isMaximized() else 'maximize')
        return super().eventFilter(obj,event)
    def maximize(self):self.owner.showNormal() if self.owner.isMaximized() else self.owner.showMaximized()
    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.owner.windowHandle():self.owner.windowHandle().startSystemMove()
    def mouseDoubleClickEvent(self,event):self.maximize()


class RollTransport(QWidget):
    """Shared musical transport, with following local to this floating view."""
    def __init__(self,owner):
        super().__init__();row=QHBoxLayout(self);row.setContentsMargins(3,2,3,2);row.setSpacing(7);row.addStretch()
        self.play=IconButton('pause' if owner.transport.playing else 'play');self.play.activated.connect(owner.toggle_play);row.addWidget(self.play)
        self.replay=IconButton('replay');self.replay.activated.connect(owner.replay);self.replay.doubleActivated.connect(owner.return_to_start);row.addWidget(self.replay)
        self.loop=QCheckBox(tr('循环选区'));self.loop.setChecked(owner.loop.isChecked());self.loop.toggled.connect(owner.loop.setChecked);row.addWidget(self.loop)
        self.follow=QCheckBox(tr('跟随播放游标'));self.follow.setChecked(True);self.follow.setToolTip(tr('勾选时定位到当前游标，播放时继续跟随。已同步的窗口共用跟随设置。'));row.addWidget(self.follow)
        self.follow.clicked.connect(lambda checked:owner.locate_follow_cursor(checked,self.follow))
        self.bpm=SizeControl(owner.project.bpm,20,300);self.bpm.setSuffix(' BPM');self.bpm.setFixedWidth(108);self.bpm.valueChanged.connect(owner.set_bpm);row.addWidget(self.bpm)
        self.options=IconButton('options');self.options.setToolTip(tr('其它选项'));self.options.setAccessibleName(tr('其它选项'));self.options.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup);self.options.setMenu(QMenu(self.options));row.addWidget(self.options)


class StatusHint(QLabel):
    """One-line, bounded hint; a long message never widens the window."""
    def __init__(self):
        super().__init__();self.message='';self.setMinimumWidth(0);self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
    def set_message(self,text):
        self.message=' '.join(str(text).split());self.message=self.message if len(self.message)<=80 else self.message[:79]+'…';self.fit()
    def fit(self):self.setText(self.fontMetrics().elidedText(self.message,Qt.TextElideMode.ElideRight,max(0,self.width())))
    def resizeEvent(self,event):super().resizeEvent(event);self.fit()


class MixerToggle(QToolButton):
    def __init__(self,letter):
        super().__init__()
        self.setText(letter)
        self.setObjectName('mixer'+letter)
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedSize(23,23)
        self.soft_muted=False

    def describe(self,name,soft_muted=False):
        label=tr('独奏') if self.text()=='S' else tr('静音')
        self.setAccessibleName(name+' · '+label)
        if soft_muted:
            hint=tr('其他轨道正在独奏，本轨暂时静音。')
        elif self.text()=='S':
            hint=tr('可同时独奏多条轨道。')
        else:hint=tr('手动静音优先于独奏。')
        self.setAccessibleDescription(hint);self.setToolTip(self.accessibleName()+'\n'+hint)
        if self.soft_muted!=soft_muted:
            self.soft_muted=soft_muted;self.update()

    def paintEvent(self,event):
        super().paintEvent(event)
        if self.soft_muted:
            from lingfeng.ui.theme import is_dark
            painter=QPainter(self);painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen);painter.setBrush(QColor('#FFC06C' if is_dark() else '#A65310'))
            painter.drawEllipse(QPointF(self.width()-4.5,4.5),2,2)


class RollVolumeControls(QWidget):
    """Shared footer with synchronized track controls."""
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.sliders={};self.solos={};self.mutes={};self.values={};self.titles={}
        row=QHBoxLayout(self);row.setContentsMargins(8,2,8,2);row.setSpacing(8)
        self.hint=StatusHint();row.addWidget(self.hint,1);self.groups=[]
        for key in ('melody','instrument','chords','drums'):
            group=QWidget();layout=QHBoxLayout(group);layout.setContentsMargins(0,0,0,0);layout.setSpacing(4)
            title=QLabel();self.titles[key]=title;layout.addWidget(title)
            solo=MixerToggle('S');mute=MixerToggle('M')
            layout.addWidget(solo);layout.addWidget(mute)
            source=owner.volume_sliders[key]
            slider=QSlider(Qt.Orientation.Horizontal);slider.setRange(source.minimum(),source.maximum());slider.setMinimumWidth(27);slider.setMaximumWidth(55);slider.setToolTip(source.toolTip());layout.addWidget(slider)
            slider.setTracking(True)
            slider.sliderPressed.connect(owner.begin_volume_drag)
            slider.sliderReleased.connect(owner.end_volume_drag)
            value=QSpinBox()
            value.setObjectName('trackVolumeValue')
            value.setRange(source.minimum(),source.maximum())
            value.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            value.setKeyboardTracking(False)
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value.setFixedWidth(46)
            value.setToolTip(source.toolTip())
            value.setValue(owner.project.volume_for(key))
            layout.addWidget(value);row.addWidget(group);self.groups.append(group)
            self.sliders[key]=slider;self.solos[key]=solo;self.mutes[key]=mute;self.values[key]=value
            slider.valueChanged.connect(source.setValue)
            value.editingFinished.connect(lambda v=value,s=source:s.setValue(v.value()))
            solo.toggled.connect(owner.solo_buttons[key].setChecked)
            mute.toggled.connect(owner.mute_buttons[key].setChecked)
            source.valueChanged.connect(value.setValue)
            source.valueChanged.connect(self.sync)
            owner.mute_buttons[key].toggled.connect(self.sync)
            owner.solo_buttons[key].toggled.connect(self.sync)
        owner.statusBar().messageChanged.connect(self.set_status);self.set_status(owner.statusBar().currentMessage());self.sync()

    def set_status(self,text):
        self.hint.set_message(text if self.owner.show_information else '')

    def set_mixer_visible(self,visible):
        for group in self.groups:group.setVisible(visible)

    def sync(self,*args):
        solos=self.owner.soloed_tracks()
        for key in self.sliders:
            title=self.titles[key];name=self.owner.track_name(key)
            width=min(60,title.fontMetrics().horizontalAdvance(name)+2)
            title.setFixedWidth(width);title.setText(title.fontMetrics().elidedText(name,Qt.TextElideMode.ElideRight,width));title.setToolTip(name)
            slider=self.sliders[key]
            with QSignalBlocker(slider):slider.setValue(self.owner.project.volume_for(key))
            self.values[key].setAccessibleName(name+' · '+slider.toolTip())
            mute=self.mutes[key];solo=self.solos[key]
            with QSignalBlocker(mute),QSignalBlocker(solo):
                mute.setChecked(self.owner.mute_buttons[key].isChecked());solo.setChecked(key in solos)
            mute.describe(name,bool(solos) and key not in solos and not mute.isChecked())
            solo.describe(name)
