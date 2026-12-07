#!/usr/bin/env python3
"""Use an iPad (including old ones, Safari 9+) as a mouse, trackpad and keyboard for your computer.

This is a single file with nothing to install: it only needs Python 3.7 or newer.
Run:    python ipad_mouse_generic.py      (on a Mac: python3 ipad_mouse_generic.py)
Then open the URL it prints in Safari on the iPad (same network as the computer).

Works on Windows, macOS and Linux (X11). Everything you are likely to change is in
the SETTINGS section below.
"""
import ctypes
import ctypes.util
import json
import platform
import secrets
import shutil
import socket
import subprocess
import threading
import time
import uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

# ===========================================================================
# SETTINGS
# ===========================================================================
PORT = 8765             # change if another program already uses this port

GAIN = 1.8              # cursor speed: higher = faster, lower = slower
SCROLL = 0.06           # scroll speed: higher = faster
INVERT_SCROLL = False   # default: drag down = scroll up, like a phone. True flips it

KEY_HOLD_SECONDS = 0.05  # how long a button's key stays pressed (games may need longer)

# Where the security token is saved. By default this is a file in your home folder,
# so the URL stays the same every time you run the script. The token stops other
# devices on your network from controlling your computer. Delete the file if you
# ever want a new URL.
TOKEN_FILE = Path.home() / "ipad_mouse_token.txt"
# ===========================================================================


def load_token():
    for _ in range(5):  # a synced folder can be briefly busy, so retry a few times
        try:
            return TOKEN_FILE.read_text().strip()
        except FileNotFoundError:
            return ""
        except OSError:
            time.sleep(0.5)
    raise SystemExit(
        f"Could not read {TOKEN_FILE}. Not creating a new token, so your URL stays the same. "
        "Close anything using that file and run again."
    )


TOKEN = load_token()
if not TOKEN:
    TOKEN = secrets.token_urlsafe(6)
    try:
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(TOKEN_FILE, "x") as f:  # "x" = create only, never overwrite
            f.write(TOKEN)
    except FileExistsError:
        TOKEN = load_token() or TOKEN
    except OSError as ex:
        print(f"WARNING: could not save the token to {TOKEN_FILE} ({ex}).")
        print("The URL will change next time you start the script.")

# ---------------------------------------------------------------------------
# BUTTONS: the 6 buttons in the top half of the iPad screen (2 rows of 3, left to right).
# Each entry is (label, action). The label is shown on the button; it can be plain text
# or a small inline SVG drawing.
#
# By default each button presses a key that does nothing on its own (F13 to F18), so you
# can assign it inside your game or app by pressing the iPad button when it asks for an
# input. Replace any of them with a real action:
#   ("mouse", "middle")            mouse click    ("left", "right" or "middle")
#   ("key", "esc")                 one key        (esc, enter, space, tab, f5, a, ...)
#   ("hotkey", ["ctrl", "c"])      key combo      (ctrl, shift, alt, cmd, plus any key)
# "cmd" is the Windows key on Windows and the Command key on a Mac.
# ---------------------------------------------------------------------------
BUTTONS = [
    ("Button 1", ("key", "f13")),
    ("Button 2", ("key", "f14")),
    ("Button 3", ("key", "f15")),
    ("Button 4", ("key", "f16")),
    ("Button 5", ("key", "f17")),
    ("Button 6", ("key", "f18")),
]

