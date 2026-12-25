import io, wave
from unittest.mock import patch
from datetime import datetime, timedelta
import rocky
from gi.repository import Gtk
p=rocky.Pomodoro()
assert p.seconds_left(0)==1500
p.start(10); p.pause(20)
assert p.seconds_left(9999)==1490
p.start(30)
assert p.tick(1519.9) is None
assert p.tick(1520)=="focus" and p.phase=="short" and p.completed==1
p.advance()
p.set_lengths(2,3,4)
for count in (2,3,4):
    assert p.phase=="focus" and p.seconds_left(0)==120
    p.start(0)
    assert p.tick(120)=="focus" and p.completed==count
    if count<4:
        assert p.phase=="short"
        p.advance()
assert p.phase=="long" and p.seconds_left(0)==240 and p.round==4
p.advance()
assert p.phase=="focus" and p.round==1 and p.completed==4
p.advance()
assert p.phase=="short" and p.completed==4
p.reset()
assert p.completed==0 and p.phase=="focus"
tones=set()
for theme in rocky.THEMES:
    for event in ("start","end"):
        wav=rocky.cue_wave(theme,event)
        tones.add(wav)
        with wave.open(io.BytesIO(wav),"rb") as rd:
            assert rd.getnchannels()==1 and rd.getframerate()==16000 and 0 < rd.getnframes() < 16000
assert len(tones)==6

ready,_=Gtk.init_check([])
assert ready
r=rocky.Rocky(test_shape=True)
r.frames=rocky.artwork_frames()
r.regions={k:[rocky.opaque_region(f) for f in v] for k,v in r.frames.items()}
r.badge_regions={k:[rocky.badge_region(region) for region in masks] for k,masks in r.regions.items()}
r.pix=r.frames["idle"][0]
r.region=r.regions["idle"][0]
r.window=Gtk.Window()
r.window.set_default_size(rocky.W,rocky.H)
r.area=Gtk.DrawingArea()
r.window.add(r.area)
r.window.realize()
r.apply_shape(r.window.get_window())
assert not r.window.get_mapped()
assert not r.badge_on and not r.chime_phase and not r.notify_phase
clock=[100.]
r.now=lambda:clock[0]
r.motion_on=lambda: setattr(r,"motion_source",1)
r.chat_geo=(100,120,850,500)
r.chat_bounds=(0,0,1366,730)
quiet=rocky.anchor(r.chat_geo,r.chat_bounds)
work=rocky.anchor(r.chat_geo,r.chat_bounds,True)
r.set_position(quiet)
r.action_station()
assert r.walk[1]==work
d=r.walk[3]
clock[0]+=d*.5
assert r.tick_motion() and quiet[1]<r.previous_pos[1]<work[1]
clock[0]+=d
assert r.tick_motion() and r.current_pose[0]=="wave"
clock[0]+=.6
assert not r.tick_motion()
r.fullscreen_mode = "hide"
with patch.object(rocky,"focused_window",return_value=("0xabc",True)):
    assert r.perch() and r.hidden_for_fullscreen and not r.window.get_mapped()
with patch.object(rocky,"focused_window",return_value=("0xabc",False)), patch.object(rocky,"geometry",return_value=(20,100,500,500)), patch.object(Gtk.Window,"show_all",lambda _:None):
    assert r.perch() and not r.hidden_for_fullscreen and not r.window.get_mapped()
    assert r.chat_geo==(20,100,500,500)

def widgets(root):
    yield root
    if isinstance(root,Gtk.Container):
        for child in root.get_children():
            yield from widgets(child)

def button(d,label):
    return next(x for x in widgets(d) if type(x) is Gtk.Button and x.get_label()==label)

with patch.object(Gtk.Dialog,"show_all",lambda _:None),patch.object(rocky,"play_cue",return_value=None) as player:
    r.open_focus()
    d=r.dialog
    assert not d.get_mapped()
    button(d,"Start").clicked()
    assert r.badge_on and r.pomo.status=="running" and not player.called
    assert r.region.contains_point(50,119)
    button(d,"Pause").clicked()
    assert r.pomo.status=="paused"
    button(d,"Resume").clicked()
    assert r.pomo.status=="running" and not player.called
    button(d,"Skip phase").clicked()
    assert r.pomo.phase=="short" and r.pomo.completed==0 and not player.called
    button(d,"Reset cycle").clicked()
    assert not r.badge_on and r.pomo.phase=="focus"
    theme=next(x for x in widgets(d) if isinstance(x,Gtk.ComboBoxText))
    theme.set_active(1)
    assert r.theme_name=="Hogwarts Library"
    sound=next(x for x in widgets(d) if isinstance(x,Gtk.CheckButton) and "Sound" in x.get_label())
    sound.set_active(True)
    button(d,"Start").clicked()
    player.assert_called_once_with("Hogwarts Library","start")
    clock[0]=r.pomo.deadline+.1
    r.tick_focus()
    assert player.call_count==2 and player.call_args.args==("Hogwarts Library","end")
    r.hidden_for_fullscreen=True
    r.play_event("start")
    assert player.call_count==2
    r.hidden_for_fullscreen=False
    sound.set_active(False)
    r.play_event("start")
    assert player.call_count==2
    button(d,"Reset cycle").clicked()
    d.response(Gtk.ResponseType.CLOSE)
    assert r.dialog is None
    r.open_review(None,None)
    d=r.dialog
    view=next(x for x in widgets(d) if isinstance(x,Gtk.TextView))
    buf=view.get_buffer()
    buf.set_text("- Read\n- Review\n- Read")
    d.response(3)
    assert buf.get_text(buf.get_start_iter(),buf.get_end_iter(),True)=="[ ] Read\n[ ] Review"
    d.response(Gtk.ResponseType.CLOSE)
    r.reminder_panel("Review email")
    d = r.dialog
    entries = [x for x in widgets(d) if type(x) is Gtk.Entry]
    assert entries[0].get_text()=="Review email"
    entries[1].set_text("0000-01-01 00:00")
    d.response(1)
    assert not r.reminders
    entries[1].set_text((datetime.now()+timedelta(hours=2)).strftime("%Y-%m-%d %H:%M"))
    d.response(1)
    assert len(r.reminders)==1 and r.reminders[0][1]=="Review email"
    if r.reminder_source:
        rocky.GLib.source_remove(r.reminder_source)
        r.reminder_source=0
    with patch.object(r,"send_notification") as note:
        r.reminders[0]=(0,"Review email",False)
        assert not r.tick_reminders() and r.reminders[0][2]
        assert note.call_count==1
    d.response(Gtk.ResponseType.CLOSE)
r.window.destroy()
r.close_shape()
print("PASS: four-round 25/5/15 state, pause/resume, skipped points, six generated cues, mute, motion, fullscreen hush, unmapped GTK, checklist, reviewed local reminder and due callback.")

