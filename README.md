# Use your iPad as a mouse, trackpad and keyboard

`ipad_mouse_generic.py` is a small Python script. It runs on your computer and serves a web page. You open that page in Safari on your iPad, and the iPad then works as:

- a touchpad (one finger moves, tap clicks, two fingers scroll, two-finger tap right-clicks)
- six big custom buttons across the top half of the screen
- a full keyboard that slides up when you swipe up from the bottom
- an audio mixer that slides in when you swipe right from the left edge, with a volume slider and mute button for each audio output on your computer (speakers, headphones, monitor, Bluetooth and so on)

It was written to work on old iPads too (Safari 9 and later), so it uses plain old-style JavaScript.

---

## 1. Before you start: check your iPad version

On the iPad go to **Settings > General > About > Software Version** and write the number down. Claude will ask for it below, because very old versions of Safari can't run some modern web features.

You also need:

- a computer (Windows, macOS or Linux with the X11 display system) with **Python 3.7 or newer**
- the iPad and the computer on the **same router or network** (the computer can be on Ethernet and the iPad on Wi-Fi)

## 2. Quick start

The whole program is the single file `ipad_mouse_generic.py`. There is nothing else to install: no `pip install`, no extra packages.

1. Install Python 3 from python.org if you don't have it. Check with `python --version` (on a Mac you may need `python3 --version`).
2. Download `ipad_mouse_generic.py`: open it on GitHub and click the **Download raw file** button (the down arrow above the code).
3. Put it anywhere, for example on your Desktop. Open a terminal (Command Prompt on Windows) in that folder.
4. Run `python ipad_mouse_generic.py` (Mac: `python3 ...`). It prints a line like `http://192.168.1.20:8765/?t=abc123`.
5. On the iPad, open Safari and type that exact address, including the `?t=...` part.
6. The line at the top of the iPad screen turns green and says **connected**. Drag one finger on the dark pad to move the cursor.

Things your computer may ask for:

- **Windows:** a firewall prompt the first time. Allow Python on **Private networks**.
- **macOS:** go to System Settings > Privacy & Security > **Accessibility** and allow your Terminal app, or the cursor won't move.
- **Linux:** the mouse and keyboard work on X11. Wayland usually blocks simulated input.

Audio mixer requirements:

- **Windows:** nothing extra. Each playback device gets its own slider.
- **Linux:** the `pactl` command (PulseAudio 16 or newer, or PipeWire). Each output gets its own slider.
- **macOS:** only the main output can be controlled, because macOS has no per-device volume control that works without extra tools.

## 3. How it behaves

- **Audio mixer:** swipe right from the very left edge of the iPad (there is a small grey bar there). The list of outputs refreshes every few seconds while it is open, so plugging in headphones makes them appear. Close it with the X, a swipe left, or a tap outside it.

- The web address contains a random token that the script saves once in a file called `ipad_mouse_token.txt` in your home folder. The address stays the same every time you run the script, so you can bookmark it. Delete that file if you ever want a new address.
- Anyone on your network who has the address can control your computer. Don't share it, and don't expose the port to the internet. The connection isn't encrypted.
- Stop the script with Ctrl+C. Only run one copy at a time, because a second copy will fail with "address already in use".

## 4. Settings you can change

Everything is in the `SETTINGS` and `BUTTONS` sections at the top of the script.

| Setting | Default | What it does |
|---|---|---|
| `PORT` | 8765 | Port the page is served on. Change it if something else uses it. |
| `GAIN` | 1.8 | Cursor speed. Higher is faster. |
| `SCROLL` | 0.06 | Scroll speed. Higher is faster. |
| `INVERT_SCROLL` | False | `True` flips the scroll direction. |
| `KEY_HOLD_SECONDS` | 0.05 | How long a button holds its key down. Some games need longer. |
| `TOKEN_FILE` | home folder | Where the token is saved. |
| `BUTTONS` | F13 to F18 | The six buttons: a label plus an action. |

By default each button presses F13 to F18, which do nothing on their own. In your game or app's controls screen, pick a function and press the matching iPad button to assign it. To give a button a real job, edit its line, for example:

```python
("Copy",  ("hotkey", ["ctrl", "c"])),   # key combo
("Tab",   ("key", "tab")),              # single key
("Right", ("mouse", "right")),          # mouse click
```

---

## 5. Let Claude tailor it to your setup

Open a new chat in Claude, **attach `ipad_mouse_generic.py`**, and paste one of the prompts below.

### Prompt A: interview me and tailor the script (recommended)