PAGE = """<!doctype html>
<html><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Mouse">
<title>iPad Mouse</title>
<style>
  html,body{margin:0;height:100%;width:100%;position:fixed;overflow:hidden;background:#111;color:#888;
    font-family:-apple-system,Helvetica,sans-serif;-webkit-user-select:none;-webkit-touch-callout:none;
    -webkit-tap-highlight-color:rgba(0,0,0,0)}
  #st{position:absolute;top:0;left:0;right:0;height:34px;line-height:34px;text-align:center;font-size:14px}
  #grid{position:absolute;top:40px;left:12px;right:12px;height:-webkit-calc(50% - 46px);height:calc(50% - 46px)}
  .k{position:absolute;width:32%;height:48%;border-radius:16px;background:#2c2c2e;color:#eee;font-size:20px;
    display:-webkit-flex;display:flex;-webkit-align-items:center;align-items:center;
    -webkit-justify-content:center;justify-content:center;text-align:center}
  #pad{position:absolute;top:50%;left:12px;right:12px;bottom:60px;border-radius:20px;background:#1c1c1e;
    text-align:center;color:#888;padding-top:20px;line-height:1.6}
  .on{background:#0a84ff}
  #hnd{position:absolute;left:12px;right:12px;bottom:12px;height:40px;line-height:40px;border-radius:14px;
    background:#1c1c1e;text-align:center;font-size:13px;color:#888}
  #kb{position:absolute;left:0;right:0;bottom:0;height:46%;z-index:10;background:#1c1c1e;
    border-radius:18px 18px 0 0;display:-webkit-flex;display:flex;-webkit-flex-direction:column;flex-direction:column;
    -webkit-transform:translateY(100%);transform:translateY(100%);
    -webkit-transition:-webkit-transform .25s ease-out;transition:transform .25s ease-out}
  #kb.open{-webkit-transform:translateY(0);transform:translateY(0)}
  #grab{height:30px;line-height:30px;text-align:center;font-size:12px;color:#666;-webkit-flex:none;flex:none}
  #rows{-webkit-flex:1;flex:1;display:-webkit-flex;display:flex;-webkit-flex-direction:column;flex-direction:column;padding:0 6px 8px}
  .row{-webkit-flex:1;flex:1;display:-webkit-flex;display:flex}
  .key{margin:3px;border-radius:9px;background:#2c2c2e;color:#eee;font-size:18px;min-width:0;
    display:-webkit-flex;display:flex;-webkit-align-items:center;align-items:center;
    -webkit-justify-content:center;justify-content:center}
  .key.down{background:#48484a}
  .key.on{background:#0a84ff}
  #edge{position:absolute;left:0;top:40px;bottom:0;width:28px;z-index:5}
  #epill{position:absolute;left:5px;top:50%;margin-top:-40px;width:5px;height:80px;border-radius:3px;background:#3a3a3c}
  #mback{display:none;position:absolute;left:0;right:0;top:0;bottom:0;z-index:19;background:rgba(0,0,0,0.45)}
  #mback.open{display:block}
  #mixer{position:absolute;left:0;top:0;bottom:0;width:56%;min-width:340px;max-width:560px;z-index:20;background:#1c1c1e;
    border-radius:0 18px 18px 0;display:-webkit-flex;display:flex;-webkit-flex-direction:column;flex-direction:column;
    -webkit-transform:translateX(-105%);transform:translateX(-105%);
    -webkit-transition:-webkit-transform .25s ease-out;transition:transform .25s ease-out}
  #mixer.open{-webkit-transform:translateX(0);transform:translateX(0)}
  #mhead{height:54px;line-height:54px;padding:0 18px;font-size:19px;color:#eee;-webkit-flex:none;flex:none;
    display:-webkit-flex;display:flex}
  #mtitle{-webkit-flex:1;flex:1}
  #mclose{width:54px;text-align:center;font-size:22px;color:#aaa}
  #mmsg{display:none;margin:0 18px 8px;padding:10px 12px;border-radius:10px;background:#3a1d1d;color:#ff9f98;font-size:14px;line-height:1.4}
  #mlist{-webkit-flex:1;flex:1;display:-webkit-flex;display:flex;-webkit-flex-direction:column;flex-direction:column;padding-bottom:10px}
  .mrow{-webkit-flex:1 1 0px;flex:1 1 0px;min-height:84px;max-height:140px;padding:6px 18px 0}
  .mtop{height:38px;display:-webkit-flex;display:flex;-webkit-align-items:center;align-items:center}
  .mname{-webkit-flex:1;flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:17px;color:#eee}
  .mpct{width:56px;text-align:right;font-size:15px;color:#aaa}
  .mmute{margin-left:10px;padding:0 12px;height:32px;line-height:32px;border-radius:8px;background:#2c2c2e;color:#eee;font-size:14px}
  .mmute.on{background:#ff453a;color:#fff}
  .mtw{height:50px;position:relative}
  .mtrack{position:absolute;left:18px;right:18px;top:21px;height:8px;border-radius:4px;background:#2c2c2e}
  .mfill{height:8px;border-radius:4px;background:#0a84ff}
  .mknob{position:absolute;top:-14px;width:36px;height:36px;margin-left:-18px;border-radius:18px;background:#eee}
</style></head><body>
<div id="st">starting...</div>
<div id="grid">__GRID__</div>
<div id="pad">One finger: move &nbsp;|&nbsp; Tap: click<br>Two fingers: scroll &nbsp;|&nbsp; Two-finger tap: right click<br>Swipe right from the left edge: audio mixer</div>
<div id="hnd">swipe up for keyboard</div>
<div id="kb"><div id="grab">swipe down to hide</div><div id="rows"></div></div>
<div id="edge"><div id="epill"></div></div>
<div id="mback"></div>
<div id="mixer">
  <div id="mhead"><div id="mtitle">Audio mixer</div><div id="mclose">&#10005;</div></div>
  <div id="mmsg"></div>
  <div id="mlist"></div>
</div>
<script>
var m = location.search.match(/[?&]t=([^&]+)/);
var T = m ? m[1] : '';
var GAIN = __GAIN__, SCROLL = __SCROLL__;
var q = {dx:0, dy:0, sx:0, sy:0, c:[]};
var busy = false;

function st(msg, ok){
  var s = document.getElementById('st');
  s.innerHTML = msg;
  s.style.color = ok ? '#30d158' : '#ff453a';
}
function send(body, cb){
  var x = new XMLHttpRequest();
  x.open('POST', '/e?t=' + T, true);
  x.timeout = 1500;
  x.onload = function(){ cb(x.status >= 200 && x.status < 300 ? null : 'error ' + x.status + ' (reopen the URL printed by the script)'); };
  x.onerror = function(){ cb('cannot reach PC'); };
  x.ontimeout = function(){ cb('cannot reach PC (timeout)'); };
  x.send(body);
}
function flush(){
  if (busy || (!q.dx && !q.dy && !q.sx && !q.sy && !q.c.length)) return;
  busy = true;
  var body = JSON.stringify(q);
  q = {dx:0, dy:0, sx:0, sy:0, c:[]};
  send(body, function(err){ busy = false; st(err ? err : 'connected', !err); });
}
function ping(){
  send('{}', function(err){ st(err ? err : 'connected - touch the pad', !err); });
}
window.onerror = function(msg){ st('script error: ' + msg, false); };
setInterval(flush, 16);
ping();

function center(e){
  var n = e.touches.length, x = 0, y = 0, i;
  for (i = 0; i < n; i++){ x += e.touches[i].clientX; y += e.touches[i].clientY; }
  return [x / n, y / n];
}

document.addEventListener('touchmove', function(e){ e.preventDefault(); }, false);

var pad = document.getElementById('pad');
var last = [0, 0], maxT = 0, moved = 0, t0 = 0;

pad.addEventListener('touchstart', function(e){
  e.preventDefault();
  if (e.touches.length === 1){ maxT = 0; moved = 0; t0 = new Date().getTime(); }
  if (e.touches.length > maxT) maxT = e.touches.length;
  last = center(e);
}, false);

pad.addEventListener('touchmove', function(e){
  e.preventDefault();
  if (!e.touches.length) return;
  var cur = center(e);
  var dx = cur[0] - last[0], dy = cur[1] - last[1];
  last = cur;
  moved += Math.abs(dx) + Math.abs(dy);
  if (e.touches.length === 1){ q.dx += dx * GAIN; q.dy += dy * GAIN; }
  else { q.sx += dx * SCROLL; q.sy += dy * SCROLL; }
}, false);

pad.addEventListener('touchend', function(e){
  e.preventDefault();
  if (e.touches.length === 0 && moved < 10 && new Date().getTime() - t0 < 300){
    q.c.push(maxT >= 2 ? 'right' : 'left');
  }
}, false);

// The 6 custom buttons: send "k0".."k5"; the PC decides what each one does.
function keyBtn(i){
  var el = document.getElementById('k' + i);
  el.addEventListener('touchstart', function(e){
    e.preventDefault(); el.className = 'k on'; q.c.push('k' + i);
  }, false);
  var off = function(e){ e.preventDefault(); el.className = 'k'; };
  el.addEventListener('touchend', off, false);
  el.addEventListener('touchcancel', off, false);
}
for (var i = 0; i < 6; i++) keyBtn(i);

var kb = document.getElementById('kb');
var hnd = document.getElementById('hnd');
var grab = document.getElementById('grab');
function setKb(open){ kb.className = open ? 'open' : ''; }
var sy = 0, swiped = false;
hnd.addEventListener('touchstart', function(e){ e.preventDefault(); sy = e.touches[0].clientY; swiped = false; }, false);
hnd.addEventListener('touchmove', function(e){
  e.preventDefault();
  if (sy - e.touches[0].clientY > 25){ swiped = true; setKb(true); }
}, false);
hnd.addEventListener('touchend', function(e){ e.preventDefault(); if (!swiped) setKb(true); }, false);
grab.addEventListener('touchstart', function(e){ e.preventDefault(); sy = e.touches[0].clientY; }, false);
grab.addEventListener('touchmove', function(e){
  e.preventDefault();
  if (e.touches[0].clientY - sy > 25) setKb(false);
}, false);

var BS = String.fromCharCode(92);
function chars(base, shifted){
  var out = [], i;
  for (i = 0; i < base.length; i++) out.push({t:'ch', b:base.charAt(i), s:shifted.charAt(i), w:1});
  return out;
}
function mod(l, m, w){ return {t:'mod', l:l, m:m, w:w}; }
var ROWS = [
  chars('`1234567890-=', '~!@#$%^&*()_+').concat([{t:'k', l:'Bksp', k:'backspace', w:2, rep:1}]),
  [{t:'k', l:'Tab', k:'tab', w:2}].concat(chars('qwertyuiop[]' + BS, 'QWERTYUIOP{}|')),
  [{t:'caps', l:'Caps', w:2}].concat(chars("asdfghjkl;'", 'ASDFGHJKL:"')).concat([{t:'k', l:'Enter', k:'enter', w:2}]),
  [mod('Shift', 'shift', 2.5)].concat(chars('zxcvbnm,./', 'ZXCVBNM<>?')).concat([mod('Shift', 'shift', 2.5)]),
  [{t:'k', l:'Esc', k:'esc', w:1.5}, mod('Ctrl', 'ctrl', 1.5), mod('Win', 'win', 1.5), mod('Alt', 'alt', 1.5),
   {t:'k', l:' ', k:'space', w:3.5},
   {t:'k', l:'←', k:'left', w:1, rep:1}, {t:'k', l:'↑', k:'up', w:1, rep:1},
   {t:'k', l:'↓', k:'down', w:1, rep:1}, {t:'k', l:'→', k:'right', w:1, rep:1},
   {t:'hide', l:'Hide', w:1.5}]
];

var mods = {shift:0, ctrl:0, alt:0, win:0}, caps = 0, keyEls = [];
function modStr(){
  var a = [], n;
  for (n in mods) if (mods[n]) a.push(n);
  return a.join('+');
}
function refresh(){
  var up = mods.shift || caps, i, d, el;
  for (i = 0; i < keyEls.length; i++){
    d = keyEls[i].d; el = keyEls[i].el;
    if (d.t === 'ch'){
      if (d.b >= 'a' && d.b <= 'z') el.textContent = up ? d.s : d.b;
      else el.textContent = mods.shift ? d.s : d.b;
    }
    if (d.t === 'mod') el.className = 'key' + (mods[d.m] ? ' on' : '');
    if (d.t === 'caps') el.className = 'key' + (caps ? ' on' : '');
  }
}
function tapKey(d){
  if (d.t === 'mod'){ mods[d.m] = mods[d.m] ? 0 : 1; refresh(); return; }
  if (d.t === 'hide'){ setKb(false); return; }
  if (d.t === 'caps'){ caps = caps ? 0 : 1; q.c.push('kb||caps_lock'); refresh(); return; }
  var ms = modStr();
  q.c.push('kb|' + ms + '|' + (d.t === 'ch' ? d.b : d.k));
  if (ms){ mods.shift = mods.ctrl = mods.alt = mods.win = 0; refresh(); }
}
var repT = null, repI = null;
function stopRep(){
  if (repT){ clearTimeout(repT); repT = null; }
  if (repI){ clearInterval(repI); repI = null; }
}
function bindKey(el, d){
  el.addEventListener('touchstart', function(e){
    e.preventDefault();
    tapKey(d);
    el.classList.add('down');
    if (d.rep){
      stopRep();
      repT = setTimeout(function(){ repI = setInterval(function(){ tapKey(d); }, 70); }, 400);
    }
  }, false);
  var up = function(e){ e.preventDefault(); el.classList.remove('down'); stopRep(); };
  el.addEventListener('touchend', up, false);
  el.addEventListener('touchcancel', up, false);
}
var rowsEl = document.getElementById('rows');
for (var ri = 0; ri < ROWS.length; ri++){
  var rowEl = document.createElement('div');
  rowEl.className = 'row';
  for (var ki = 0; ki < ROWS[ri].length; ki++){
    var d = ROWS[ri][ki];
    var el = document.createElement('div');
    el.className = 'key';
    el.style.cssText = '-webkit-flex:' + d.w + ' 1 0px;flex:' + d.w + ' 1 0px';
    el.textContent = d.t === 'ch' ? d.b : d.l;
    rowEl.appendChild(el);
    keyEls.push({d:d, el:el});
    bindKey(el, d);
  }
  rowsEl.appendChild(rowEl);
}

var mixer = document.getElementById('mixer');
var mback = document.getElementById('mback');
var edge = document.getElementById('edge');
var mlist = document.getElementById('mlist');
var mmsg = document.getElementById('mmsg');
var mTimer = null, mRows = {}, mIds = null, dragId = null;

function xhr(method, url, body, cb){
  var x = new XMLHttpRequest();
  x.open(method, url, true);
  x.timeout = 6000;
  x.onload = function(){
    var j = null;
    try { j = JSON.parse(x.responseText); } catch (err) {}
    cb(x.status >= 200 && x.status < 300 ? null : 'error ' + x.status, j);
  };
  x.onerror = function(){ cb('cannot reach PC', null); };
  x.ontimeout = function(){ cb('PC took too long to answer', null); };
  x.send(body);
}
function showMsg(m){ mmsg.textContent = m; mmsg.style.display = m ? 'block' : 'none'; }
function setMixer(open){
  mixer.className = open ? 'open' : '';
  mback.className = open ? 'open' : '';
  if (open){
    loadAudio();
    if (!mTimer) mTimer = setInterval(loadAudio, 3000);
  } else if (mTimer){
    clearInterval(mTimer); mTimer = null;
  }
}
function loadAudio(){
  if (dragId) return;
  xhr('GET', '/audio?t=' + T + '&_=' + new Date().getTime(), null, function(err, j){
    if (err || !j){ showMsg(err || 'Unexpected reply from the PC'); return; }
    if (!j.ok){ showMsg(j.error || 'Audio is not available'); return; }
    renderOutputs(j.outputs);
  });
}
function paint(r){
  r.pct.textContent = r.vol + '%';
  r.fill.style.width = r.vol + '%';
  r.knob.style.left = r.vol + '%';
  r.mute.className = 'mmute' + (r.muted ? ' on' : '');
  r.mute.textContent = r.muted ? 'Muted' : 'Mute';
}
function postSet(o){
  xhr('POST', '/audio/set?t=' + T, JSON.stringify(o), function(err, j){
    if (err) showMsg(err);
    else if (j && !j.ok) showMsg(j.error || 'Could not change the volume');
  });
}
function queueSet(r){
  if (r.timer) return;
  r.timer = setTimeout(function(){ r.timer = null; postSet({id:r.id, volume:r.vol}); }, 100);
}
function flushSet(r){
  if (r.timer){ clearTimeout(r.timer); r.timer = null; }
  postSet({id:r.id, volume:r.vol});
}
function bindSlider(r, tw){
  function pos(e){
    var rect = r.track.getBoundingClientRect();
    var p = (e.touches[0].clientX - rect.left) / rect.width;
    r.vol = Math.round(Math.max(0, Math.min(1, p)) * 100);
    paint(r);
    queueSet(r);
  }
  tw.addEventListener('touchstart', function(e){ e.preventDefault(); e.stopPropagation(); dragId = r.id; pos(e); }, false);
  tw.addEventListener('touchmove', function(e){ e.preventDefault(); e.stopPropagation(); if (e.touches.length) pos(e); }, false);
  var end = function(e){ e.preventDefault(); e.stopPropagation(); dragId = null; flushSet(r); };
  tw.addEventListener('touchend', end, false);
  tw.addEventListener('touchcancel', end, false);
}
function buildRow(o){
  var row = document.createElement('div'); row.className = 'mrow';
  var top = document.createElement('div'); top.className = 'mtop';
  var name = document.createElement('div'); name.className = 'mname';
  var pct = document.createElement('div'); pct.className = 'mpct';
  var mute = document.createElement('div'); mute.className = 'mmute';
  top.appendChild(name); top.appendChild(pct); top.appendChild(mute);
  var tw = document.createElement('div'); tw.className = 'mtw';
  var track = document.createElement('div'); track.className = 'mtrack';
  var fill = document.createElement('div'); fill.className = 'mfill';
  var knob = document.createElement('div'); knob.className = 'mknob';
  track.appendChild(fill); track.appendChild(knob); tw.appendChild(track);
  row.appendChild(top); row.appendChild(tw); mlist.appendChild(row);
  var r = {id:o.id, name:name, pct:pct, mute:mute, fill:fill, knob:knob, track:track, vol:0, muted:false, timer:null};
  mRows[o.id] = r;
  bindSlider(r, tw);
  mute.addEventListener('touchstart', function(e){
    e.preventDefault(); e.stopPropagation();
    r.muted = !r.muted; paint(r);
    postSet({id:r.id, muted:r.muted});
  }, false);
}
function renderOutputs(outs){
  showMsg(outs.length ? '' : 'No audio outputs found.');
  var ids = '', i, r;
  for (i = 0; i < outs.length; i++) ids += outs[i].id + '|';
  if (ids !== mIds){
    mIds = ids; mRows = {}; mlist.innerHTML = '';
    for (i = 0; i < outs.length; i++) buildRow(outs[i]);
  }
  for (i = 0; i < outs.length; i++){
    r = mRows[outs[i].id];
    r.name.textContent = outs[i].name + (outs[i].default ? ' (default)' : '');
    if (dragId !== r.id){ r.vol = outs[i].volume; r.muted = outs[i].muted; paint(r); }
  }
}

var ex = 0, eOpened = false;
edge.addEventListener('touchstart', function(e){ e.preventDefault(); ex = e.touches[0].clientX; eOpened = false; }, false);
edge.addEventListener('touchmove', function(e){
  e.preventDefault();
  if (!eOpened && e.touches.length && e.touches[0].clientX - ex > 40){ eOpened = true; setMixer(true); }
}, false);
edge.addEventListener('touchend', function(e){ e.preventDefault(); }, false);

var mx = 0;
mixer.addEventListener('touchstart', function(e){ e.preventDefault(); mx = e.touches[0].clientX; }, false);
mixer.addEventListener('touchmove', function(e){
  e.preventDefault();
  if (e.touches.length && mx - e.touches[0].clientX > 70) setMixer(false);
}, false);
mback.addEventListener('touchstart', function(e){ e.preventDefault(); setMixer(false); }, false);
document.getElementById('mclose').addEventListener('touchstart', function(e){ e.preventDefault(); e.stopPropagation(); setMixer(false); }, false);
</script></body></html>
"""


