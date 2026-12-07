#!/usr/bin/env python3
#!/usr/bin/env python3
"""Use an iPad (including old ones, Safari 9+) as a mouse, trackpad and keyboard for your computer.

Setup:  pip install pynput
Run:    python ipad_mouse_generic.py
Then open the URL it prints in Safari on the iPad (same network as the computer).

Everything you are likely to change is in the SETTINGS section below.
"""
import json
import platform
import secrets
import shutil
import socket
import subprocess
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from pynput.keyboard import Controller as Keyboard
from pynput.keyboard import Key
from pynput.mouse import Button, Controller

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
mouse = Controller()
keyboard = Keyboard()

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


def press_key(name):
    if len(name) == 1:
        return name
    if name in Key.__members__:
        return Key[name]
    print("unknown key:", name)
    return None


MODS = {"shift": Key.shift, "ctrl": Key.ctrl, "alt": Key.alt, "win": Key.cmd}


def type_key(mods, name):
    """Press one key from the on-screen keyboard, with any held modifiers."""
    k = press_key(name)
    if k is None:
        return
    held = [MODS[m] for m in mods.split("+") if m in MODS]
    for m in held:
        keyboard.press(m)
    keyboard.press(k)
    time.sleep(0.02)
    keyboard.release(k)
    for m in reversed(held):
        keyboard.release(m)


def run_action(action):
    kind, arg = action
    if kind == "mouse":
        mouse.click(getattr(Button, arg))
    elif kind == "key":
        k = press_key(arg)
        if k is not None:
            keyboard.press(k)
            time.sleep(KEY_HOLD_SECONDS)  # hold briefly so games register the press
            keyboard.release(k)
    elif kind == "hotkey":
        keys = [k for k in (press_key(a) for a in arg) if k is not None]
        for k in keys:
            keyboard.press(k)
        time.sleep(KEY_HOLD_SECONDS)
        for k in reversed(keys):
            keyboard.release(k)


# ---------------------------------------------------------------------------
# AUDIO MIXER: finds the computer's audio outputs and changes each one's volume.
#   Windows: needs   pip install pycaw
#   Linux:   needs the pactl command (PulseAudio 16+ or PipeWire)
#   macOS:   only the main output can be controlled (macOS has no per-device volume here)
# All audio calls run on one background thread, which is what Windows audio needs.
# ---------------------------------------------------------------------------
SYSTEM = platform.system()


class AudioError(Exception):
    pass


def _com_init():
    if SYSTEM == "Windows":
        try:
            import comtypes
            comtypes.CoInitialize()
        except Exception:
            pass


_audio_pool = ThreadPoolExecutor(max_workers=1, initializer=_com_init)


# ---- Windows (pycaw) ----
def _win_open():
    try:
        import comtypes
        from comtypes import CLSCTX_INPROC_SERVER
        from pycaw.constants import CLSID_MMDeviceEnumerator
        from pycaw.pycaw import AudioUtilities
        try:
            from pycaw.pycaw import IAudioEndpointVolume, IMMDeviceEnumerator
        except ImportError:
            from pycaw.api.endpointvolume import IAudioEndpointVolume
            from pycaw.api.mmdeviceapi import IMMDeviceEnumerator
    except ImportError:
        raise AudioError("To control volume on Windows, install pycaw: pip install pycaw (then restart the script).")
    enum = comtypes.CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, CLSCTX_INPROC_SERVER)
    return enum, AudioUtilities, IAudioEndpointVolume


def _win_endpoint(dev, IAudioEndpointVolume):
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(iface, POINTER(IAudioEndpointVolume))


def _win_list():
    enum, utils, IAudioEndpointVolume = _win_open()
    try:
        default_id = enum.GetDefaultAudioEndpoint(0, 1).GetId()
    except Exception:
        default_id = None
    devices = enum.EnumAudioEndpoints(0, 1)  # 0 = playback devices, 1 = only devices that are active now
    outs = []
    for i in range(devices.GetCount()):
        dev = devices.Item(i)
        dev_id = dev.GetId()
        try:
            name = utils.CreateDevice(dev).FriendlyName
        except Exception:
            name = None
        ep = _win_endpoint(dev, IAudioEndpointVolume)
        outs.append({
            "id": dev_id,
            "name": name or "Output %d" % (i + 1),
            "volume": int(round(ep.GetMasterVolumeLevelScalar() * 100)),
            "muted": bool(ep.GetMute()),
            "default": dev_id == default_id,
        })
    return outs


def _win_set(dev_id, volume, muted):
    enum, utils, IAudioEndpointVolume = _win_open()
    ep = _win_endpoint(enum.GetDevice(dev_id), IAudioEndpointVolume)
    if volume is not None:
        ep.SetMasterVolumeLevelScalar(volume / 100.0, None)
    if muted is not None:
        ep.SetMute(1 if muted else 0, None)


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
            if e.get("dx") or e.get("dy"):
                mouse.move(round(e["dx"]), round(e["dy"]))
            if e.get("sx") or e.get("sy"):
                mouse.scroll(round(e["sx"]), round(e["sy"]))
            for c in e.get("c", []):
                if c == "left":
                    mouse.click(Button.left)
                elif c == "right":
                    mouse.click(Button.right)
                elif c == "down":
                    mouse.press(Button.left)
                elif c == "up":
                    mouse.release(Button.left)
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