```text
I'm attaching a Python script called ipad_mouse_generic.py. It runs on my computer and serves a web page so I can use my iPad as a mouse, trackpad, keyboard and six custom buttons. Tailor it to my setup and give me a finished script plus step-by-step setup instructions.

Before changing anything, interview me. Ask the questions below in groups of 3 or 4, wait for my answers, and ask a follow-up if an answer is unclear or could cause a problem. Don't assume answers.

About my iPad
1. Which iPad model do I have?
2. What is the software version? (Settings > General > About > Software Version.) If it is iOS 9 or older, check whether anything in the script needs changing, because old Safari lacks many modern JavaScript features.
3. Which browser will I use on it, and will I hold it in landscape or portrait?

About my computer
4. Is it Windows, macOS or Linux, and which version? If Linux, is it X11 or Wayland?
5. Is Python 3 installed, and which version? If not, walk me through installing it.
6. Is the computer on Ethernet or Wi-Fi, and is the iPad on the same router? Do I use a VPN, a guest network, or a router setting that isolates Wi-Fi devices from wired ones?
7. Do I have a firewall or security software that could block incoming connections?

What I'll use it for
8. What program or game will I control with it?
9. Should the six buttons be left unassigned (so I can bind them inside the app) or assigned to specific actions? If assigned, ask me the label and the action for each one (mouse click, single key, or key combo).
10. Does the app need a key held longer than a quick tap?
11. What is my computer's keyboard layout? The on-screen keyboard assumes a US layout, so tell me what to change if mine differs.
12. Is the cursor speed and scroll speed too fast, too slow, or fine? Should scrolling work like a phone or be reversed?
12b. Do I want the audio mixer? Which audio outputs does my computer have (speakers, headphones, monitor, Bluetooth, a virtual cable)? Do I want any hidden or renamed?

Preferences
13. Do I want any button labels replaced with small icons?
14. Is there anything I want removed (keyboard, touchpad, buttons) or added?
15. Where should the security token file be saved? (The default is my home folder.)

After my answers:
- Give me the complete updated script, changing only what my answers require, with the SETTINGS and BUTTONS sections filled in. Keep the web page's JavaScript old-style (var, function, XMLHttpRequest; no arrow functions, fetch, let or const) so it still runs on old Safari.
- Give me step-by-step setup instructions for my operating system: installing Python (the script needs nothing else installed; keep it that way and don't add pip packages), any permissions (such as macOS Accessibility or a Windows firewall prompt), how to run it, and how to open the address on the iPad.
- Tell me how to test it, and the three most likely things to go wrong for my setup.
- Don't put my name, usernames or file paths into anything I might share.
```

### Prompt B: fill in the form, then ask Claude to tailor it

Copy this, fill in the blanks, and paste it into Claude along with the script.

```text
Please tailor the attached ipad_mouse_generic.py to my setup and give me the finished script plus setup steps for my operating system. Ask me about anything I left blank or that looks like it could cause a problem.

iPad model:
iPad software version (Settings > General > About):
Browser on the iPad:
Landscape or portrait:

Computer operating system and version:
Python version (python --version):
Computer on Ethernet or Wi-Fi, and iPad on the same router? (yes/no):
VPN, guest network or firewall in the way? (yes/no/don't know):
Computer keyboard layout (US, UK, German, ...):
Audio outputs on my computer and which I want in the mixer (or "all"):

What I will control with it (game or app):

My six buttons (label and action, or "leave unassigned"):
1.
2.
3.
4.
5.
6.

Does the app need keys held longer than a quick tap? (yes/no/don't know):
Cursor speed (slower / fine / faster):
Scroll speed (slower / fine / faster):
Scroll direction (like a phone / reversed):
Anything to remove or add:
```

### Prompt C: it isn't working

```text
My iPad mouse script (ipad_mouse_generic.py, attached) isn't working. Diagnose it one step at a time, most likely cause first, and have me check one thing before moving on.

iPad software version:
Computer operating system:
The status line at the top of the iPad page says (green "connected", red "cannot reach PC", red "error 403", red "script error", or still "starting..."):
What the terminal on my computer prints (paste it):
What I already tried:
```

### Prompt D: change or add something

```text
I'm attaching my current ipad_mouse_generic.py. Make this change and give me the full updated script, keeping the web page's JavaScript old-style so it still works on Safari 9. My iPad software version is: ____.

Change I want:
```

Ideas to ask for: a bigger on-screen keyboard, an F-key row, a media-volume button, buttons with icons, a dark or light color change, a different number of buttons, or starting the script automatically when the computer starts.

---

## 6. Quick fixes for the iPad status line

| What you see | Usually means |
|---|---|
| green **connected** but nothing moves | macOS Accessibility permission is missing, or on Linux you're on Wayland. Look in the computer's terminal for a `bad event:` message. |
| red **error 403** | You opened an old address. Use the exact one the script printed after the latest start. |
| red **cannot reach PC** | Firewall blocking Python (allow Private networks), or the router isolates Wi-Fi devices from wired ones. |
| mixer shows a red message | The message says what's missing, usually the `pactl` command on Linux. Use Prompt C and include the message. |
| red **script error** | The browser is too old for something in the page. Use Prompt C and include the message. |
| stuck on **starting...** | The page's script didn't run at all. Use Prompt C and include your iPad version. |
| "address already in use" in the terminal | Another copy is still running. Close it, or change `PORT`. |