def build_grid():
    cols = ["0%", "34%", "68%"]
    rows = ["0%", "52%"]
    html = []
    for i, (label, _) in enumerate(BUTTONS[:6]):
        left, top = cols[i % 3], rows[i // 3]
        html.append(
            f'<div class="k" id="k{i}" style="left:{left};top:{top}">{label}</div>'
        )
    return "".join(html)


PAGE = PAGE.replace("__GRID__", build_grid())
PAGE = PAGE.replace("__GAIN__", str(GAIN))
PAGE = PAGE.replace("__SCROLL__", str(-SCROLL if INVERT_SCROLL else SCROLL))


# ---------------------------------------------------------------------------
# MOUSE AND KEYBOARD: talks to the operating system directly through ctypes
# (built into Python), so nothing has to be installed.
#   Windows: user32 (SendInput)
#   macOS:   CoreGraphics (needs the Accessibility permission for your terminal)
#   Linux:   X11 with the XTest extension (Wayland usually blocks simulated input)
# Key names: a single character (a, 1, /, ...) or one of the names below.
# ---------------------------------------------------------------------------
SYSTEM = platform.system()
KEY_NAMES = (
    "alt alt_l alt_r alt_gr backspace caps_lock cmd cmd_l cmd_r ctrl ctrl_l ctrl_r delete down end enter esc "
    "home insert left menu num_lock page_down page_up pause print_screen right scroll_lock shift shift_l shift_r "
    "space tab up media_play_pause media_volume_mute media_volume_down media_volume_up media_previous media_next"
).split() + ["f%d" % i for i in range(1, 21)]


class InputError(Exception):
    pass


class _WinInput:
    VK = {
        "backspace": 0x08, "tab": 0x09, "enter": 0x0D, "pause": 0x13, "caps_lock": 0x14, "esc": 0x1B,
        "space": 0x20, "page_up": 0x21, "page_down": 0x22, "end": 0x23, "home": 0x24, "left": 0x25,
        "up": 0x26, "right": 0x27, "down": 0x28, "print_screen": 0x2C, "insert": 0x2D, "delete": 0x2E,
        "cmd": 0x5B, "cmd_l": 0x5B, "cmd_r": 0x5C, "menu": 0x5D, "num_lock": 0x90, "scroll_lock": 0x91,
        "shift": 0xA0, "shift_l": 0xA0, "shift_r": 0xA1, "ctrl": 0xA2, "ctrl_l": 0xA2, "ctrl_r": 0xA3,
        "alt": 0xA4, "alt_l": 0xA4, "alt_r": 0xA5, "alt_gr": 0xA5,
        "media_volume_mute": 0xAD, "media_volume_down": 0xAE, "media_volume_up": 0xAF,
        "media_next": 0xB0, "media_previous": 0xB1, "media_play_pause": 0xB3,
    }
    VK.update({"f%d" % i: 0x6F + i for i in range(1, 21)})
    EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x2D, 0x2E, 0x5B, 0x5C, 0x5D,
                0x90, 0xA3, 0xA5, 0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB3}
    BUTTONS = {"left": (0x02, 0x04), "right": (0x08, 0x10), "middle": (0x20, 0x40)}

    def __init__(self):
        from ctypes import wintypes
        ptr = ctypes.c_size_t

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ptr)]

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ptr)]

        class HARDWAREINPUT(ctypes.Structure):
            _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

        class _U(ctypes.Union):
            _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("u", _U)]

        self.INPUT, self.POINT = INPUT, wintypes.POINT
        u = self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        u.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
        u.SendInput.restype = wintypes.UINT
        u.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        u.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
        u.VkKeyScanW.argtypes = [wintypes.WCHAR]
        u.VkKeyScanW.restype = ctypes.c_short
        u.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
        u.MapVirtualKeyW.restype = wintypes.UINT

    def _send(self, *inputs):
        arr = (self.INPUT * len(inputs))(*inputs)
        if self.user32.SendInput(len(inputs), arr, ctypes.sizeof(self.INPUT)) != len(inputs):
            print("Windows blocked the input (error %d). An app running as administrator ignores input "
                  "from a program that isn't; run this script as administrator to control it." % ctypes.get_last_error())

    def _mouse(self, flags, data=0):
        i = self.INPUT(type=0)
        i.u.mi.dwFlags, i.u.mi.mouseData = flags, data & 0xFFFFFFFF
        return i

    def move(self, dx, dy):
        p = self.POINT()
        self.user32.GetCursorPos(ctypes.byref(p))
        self.user32.SetCursorPos(p.x + dx, p.y + dy)

    def scroll(self, sx, sy):
        if sy:
            self._send(self._mouse(0x0800, sy * 120))   # MOUSEEVENTF_WHEEL, positive = up
        if sx:
            self._send(self._mouse(0x1000, sx * 120))   # MOUSEEVENTF_HWHEEL, positive = right

    def button(self, name, down):
        self._send(self._mouse(self.BUTTONS[name][0 if down else 1]))

    def resolve(self, name):
        if name in self.VK:
            return ("vk", self.VK[name], False)
        if len(name) != 1:
            return None
        r = self.user32.VkKeyScanW(name)
        if r == -1 or (r >> 8) & 6:   # not on this keyboard layout, or needs Ctrl/AltGr: type it as text
            return ("text", name, False)
        return ("vk", r & 0xFF, bool((r >> 8) & 1))

    def _key(self, vk, up):
        i = self.INPUT(type=1)
        i.u.ki.wVk, i.u.ki.wScan = vk, self.user32.MapVirtualKeyW(vk, 0)
        i.u.ki.dwFlags = (1 if vk in self.EXTENDED else 0) | (2 if up else 0)
        return i

    def key(self, k, down):
        kind, value, shift = k
        if kind == "text":
            i = self.INPUT(type=1)
            i.u.ki.wScan, i.u.ki.dwFlags = ord(value), 0x0004 | (0 if down else 0x0002)   # KEYEVENTF_UNICODE
            return self._send(i)
        events = [self._key(value, not down)]
        if shift:   # the character needs Shift, for example "!" on a US keyboard
            events = [self._key(0xA0, False)] + events if down else events + [self._key(0xA0, True)]
        self._send(*events)


class _MacInput:
    KEYCODES = {
        "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12,
        "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23,
        "=": 24, "9": 25, "7": 26, "-": 27, "8": 28, "0": 29, "]": 30, "o": 31, "u": 32, "[": 33, "i": 34,
        "p": 35, "l": 37, "j": 38, "'": 39, "k": 40, ";": 41, "\\": 42, ",": 43, "/": 44, "n": 45, "m": 46,
        ".": 47, "`": 50,
        "enter": 36, "tab": 48, "space": 49, "backspace": 51, "esc": 53, "cmd": 55, "cmd_l": 55, "cmd_r": 54,
        "shift": 56, "shift_l": 56, "shift_r": 60, "caps_lock": 57, "alt": 58, "alt_l": 58, "alt_r": 61,
        "alt_gr": 61, "ctrl": 59, "ctrl_l": 59, "ctrl_r": 62, "insert": 114, "home": 115, "page_up": 116,
        "delete": 117, "end": 119, "page_down": 121, "left": 123, "right": 124, "down": 125, "up": 126,
        "media_volume_up": 72, "media_volume_down": 73, "media_volume_mute": 74,
        "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101,
        "f10": 109, "f11": 103, "f12": 111, "f13": 105, "f14": 107, "f15": 113, "f16": 106, "f17": 64,
        "f18": 79, "f19": 80, "f20": 90,
    }
    SHIFTED = dict(zip('~!@#$%^&*()_+{}|:"<>?', "`1234567890-=[]\\;',./"))
    FLAGS = {56: 0x20000, 60: 0x20000, 59: 0x40000, 62: 0x40000, 58: 0x80000, 61: 0x80000,
             55: 0x100000, 54: 0x100000}
    BUTTONS = {"left": (0, 1, 2, 6), "right": (1, 3, 4, 7), "middle": (2, 25, 26, 27)}  # button, down, up, drag

    def __init__(self):
        class CGPoint(ctypes.Structure):
            _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

        self.CGPoint = CGPoint
        cg = self.cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        vp = ctypes.c_void_p
        cg.CGEventCreate.argtypes, cg.CGEventCreate.restype = [vp], vp
        cg.CGEventGetLocation.argtypes, cg.CGEventGetLocation.restype = [vp], CGPoint
        cg.CGEventCreateMouseEvent.argtypes = [vp, ctypes.c_uint32, CGPoint, ctypes.c_uint32]
        cg.CGEventCreateMouseEvent.restype = vp
        cg.CGEventCreateScrollWheelEvent2.argtypes = [vp, ctypes.c_uint32, ctypes.c_uint32] + [ctypes.c_int32] * 3
        cg.CGEventCreateScrollWheelEvent2.restype = vp
        cg.CGEventCreateKeyboardEvent.argtypes = [vp, ctypes.c_uint16, ctypes.c_bool]
        cg.CGEventCreateKeyboardEvent.restype = vp
        cg.CGEventKeyboardSetUnicodeString.argtypes = [vp, ctypes.c_ulong, ctypes.POINTER(ctypes.c_uint16)]
        cg.CGEventSetFlags.argtypes = [vp, ctypes.c_uint64]
        cg.CGEventSetIntegerValueField.argtypes = [vp, ctypes.c_uint32, ctypes.c_int64]
        cg.CGEventPost.argtypes = [ctypes.c_uint32, vp]
        cf.CFRelease.argtypes = [vp]
        self.release = cf.CFRelease
        self.flags, self.caps, self.held = 0, False, set()

    def _post(self, ev):
        self.cg.CGEventPost(0, ev)   # kCGHIDEventTap
        self.release(ev)

    def _where(self):
        ev = self.cg.CGEventCreate(None)
        p = self.cg.CGEventGetLocation(ev)
        self.release(ev)
        return p

    def move(self, dx, dy):
        p = self._where()
        btn, kind = 0, 5   # kCGEventMouseMoved
        for name in ("left", "right", "middle"):
            if name in self.held:
                btn, kind = self.BUTTONS[name][0], self.BUTTONS[name][3]
                break
        ev = self.cg.CGEventCreateMouseEvent(None, kind, self.CGPoint(p.x + dx, p.y + dy), btn)
        self.cg.CGEventSetIntegerValueField(ev, 4, dx)   # kCGMouseEventDeltaX, for games
        self.cg.CGEventSetIntegerValueField(ev, 5, dy)
        self._post(ev)

    def scroll(self, sx, sy):
        self._post(self.cg.CGEventCreateScrollWheelEvent2(None, 0, 2, sy * 10, sx * 10, 0))   # pixels

    def button(self, name, down):
        btn, d, u, _ = self.BUTTONS[name]
        (self.held.add if down else self.held.discard)(name)
        ev = self.cg.CGEventCreateMouseEvent(None, d if down else u, self._where(), btn)
        self.cg.CGEventSetIntegerValueField(ev, 1, 1)   # kCGMouseEventClickState
        self._post(ev)

    def resolve(self, name):
        if name == "caps_lock":
            return ("caps", 0, False)
        if name in self.KEYCODES:
            return ("code", self.KEYCODES[name], False)
        if len(name) != 1:
            return None
        if name.lower() in self.KEYCODES and name.isalpha():
            return ("code", self.KEYCODES[name.lower()], name.isupper())
        if name in self.SHIFTED:
            return ("code", self.KEYCODES[self.SHIFTED[name]], True)
        return ("text", name, False)

    def key(self, k, down):
        kind, value, shift = k
        if kind == "caps":   # macOS ignores a simulated Caps Lock, so remember it here instead
            if down:
                self.caps = not self.caps
            return
        if kind == "text":
            ev = self.cg.CGEventCreateKeyboardEvent(None, 0, down)
            data = value.encode("utf-16-le")
            buf = (ctypes.c_uint16 * (len(data) // 2)).from_buffer_copy(data)
            self.cg.CGEventKeyboardSetUnicodeString(ev, len(buf), buf)
            self.cg.CGEventSetFlags(ev, self.flags)
            return self._post(ev)
        bit = self.FLAGS.get(value, 0)
        if bit:
            self.flags = self.flags | bit if down else self.flags & ~bit
        flags = self.flags
        if shift or (self.caps and value in self.LETTERS):
            flags |= 0x20000
        ev = self.cg.CGEventCreateKeyboardEvent(None, value, down)
        self.cg.CGEventSetFlags(ev, flags)
        self._post(ev)

    LETTERS = {v for k, v in KEYCODES.items() if len(k) == 1 and k.isalpha()}


class _X11Input:
    KEYSYMS = {
        "alt": "Alt_L", "alt_l": "Alt_L", "alt_r": "Alt_R", "alt_gr": "ISO_Level3_Shift", "backspace": "BackSpace",
        "caps_lock": "Caps_Lock", "cmd": "Super_L", "cmd_l": "Super_L", "cmd_r": "Super_R", "ctrl": "Control_L",
        "ctrl_l": "Control_L", "ctrl_r": "Control_R", "delete": "Delete", "down": "Down", "end": "End",
        "enter": "Return", "esc": "Escape", "home": "Home", "insert": "Insert", "left": "Left", "menu": "Menu",
        "num_lock": "Num_Lock", "page_down": "Next", "page_up": "Prior", "pause": "Pause", "print_screen": "Print",
        "right": "Right", "scroll_lock": "Scroll_Lock", "shift": "Shift_L", "shift_l": "Shift_L",
        "shift_r": "Shift_R", "space": "space", "tab": "Tab", "up": "Up",
        "media_play_pause": "XF86AudioPlay", "media_volume_mute": "XF86AudioMute",
        "media_volume_down": "XF86AudioLowerVolume", "media_volume_up": "XF86AudioRaiseVolume",
        "media_previous": "XF86AudioPrev", "media_next": "XF86AudioNext",
    }
    KEYSYMS.update({"f%d" % i: "F%d" % i for i in range(1, 21)})
    BUTTONS = {"left": 1, "middle": 2, "right": 3}

    def __init__(self):
        try:
            x11 = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
            xtst = ctypes.CDLL(ctypes.util.find_library("Xtst") or "libXtst.so.6")
        except OSError:
            raise InputError("Could not load libX11 and libXtst. Install them (for example: "
                             "sudo apt install libx11-6 libxtst6) and use an X11 session.")
        vp, ul = ctypes.c_void_p, ctypes.c_ulong
        x11.XInitThreads()
        x11.XOpenDisplay.argtypes, x11.XOpenDisplay.restype = [ctypes.c_char_p], vp
        x11.XStringToKeysym.argtypes, x11.XStringToKeysym.restype = [ctypes.c_char_p], ul
        x11.XKeysymToKeycode.argtypes, x11.XKeysymToKeycode.restype = [vp, ul], ctypes.c_ubyte
        x11.XkbKeycodeToKeysym.argtypes = [vp, ctypes.c_ubyte, ctypes.c_int, ctypes.c_int]
        x11.XkbKeycodeToKeysym.restype = ul
        x11.XFlush.argtypes = [vp]
        xtst.XTestFakeRelativeMotionEvent.argtypes = [vp, ctypes.c_int, ctypes.c_int, ul]
        xtst.XTestFakeButtonEvent.argtypes = [vp, ctypes.c_uint, ctypes.c_int, ul]
        xtst.XTestFakeKeyEvent.argtypes = [vp, ctypes.c_uint, ctypes.c_int, ul]
        self.x11, self.xtst = x11, xtst
        self.dpy = x11.XOpenDisplay(None)
        if not self.dpy:
            raise InputError("Could not open the X display. Run this from your desktop session, not over SSH.")
        self.shift = x11.XKeysymToKeycode(self.dpy, x11.XStringToKeysym(b"Shift_L"))

    def _flush(self):
        self.x11.XFlush(self.dpy)

    def move(self, dx, dy):
        self.xtst.XTestFakeRelativeMotionEvent(self.dpy, dx, dy, 0)
        self._flush()

    def _clicks(self, btn, n):
        for _ in range(n):
            self.xtst.XTestFakeButtonEvent(self.dpy, btn, 1, 0)
            self.xtst.XTestFakeButtonEvent(self.dpy, btn, 0, 0)

    def scroll(self, sx, sy):
        self._clicks(4 if sy > 0 else 5, abs(sy))   # 4 = up, 5 = down
        self._clicks(7 if sx > 0 else 6, abs(sx))   # 7 = right, 6 = left
        self._flush()

    def button(self, name, down):
        self.xtst.XTestFakeButtonEvent(self.dpy, self.BUTTONS[name], 1 if down else 0, 0)
        self._flush()

    def resolve(self, name):
        if name in self.KEYSYMS:
            sym = self.x11.XStringToKeysym(self.KEYSYMS[name].encode())
        elif len(name) == 1:
            sym = ord(name) if ord(name) < 0x100 else 0x01000000 | ord(name)
        else:
            return None
        code = self.x11.XKeysymToKeycode(self.dpy, sym)
        if not code:
            return None
        shift = (self.x11.XkbKeycodeToKeysym(self.dpy, code, 0, 0) != sym
                 and self.x11.XkbKeycodeToKeysym(self.dpy, code, 0, 1) == sym)
        return (code, shift)

    def key(self, k, down):
        code, shift = k
        if shift and down:
            self.xtst.XTestFakeKeyEvent(self.dpy, self.shift, 1, 0)
        self.xtst.XTestFakeKeyEvent(self.dpy, code, 1 if down else 0, 0)
        if shift and not down:
            self.xtst.XTestFakeKeyEvent(self.dpy, self.shift, 0, 0)
        self._flush()


def _make_input():
    backend = {"Windows": _WinInput, "Darwin": _MacInput}.get(SYSTEM, _X11Input)
    try:
        return backend()
    except InputError as ex:
        raise SystemExit("Can't control the mouse and keyboard: %s" % ex)


INPUT = _make_input()
_input_lock = threading.Lock()   # the web server runs requests on several threads


def press_key(name):
    k = INPUT.resolve(name)
    if k is None:
        print("unknown key:", name)
    return k


def click(name):
    INPUT.button(name, True)
    INPUT.button(name, False)


MODS = {"shift": "shift", "ctrl": "ctrl", "alt": "alt", "win": "cmd"}


def tap_keys(keys, hold):
    """Press keys in order, hold them, then release them in reverse order."""
    for k in keys:
        INPUT.key(k, True)
    time.sleep(hold)
    for k in reversed(keys):
        INPUT.key(k, False)


def type_key(mods, name):
    """Press one key from the on-screen keyboard, with any held modifiers."""
    k = press_key(name)
    if k is None:
        return
    held = [press_key(MODS[m]) for m in mods.split("+") if m in MODS]
    tap_keys([m for m in held if m is not None] + [k], 0.02)


def run_action(action):
    kind, arg = action
    if kind == "mouse":
        click(arg)
    elif kind == "key":
        k = press_key(arg)
        if k is not None:
            tap_keys([k], KEY_HOLD_SECONDS)  # hold briefly so games register the press
    elif kind == "hotkey":
        tap_keys([k for k in (press_key(a) for a in arg) if k is not None], KEY_HOLD_SECONDS)


# ---------------------------------------------------------------------------
# AUDIO MIXER: finds the computer's audio outputs and changes each one's volume.
#   Windows: built in (Windows' own audio API, through ctypes)
#   Linux:   needs the pactl command (PulseAudio 16+ or PipeWire)
#   macOS:   only the main output can be controlled (macOS has no per-device volume here)
# All audio calls run on one background thread, which is what Windows audio needs.
# ---------------------------------------------------------------------------
class AudioError(Exception):
    pass


def _com_init():
    if SYSTEM == "Windows":
        try:
            ctypes.OleDLL("ole32").CoInitializeEx(None, 0)   # 0 = multithreaded
        except OSError:
            pass


_audio_pool = ThreadPoolExecutor(max_workers=1, initializer=_com_init)


# ---- Windows (Core Audio through COM) ----
class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def of(cls, text):
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_uint32)]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                ("ptr", ctypes.c_void_p), ("extra", ctypes.c_void_p)]


class _Com:
    """A COM object pointer. Methods are called by their position in the interface,
    as listed in the Windows SDK headers (0-2 are QueryInterface, AddRef, Release)."""

    def __init__(self, ptr):
        self.ptr = ptr

    def call(self, index, argtypes, *args):
        table = ctypes.cast(self.ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        fn = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)(table[index])
        return fn(self.ptr, *args)   # a failed HRESULT raises OSError

    def get(self, index, argtypes, *args):
        """Call a method whose last argument receives a new COM object."""
        out = ctypes.c_void_p()
        self.call(index, list(argtypes) + [ctypes.c_void_p], *(args + (ctypes.byref(out),)))
        return _Com(out.value)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.ptr:
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(
                ctypes.cast(self.ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0][2])(self.ptr)
            self.ptr = None


_CLSID_MMDeviceEnumerator = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
_IID_IMMDeviceEnumerator = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"
_IID_IAudioEndpointVolume = "{5CDF2C82-841E-4546-9722-0CF74078229A}"
_PKEY_FriendlyName = ("{A45C254E-DF1C-4EFD-8020-67D146A850E0}", 14)
_CLSCTX_ALL = 0x17


def _win_enumerator():
    out = ctypes.c_void_p()
    ctypes.OleDLL("ole32").CoCreateInstance(
        ctypes.byref(_GUID.of(_CLSID_MMDeviceEnumerator)), None, _CLSCTX_ALL,
        ctypes.byref(_GUID.of(_IID_IMMDeviceEnumerator)), ctypes.byref(out))
    return _Com(out.value)


def _win_id(dev):
    p = ctypes.c_void_p()
    dev.call(5, [ctypes.c_void_p], ctypes.byref(p))   # IMMDevice::GetId
    try:
        return ctypes.wstring_at(p.value)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(p)


def _win_name(dev):
    with dev.get(4, [ctypes.c_uint32], 0) as store:   # IMMDevice::OpenPropertyStore(STGM_READ)
        key = _PROPERTYKEY(_GUID.of(_PKEY_FriendlyName[0]), _PKEY_FriendlyName[1])
        pv = _PROPVARIANT()
        store.call(5, [ctypes.c_void_p, ctypes.c_void_p], ctypes.byref(key), ctypes.byref(pv))   # GetValue
        try:
            return ctypes.wstring_at(pv.ptr) if pv.vt == 31 and pv.ptr else None   # 31 = VT_LPWSTR
        finally:
            ctypes.windll.ole32.PropVariantClear(ctypes.byref(pv))


def _win_volume(dev):
    # IMMDevice::Activate(IID_IAudioEndpointVolume, CLSCTX_ALL, NULL, &out)
    return dev.get(3, [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p],
                   ctypes.byref(_GUID.of(_IID_IAudioEndpointVolume)), _CLSCTX_ALL, None)


def _win_list():
    with _win_enumerator() as enum:
        try:
            with enum.get(4, [ctypes.c_int, ctypes.c_int], 0, 1) as dev:   # GetDefaultAudioEndpoint(render, multimedia)
                default_id = _win_id(dev)
        except OSError:
            default_id = None
        outs = []
        # EnumAudioEndpoints: 0 = playback devices, 1 = only devices that are active now
        with enum.get(3, [ctypes.c_int, ctypes.c_uint32], 0, 1) as devices:
            count = ctypes.c_uint()
            devices.call(3, [ctypes.c_void_p], ctypes.byref(count))   # GetCount
            for i in range(count.value):
                with devices.get(4, [ctypes.c_uint], i) as dev:   # Item
                    dev_id = _win_id(dev)
                    try:
                        name = _win_name(dev)
                    except OSError:
                        name = None
                    with _win_volume(dev) as ep:
                        level, mute = ctypes.c_float(), ctypes.c_int()
                        ep.call(9, [ctypes.c_void_p], ctypes.byref(level))   # GetMasterVolumeLevelScalar
                        ep.call(15, [ctypes.c_void_p], ctypes.byref(mute))   # GetMute
                outs.append({
                    "id": dev_id,
                    "name": name or "Output %d" % (i + 1),
                    "volume": int(round(level.value * 100)),
                    "muted": bool(mute.value),
                    "default": dev_id == default_id,
                })
        return outs


def _win_set(dev_id, volume, muted):
    with _win_enumerator() as enum:
        try:
            dev = enum.get(5, [ctypes.c_wchar_p], dev_id)   # GetDevice
        except OSError:
            raise AudioError("That audio output is no longer available.")
        with dev, _win_volume(dev) as ep:
            if volume is not None:
                ep.call(7, [ctypes.c_float, ctypes.c_void_p], volume / 100.0, None)   # SetMasterVolumeLevelScalar
            if muted is not None:
                ep.call(14, [ctypes.c_int, ctypes.c_void_p], 1 if muted else 0, None)   # SetMute


# ---- Linux (pactl) ----
def _pactl(*args):
    if not shutil.which("pactl"):
        raise AudioError("The pactl command was not found. Install PulseAudio or pipewire-pulse (pulseaudio-utils).")
    r = subprocess.run(["pactl"] + list(args), capture_output=True, text=True, timeout=5)
    if r.returncode:
        raise AudioError(r.stderr.strip() or "pactl failed")
    return r.stdout


def _linux_list():
    try:
        sinks = json.loads(_pactl("--format=json", "list", "sinks"))
    except ValueError:
        raise AudioError("This version of pactl can't output JSON. Update PulseAudio (16+) or use PipeWire.")
    try:
        default = _pactl("get-default-sink").strip()
    except AudioError:
        default = None
    outs = []
    for s in sinks:
        vols = [int(v.get("value_percent", "0%").rstrip("%")) for v in s.get("volume", {}).values()]
        outs.append({
            "id": s["name"],
            "name": s.get("description") or s["name"],
            "volume": max(vols) if vols else 0,
            "muted": bool(s.get("mute")),
            "default": s["name"] == default,
        })
    return outs


def _linux_set(dev_id, volume, muted):
    if volume is not None:
        _pactl("set-sink-volume", dev_id, "%d%%" % volume)
    if muted is not None:
        _pactl("set-sink-mute", dev_id, "1" if muted else "0")


# ---- macOS (osascript) ----
def _osa(script):
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5)
    if r.returncode:
        raise AudioError(r.stderr.strip() or "osascript failed")
    return r.stdout.strip()


def _mac_list():
    try:
        volume = int(_osa("output volume of (get volume settings)"))
    except ValueError:
        raise AudioError("macOS can't change the volume of the current output (for example HDMI or some USB devices).")
    muted = _osa("output muted of (get volume settings)") == "true"
    return [{"id": "default", "name": "Main output", "volume": volume, "muted": muted, "default": True}]


def _mac_set(dev_id, volume, muted):
    if volume is not None:
        _osa("set volume output volume %d" % volume)
    if muted is not None:
        _osa("set volume output muted %s" % ("true" if muted else "false"))


_AUDIO = {"Windows": (_win_list, _win_set), "Linux": (_linux_list, _linux_set), "Darwin": (_mac_list, _mac_set)}


def _audio_call(index, *args):
    if SYSTEM not in _AUDIO:
        raise AudioError("Audio control isn't supported on " + SYSTEM + ".")
    return _audio_pool.submit(_AUDIO[SYSTEM][index], *args).result(timeout=8)


def audio_state():
    try:
        return {"ok": True, "outputs": _audio_call(0)}
    except AudioError as ex:
        return {"ok": False, "error": str(ex), "outputs": []}
    except Exception as ex:
        return {"ok": False, "error": "%s: %s" % (type(ex).__name__, ex), "outputs": []}


def audio_set(dev_id, volume=None, muted=None):
    try:
        if not isinstance(dev_id, str) or not dev_id or dev_id.startswith("-"):
            raise AudioError("Unknown audio output.")
        if volume is not None:
            volume = max(0, min(100, int(volume)))
        if muted is not None:
            muted = bool(muted)
        _audio_call(1, dev_id, volume, muted)
        return {"ok": True}
    except AudioError as ex:
        return {"ok": False, "error": str(ex)}
    except Exception as ex:
        return {"ok": False, "error": "%s: %s" % (type(ex).__name__, ex)}


class Handler(BaseHTTPRequestHandler):
    def _authorized(self):
        return parse_qs(urlparse(self.path).query).get("t", [""])[0] == TOKEN

    def _json(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _audio_set(self, n):
        try:
            e = json.loads(self.rfile.read(n) or b"{}")
            result = audio_set(e.get("id"), e.get("volume"), e.get("muted"))
        except ValueError:
            result = {"ok": False, "error": "Bad request."}
        self._json(result)

    def do_GET(self):
        if not self._authorized():
            self.send_error(403)
            return
        if urlparse(self.path).path == "/audio":
            return self._json(audio_state())
        body = PAGE.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if not self._authorized():
            self.send_error(403)
            return
        n = int(self.headers.get("Content-Length", 0))
        if urlparse(self.path).path == "/audio/set":
            return self._audio_set(n)
        try:
            e = json.loads(self.rfile.read(n) or b"{}")
            with _input_lock:
                dx, dy = round(e.get("dx") or 0), round(e.get("dy") or 0)
                if dx or dy:
                    INPUT.move(dx, dy)
                sx, sy = round(e.get("sx") or 0), round(e.get("sy") or 0)
                if sx or sy:
                    INPUT.scroll(sx, sy)
                for c in e.get("c", []):
                    if c in ("left", "right"):
                        click(c)
                    elif c == "down":
                        INPUT.button("left", True)
                    elif c == "up":
                        INPUT.button("left", False)
                    elif c.startswith("kb|"):
                        _, mods, name = c.split("|", 2)
                        type_key(mods, name)
                    elif c.startswith("k") and c[1:].isdigit() and int(c[1:]) < len(BUTTONS):
                        run_action(BUTTONS[int(c[1:])][1])
        except Exception as ex:
            print("bad event:", repr(ex))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    print(f"\nOpen this on your iPad (same network):\n\n  http://{local_ip()}:{PORT}/?t={TOKEN}\n")
    print("Ctrl+C to stop.")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
