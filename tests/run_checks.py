#!/usr/bin/env python3
"""Checks SpicyRift's queue, lyrics and files with the real functions, without a window or sound.

    make check                       needs krc, and runs on Linux x86_64
    make check WINE=wine             the Windows code as well
"""
import os, re, shutil, socket, subprocess, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
KRC = os.environ.get("KRC", "krc")
passed = failed = 0
which = ""


def check(name, got, want):
    global passed, failed
    name = which + name
    if got == want: passed += 1
    else:
        failed += 1
        print(f"FAIL {name}\n  want {want!r}\n  got  {got!r}")


def build(tmp, main, host, target):
    """src/<main> with its main() and its window events taken away, and <host> behind it."""
    src = os.path.join(tmp, "src")
    shutil.rmtree(src, ignore_errors=True)
    shutil.copytree(os.path.join(ROOT, "src"), src)

    def sub(name, old, new):
        p = os.path.join(src, name)
        text = open(p).read()
        assert text.count(old) == 1, (name, old)
        open(p, "w").write(text.replace(old, new))
    sub(main, "\nfn main() {", "\nfn player_main() {")
    sub("app_ui.kr", "u64 et = kr_x11_poll_event(xw, ev)", "u64 et = h_poll(xw, ev)")
    if target == "linux":
        sub(main, '"/usr/bin/kdialog"', '"./kdialog"')
        sub("linux_files.kr", "t < end && t < 600", "t < end && t < 70")  # 7 seconds and not a minute
        sub("audio_pulse.kr", "tv[0] = 10;", "tv[0] = 2;")
    else: sub("win_files.kr", 'wf_call("ReplaceFileA", a, 6)', "h_replace(a)")
    code = open(os.path.join(src, main)).read() + "\n" + open(os.path.join(HERE, host)).read()
    if "static u64 cli_argc" not in code: code += "\nstatic u64 cli_argc = 0\nstatic u64 cli_argv = 0\n"
    open(os.path.join(src, main), "w").write(code)
    exe = os.path.join(tmp, "host.exe" if target == "windows" else "host")
    if os.path.exists(exe): os.remove(exe)
    r = subprocess.run([KRC, "--arch=x86_64", "--target=" + target, os.path.join(src, main), "-o", exe], capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(exe): sys.exit("the test program cannot be built:\n" + r.stdout[-3000:] + r.stderr[-3000:])
    return exe


class Player:
    def __init__(self, tmp, main="main.kr", host="player_host.kr", target="linux", run=("timeout", "60")):
        self.exe, self.dir, self.run = build(tmp, main, host, target), os.path.join(tmp, "music"), run
        self.reset()

    def reset(self):
        subprocess.run(["chmod", "-R", "u+rwx", self.dir], stderr=subprocess.DEVNULL)
        shutil.rmtree(self.dir, ignore_errors=True)
        os.makedirs(self.dir)

    def path(self, n): return os.path.join(self.dir, n)

    def put(self, n, text=""):
        p = self.path(n)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").write(text if isinstance(text, bytes) else text.encode())
        return p

    def get(self, n): return open(self.path(n), "rb").read().decode() if os.path.exists(self.path(n)) else None

    def go(self, *steps, cwd=None, umask=0o22):
        r = subprocess.run([*self.run, self.exe, *steps], capture_output=True, cwd=cwd or self.dir, umask=umask)
        t = r.stdout.decode(errors="replace").splitlines()
        return t if r.returncode == 0 else [r.returncode, *t]


def mp3(seconds=2):
    """Frames of silence: MPEG-1 layer III, 128 kbit/s, 44100 Hz, stereo."""
    frame = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)
    return frame * (seconds * 44100 // 1152 + 1)


def queue(p):
    for n in "abcd": p.put(n + ".mp3")
    p.put("c.lrc", "[00:01.00]c\n"); p.put("e.mp3"); p.put("e.txt", "e\n")
    scan = [f"scan={p.path(n)}.mp3" for n in "abc"]
    check("queue: a track that is removed, and one added after it", p.go(*scan, "rm=0", f"scan={p.path('d.mp3')}", "list"),
          ["rm 1", ">0 b.mp3 ", "1 c.mp3 c.lrc", "2 d.mp3 ", "3 tracks"])
    check("queue: the current one is removed", p.go(*scan, "jump=1", "rm=1", "list"), ["rm 1", "0 a.mp3 ", ">1 c.mp3 c.lrc", "2 tracks"])
    check("queue: the current one is the last", p.go(*scan, "jump=2", "rm=2", "list"), ["rm 1", ">0 a.mp3 ", "1 b.mp3 ", "2 tracks"])
    check("queue: one before the current one", p.go(*scan, "jump=2", "rm=0", "list"), ["rm 1", "0 b.mp3 ", ">1 c.mp3 c.lrc", "2 tracks"])
    check("queue: the only one", p.go(scan[0], "rm=0", "list", scan[1], "list"), ["rm 1", "0 tracks", ">0 b.mp3 ", "1 tracks"])
    check("queue: one that is not there", p.go(scan[0], "rm=1", "list"), ["rm 0", ">0 a.mp3 ", "1 tracks"])
    check("queue: moved ones", p.go(*scan, "up=2", "rm=0", "list"), ["rm 1", ">1 c.mp3 c.lrc", "0 b.mp3 ", "2 tracks"])
    all5 = scan + [f"scan={p.path(n)}.mp3" for n in "de"]
    r = p.go(*all5, "shuffle", "rm=2", "rm=3", "list")
    ids = sorted(int(l.lstrip(">").split()[0]) for l in r[2:-1])
    names = {l.split()[1] for l in r[2:-1]}
    check("queue: removed while shuffled, every id is used once", (ids, len(names)), ([0, 1, 2], 3))
    r2 = p.go(*all5, "shuffle", "rm=2", "rm=3", "shuffle", "list")
    check("queue: and the old order comes back", [l.split()[1] for l in r2[2:-1]], sorted(names))
    long = "/" + "x" * 254
    check("queue: a path that does not fit", p.go("addraw=" + long, "addraw=" + long + "x"), ["add 1", "add 0"])
    check("queue: the length and the title go with their track", p.go(*scan, "dur=0=1000", "dur=1=2000", "dur=2=3000", "rm=0", "list", "gen"),
          ["rm 1", ">0 b.mp3  2000 b", "1 c.mp3 c.lrc 3000 c", "2 tracks", "gen 0"])
    deep = "d" * 120 + "/" + "e" * (249 - 120 - 1 - len(p.dir) - 2)        # a folder of 249 bytes takes a name of 5
    p.put(deep + "/a.mp3"); p.put(deep + "/ab.mp3")
    r = p.go("scan=" + p.path(deep), "list")
    check("queue: a folder that is nearly too long", (len(p.path(deep + "/a.mp3")), r), (254, [">0 a.mp3 ", "1 ab.mp3 ", "2 tracks"]))
    for a, b in (("a.mp3", "1 a.lrc"), ("/m/x.y.flac", "1 /m/x.y.lrc"), ("/m.n/track", "1 /m.n/track.lrc"), ("/" + "x" * 250 + ".a", "1 /" + "x" * 250 + ".lrc"),
                 ("/" + "x" * 252 + ".a", "0 ")):
        check(f"queue: the .lrc of {a[-12:]}", p.go("sib=" + a), ["sib " + b])
    p.reset()


LRC = """\ufeff[ti:Song]
[ar:Somebody]
[offset:+100]

[00:01.00]<00:01.00>One <00:01.50>two<00:02.00>
  [00:03.250] three \r
[Chorus]
[00:05]four<3
[00:07.00]
[00:08.00]%s
last, without a time""" % ("long " * 80)


def lyrics(p):
    m = p.put("s.mp3", mp3())
    p.put("s.lrc", LRC)
    load = [f"scan={m}", "load"]
    n = p.go(*load, "lyrics")
    check("lyrics: what is read", (n[0], n[1:4], n[-1]), ("playing 1 frames 1", ["1000 One two 2", "3250 three 0", "5000 four<3 0"], "5 lines, 0 timed"))
    check("lyrics: nothing was timed, nothing is written", (p.go(*load, "save"), p.get("s.lrc") == LRC), (["playing 1 frames 1", "save 1"], True))
    p.go(*load, "time=0=2130", "save")
    check("lyrics: the words move with their line, all else stays", p.get("s.lrc"), LRC.replace("[00:01.00]<00:01.00>One <00:01.50>two<00:02.00>", "[00:02.13]<00:02.13>One <00:02.63>two<00:03.13>"))
    p.put("s.lrc", LRC)
    p.go(*load, "time=0=400", "time=1=4009", "time=2=6000", "time=4=9990", "save")
    check("lyrics: every line as it was written", p.get("s.lrc"),
          LRC.replace("[00:01.00]<00:01.00>One <00:01.50>two<00:02.00>", "[00:00.40]<00:00.40>One <00:00.90>two<00:01.40>")
             .replace("  [00:03.250] three", "  [00:04.00] three").replace("[00:05]four", "[00:06.00]four").replace("last, w", "[00:09.99]last, w"))
    p.put("s.lrc", "\ufeff[00:01.00]a\n")
    p.go(*load, "time=0=2000", "save")
    check("lyrics: the mark of a UTF-8 file stays first", p.get("s.lrc"), "\ufeff[00:02.00]a\n")
    p.put("s.lrc", "[00:02.00]<00:01.00>a <00:02.00>b\n")
    p.go(*load, "time=0=500", "save")
    check("lyrics: no time below zero", p.get("s.lrc"), "[00:00.50]<00:00.00>a <00:00.50>b\n")
    many = "".join(f"[{i // 60:02}:{i % 60:02}.00]line {i}\n" for i in range(400))
    p.put("s.lrc", many)
    r = p.go(*load, "time=255=1000", "save")
    check("lyrics: the lines that are not shown stay", (r[-1], p.get("s.lrc")), ("save 1", many.replace("[04:15.00]", "[00:01.00]")))
    p.put("s.lrc", LRC)
    r = p.go(*load, "time=0=2000", "save", "time=0=3000", "save", "lyrics")
    check("lyrics: saved twice", (p.get("s.lrc").splitlines()[4], r[-1]), ("[00:03.00]<00:03.00>One <00:03.50>two<00:04.00>", "5 lines, 0 timed"))

    os.remove(p.path("s.lrc"))
    p.put("s.txt", "[Verse 1]\nfirst\n\n(softly)\nsecond\n")
    r = p.go(*load, "time=1=1500", "save", "list", "lyrics")
    out = p.get("s.lrc")
    check("lyrics: a .txt gets a time on every line", (re.sub(r"^\[\d\d:\d\d\.\d\d\]first$", "[T]first", out, flags=re.M), p.get("s.txt")),
          ("[Verse 1]\n[T]first\n\n(softly)\n[00:01.50]second\n", "[Verse 1]\nfirst\n\n(softly)\nsecond\n"))
    check("lyrics: and the .lrc is the track's from now on", r[2], ">0 s.mp3 s.lrc 2011 s")
    os.remove(p.path("s.lrc"))
    p.go(*load, "save")
    check("lyrics: no .lrc when none of the .txt was timed", p.get("s.lrc"), None)
    os.remove(p.path("s.txt"))

    text = "inside one\ninside two"
    body = b"\x00eng\x00" + text.encode()
    tag = b"USLT" + len(body).to_bytes(4, "big") + b"\0\0" + body
    n = len(tag)
    p.put("s.mp3", b"ID3\x03\0\0" + bytes([n >> 21 & 127, n >> 14 & 127, n >> 7 & 127, n & 127]) + tag + mp3())
    p.go(*load, "time=0=1000", "time=1=1500", "save")
    check("lyrics: those inside the mp3", p.get("s.lrc"), "[00:01.00]inside one\n[00:01.50]inside two")

    os.remove(p.path("s.lrc"))
    r = p.go(*load, "time=0=1000", "time=1=1500", "save", "time=1=1700", "save")
    check("lyrics: those inside the mp3, saved twice", (r[1:], p.get("s.lrc")), (["save 1", "save 1"], "[00:01.00]inside one\n[00:01.70]inside two"))
    p.put("s.lrc", "[ti:Mine]\n[by:me]\n")
    r = p.go(*load, "time=0=1000", "save", "lyrics")
    check("lyrics: those inside the mp3 do not replace a .lrc", (r[1:], p.get("s.lrc")), (["save 0", "1000 inside one 0", r[3], "2 lines, 1 timed"], "[ti:Mine]\n[by:me]\n"))
    p.put("s.mp3", mp3()); p.put("s.lrc", "[00:01.00]a\n" * 9)
    check("lyrics: a file that cannot be read whole is not read", p.go(f"scan={m}", f"deny=0={9 * 12}", "load", "lyrics"), ["playing 1 frames 1", "0 lines, 0 timed"])

    if os.getuid() != 0:
        p.put("s.mp3", mp3()); p.put("s.lrc", LRC)
        os.chmod(p.dir, 0o500); os.chmod(p.path("s.lrc"), 0o400)
        r = p.go(*load, "time=0=2000", "save", "lyrics")
        os.chmod(p.dir, 0o700); os.chmod(p.path("s.lrc"), 0o600)
        check("lyrics: a save that fails keeps the times", (r[1], r[-1], p.get("s.lrc") == LRC), ("save 0", "5 lines, 1 timed", True))
    p.put("t.mp3", mp3()); p.put("t.lrc", "[00:01.00]other\n")
    r = p.go(f"scan={p.dir}", "load", "jump=1", "load", "lyrics")
    check("lyrics: the next track's", r[-2:], ["1000 other 0", "1 lines, 0 timed"])
    os.remove(p.path("t.mp3"))
    r = p.go(f"scan={m}", "addraw=" + p.path("t.mp3"), "load", "jump=1", "load", "lyrics")
    check("lyrics: none of the last track's when the next one is gone", r[2:], ["playing 0 frames 0", "0 lines, 0 timed"])
    check("lyrics: nothing is left to play", p.go(*load, "rm=0", "unload"), ["playing 1 frames 1", "rm 1", "playing 0 raw 0 lines 0"])
    p.reset()


def sync_mode(p):
    """Timing lines by hand: L, Enter on the beat, L."""
    L, ENTER, BACK, N = "key=108", "key=65293", "key=65288", "key=110"
    m = p.put("s.mp3", mp3()); p.put("s.lrc", "[00:01.00]a\n[00:02.00]b\n"); p.put("t.mp3", mp3()); p.put("t.lrc", "[00:01.00]t\n")
    load = [f"scan={p.dir}", "load"]
    r = p.go(*load, L, "step", "pos=1500", ENTER, "step", L, "step", "save")
    check("sync: L, a line, L", (r[1:], p.get("s.lrc")), (["flags 40 sync 1 line 0 slot 0", "flags 0 sync 1 line 1 slot 0", "flags 128 sync 0 line 1 slot 0", "save 1"], "[00:01.50]a\n[00:02.00]b\n"))
    r = p.go(*load, L, "step", "pos=100", ENTER, "step", "pos=1900", ENTER, "step", "save")
    check("sync: the last line ends it", (r[-2:], p.get("s.lrc")), (["flags 128 sync 0 line 2 slot 0", "save 1"], "[00:00.10]a\n[00:01.90]b\n"))
    r = p.go(*load, L, "step", "pos=1000", ENTER, "step", "ended", "step", "save", "ended", "step")
    check("sync: the song ends first", (r[3:], p.get("s.lrc")), (["flags 128 sync 0 line 1 slot 0", "save 1", "flags 16 sync 0 line 1 slot 1"], "[00:01.00]a\n[00:01.90]b\n"))
    # the bar at the bottom: in a narrow window, nothing is drawn or clicked where something else is
    flags = lambda *a: [int(l.split()[1]) for l in p.go(*load, *a) if str(l).startswith("flags")]
    bar = lambda w, x, *a: flags(f"size={w}=720", *a, f"click={x}=688", "step")
    shows = lambda w, field, *a: p.go(*load, "now=0", f"size={w}=720", *a, f"shows={field}")[-1]
    check("the volume slider", (bar(720, 540), bar(682, 447), bar(683, 448)), ([1088], [0], [1088]))
    check("no room for it", (bar(720, 243, "queue=1"), bar(720, 273, "queue=1")), ([0], [16]))
    check("the volume slider is drawn where it works", [shows(*a) for a in ((720, "96=70"), (682, "96=70"), (683, "96=70"), (720, "96=70", "queue=1"), (1120, "96=70", "queue=1"))],
          ["shows 1", "shows 0", "shows 1", "shows 0", "shows 1"])
    check("the fullscreen button", [bar(*a) for a in ((320, 280), (306, 266), (307, 266), (480, 135, "queue=1"))], [[256], [0], [256], [16]])
    check("and it is drawn where it works", [shows(*a) for a in ((320, "2048=1"), (306, "2048=1"), (307, "2048=1"), (480, "2048=1", "queue=1"))], ["shows 1", "shows 0", "shows 1", "shows 0"])
    check("the title and the time end before the previous button", (shows(720, "248=1"), shows(320, "248=1")), ("shows 1", "shows 0"))
    check("the background of a 4K window reaches its edge", [p.go("size=3840=2160", f"colors={x}={x + 600}")[-1] for x in (1000, 2600, 3200)] + [p.go("size=2880=5120", "colors=1000=1600")[-1]], ["colors 1 1"] * 4)
    clock = lambda x: p.go(*load, "pos=1000", "size=720=720", "queue=1", f"click={x}=694", "step", "state=248")[-1]
    check("previous does not switch the time as well", (clock(119), clock(121)), ("state 1", "state 0"))
    check("the time is not previous", (bar(720, 119, "queue=1"), bar(720, 120, "queue=1"), bar(1120, 454), bar(1120, 455)), ([0], [16], [0], [16]))
    drag = lambda *a: p.go(*load, *a, "step", "state=232", "state=240")[1:]
    for w in (720, 1120):                                                  # 90 of 100: the queue opens, and the pointer is far right of the slider
        x = w - 232 + 99
        check(f"a drag of the volume ends when the slider moves ({w})", drag(f"size={w}=720", f"click={x}=688", "step", "queue=1", f"move={x + 1}"),
              ["flags 1088 sync 0 line 0 slot 0", "flags 1024 sync 0 line 0 slot 0", "state 90", "state 0"])
    check("a drag of the volume", drag("size=720=720", "click=587=688", "step", "move=543", "step", "release"),
          ["flags 1088 sync 0 line 0 slot 0", "flags 64 sync 0 line 0 slot 0", "flags 1024 sync 0 line 0 slot 0", "state 50", "state 0"])
    check("a drag of the position ends too", p.go(*load, "size=1120=720", "click=1000=644", "step", "queue=1", "move=1001", "step", "state=240")[-2:], ["flags 0 sync 0 line 0 slot 0", "state 0"])
    for q in (1, 0):
        check(f"a drag of the position while the queue slides to {q}", p.go(*load, "dur=0=100000", "dt=16", "size=1120=720", f"queue={1 - q}", f"toggle={q}", *["step"] * 5, "click=300=644", "step", "move=400", "step", "state=240")[-2:], ["flags 32 sync 0 line 0 slot 0", "state 1"])
    check("a drag without an end is over at the next press", p.go(*load, "size=1120=720", "click=987=688", "step", "move=940", "step", "click=300=300", "step", "move=990", "step", "state=240")[-3:], ["flags 1024 sync 0 line 0 slot 0", "flags 0 sync 0 line 0 slot 0", "state 0"])
    check("another button does not end a drag", p.go(*load, "size=1120=720", "click=987=688", "step", "release=3", "step", "state=240", "release", "step", "state=240")[2:], ["flags 0 sync 0 line 0 slot 0", "state 2", "flags 1024 sync 0 line 0 slot 0", "state 0"])
    def again(*names):
        p.reset()
        for n in names: p.put(n + ".mp3", mp3()); p.put(n + ".lrc", f"[00:01.00]{n}1\n[00:02.00]{n}2\n")
    timed = [f"scan={p.dir}", "load", L, "shell", "pos=1500", ENTER, "shell"]
    ONE, TWO = "flags 128 sync 0 line 1 slot 0", "[00:01.50]s1\n[00:02.00]s2\n"
    # every way to leave a track: the times are in its file before that, and in no other one
    for how, steps, then in (("N", [N], "flags 16 sync 0 line 1 slot 1"), ("P", ["key=112"], "flags 16 sync 0 line 1 slot 2"),
                             ("the next button", ["click=635=688"], "flags 16 sync 0 line 1 slot 1"), ("the previous button", ["click=485=688"], "flags 16 sync 0 line 1 slot 2"),
                             ("next from outside", ["mpris=5"], "flags 16 sync 0 line 1 slot 1"), ("previous from outside", ["mpris=6"], "flags 16 sync 0 line 1 slot 2"),
                             ("a row of the queue", ["queue=1", f"click=900={78 + 88 + 9}"], "flags 16 sync 0 line 1 slot 2"),
                             ("its own row", ["queue=1", "click=900=87"], "flags 16 sync 0 line 1 slot 0"),
                             ("its removal", ["queue=1", "click=1090=87"], "flags 16 sync 0 line 1 slot 0"),
                             ("Escape", ["key=65307"], "flags 1 sync 0 line 1 slot 0"), ("the window is closed", ["close"], "flags 1 sync 0 line 1 slot 0")):
        again("s", "t", "u")
        r = p.go(*timed, *steps, "shell", "timing", "shell", "timing", "shell")
        check(f"sync: left by {how}", (r[3:], p.get("s.lrc"), p.get("t.lrc"), p.get("u.lrc")),
              (["shown 0 " + ONE, "timing 1", "shown 0 " + then, "timing 0", "shown 0 " + re.sub(r"flags \d+", "flags 0", then)], TWO, "[00:01.00]t1\n[00:02.00]t2\n", "[00:01.00]u1\n[00:02.00]u2\n"))
        if os.getuid() != 0:                                               # and when that fails: not the first time, but the second
            again("s", "t", "u")
            os.chmod(p.path("s.lrc"), 0o400)
            r = p.go(*timed, *steps, "shell", "shell", "timing", *steps, "shell", "timing")
            check(f"sync: left by {how}, and no file can be written", r[3:], ["shown 1 " + ONE, "shown 1 " + ONE.replace("128", "0"), "timing 1", r[6], "timing 0" if "flags 1 " not in then else "timing 1"])
            check(f"sync: the second {how} leaves it", r[6].split(" ", 2)[2], then)
    again("s", "t", "u")
    r = p.go(*timed, N, "then=108", "shell", "shell", "shell")             # L right after N: it waits, and is for the next track
    check("sync: a key that comes before the save is done waits", (r[3:], p.get("s.lrc")), (["shown 0 " + ONE, "shown 0 flags 16 sync 0 line 1 slot 1", "shown 0 flags 40 sync 1 line 0 slot 1"], TWO))
    # the save and what leaves the track in one step
    for how, first in (("L", [L]), ("the song's end", ["ending"])):
        for then, want, leaves in ((N[4:], "flags 16 sync 0 line 1 slot 1", "N"), ("65307", "flags 1 sync 0 line 1 slot 0", "Escape")):
            if how != "L" and leaves != "N": continue
            again("s", "t", "u")
            r = p.go(*timed, *first, f"{'then' if how == 'L' else 'key'}={then}", "shell", "shell")
            check(f"sync: {how}, and {leaves} in the same step", (r[3:], p.get("s.lrc"), p.get("t.lrc")), (["shown 0 " + ONE, "shown 0 " + want], TWO, "[00:01.00]t1\n[00:02.00]t2\n"))
    again("s", "t")
    r = p.go(*timed, "pos=1900", ENTER, "then=110", "shell", "shell")
    check("sync: the last line, and N in the same step", (r[3:], p.get("s.lrc")), (["shown 0 flags 128 sync 0 line 2 slot 0", "shown 0 flags 16 sync 0 line 2 slot 1"], "[00:01.50]s1\n[00:01.90]s2\n"))
    again("s", "t"); os.remove(p.path("t.lrc"))
    r = p.go(f"scan={p.dir}", "load", N, "then=108", "shell", "shell", "timing")
    check("sync: N, and L in the same step: there is nothing to time in the next track", r[1:], ["shown 0 flags 16 sync 0 line 0 slot 1", "shown 0 flags 0 sync 0 line 0 slot 1", "timing 0"])
    for how, step, slot in (("N", [N], 1), ("a row of the queue", ["queue=1", f"click=900={78 + 88 + 9}"], 2)):
        again("s", "t", "u")
        r = p.go(*timed, *step, "shell", "ending", "shell", "shell")
        check(f"sync: left by {how}, the song ends during the save, and only one counts", r[3:], ["shown 0 " + ONE, f"shown 0 flags 16 sync 0 line 1 slot {slot}", f"shown 0 flags 0 sync 0 line 1 slot {slot}"])
    again("s", "t", "u")
    r = p.go(*timed, "mpris=6", "ending", "shell", "shell", "shell")       # the song ends in the same step: only one of them counts
    check("sync: left from outside as the song ends", r[3:], ["shown 0 " + ONE, "shown 0 flags 16 sync 0 line 1 slot 2", "shown 0 flags 0 sync 0 line 1 slot 2"])
    again("s", "t")
    r = p.go(*timed, "queue=1", "click=1090=131", "shell", "list")
    check("sync: another track is removed meanwhile", (r[3:5], p.get("s.lrc")), (["shown 0 flags 0 sync 1 line 1 slot 0", ">0 s.mp3 s.lrc 2011 s"], "[00:01.00]s1\n[00:02.00]s2\n"))
    again("s")
    r = p.go(*timed, "queue=1", "click=1090=87", "shell", "shell", "list")
    check("sync: the only track is removed", (r[4:], p.get("s.lrc")), (["shown 0 flags 8 sync 0 line 1 slot 0", "0 tracks"], TWO))
    again("s", "t")
    if os.getuid() != 0:
        os.chmod(p.path("s.lrc"), 0o400)
        r = p.go(*timed, "ended", "shell", "now=9000", "ended", "shell", N, "shell", "ended", "shell")
        check("sync: the song ends, and no file can be written", r[3:], ["shown 1 " + ONE, "shown 1 flags 0 sync 0 line 1 slot 0", "shown 1 flags 16 sync 0 line 1 slot 1", "shown 1 flags 16 sync 0 line 1 slot 0"])
        r = p.go(*timed, L, "shell", "now=9000", L, "shell", L, "shell", "timing")
        check("sync: L twice tries again", r[3:], ["shown 1 " + ONE, "shown 0 flags 40 sync 1 line 0 slot 0", "shown 1 flags 128 sync 0 line 0 slot 0", "timing 1"])
        os.chmod(p.path("s.lrc"), 0o400)
        r = p.go(*timed, L, "shell", "now=100", L, "shell", "chmod=384=" + p.path("s.lrc"), L, "shell", "timing")
        check("sync: and when that works, nothing is left to say", (r[3:], p.get("s.lrc")), (["shown 1 " + ONE, "shown 1 flags 40 sync 1 line 0 slot 0", "shown 0 flags 128 sync 0 line 0 slot 0", "timing 0"], TWO))
        again("s")
        os.chmod(p.path("s.lrc"), 0o400)
        r = p.go(*timed, "queue=1", "click=1090=87", "shell", "shell", "click=1090=87", "shell", "timing", "list")
        check("sync: the only track is removed, and no file can be written", r[5:], ["shown 1 flags 8 sync 0 line 1 slot 0", "timing 0", "0 tracks"])
    again("s")
    r = p.go(*timed, BACK, "shell", "lyrics", L, "shell")
    check("sync: Backspace takes the time back", (r[3:], p.get("s.lrc")), (["shown 0 flags 0 sync 1 line 0 slot 0", "1000 s1 0", "2000 s2 0", "2 lines, 0 timed", "shown 0 flags 128 sync 0 line 0 slot 0"], "[00:01.00]s1\n[00:02.00]s2\n"))
    r = p.go(*timed, BACK, "shell", "pos=1700", ENTER, "shell", BACK, "shell", BACK, "shell", "lyrics")
    check("sync: and again", r[-3:], ["1000 s1 0", "2000 s2 0", "2 lines, 0 timed"])
    if os.getuid() != 0:
        os.chmod(p.path("s.lrc"), 0o400)
        r = p.go(*timed, L, "shell", L, "shell", "pos=1100", ENTER, "shell", BACK, "shell", "lyrics")
        check("sync: no file could be written, and Backspace in the second round brings the first one's time back, not saved yet", r[-3:], ["1500 s1 0", "2000 s2 0", "2 lines, 1 timed"])
    p.reset()


ACL_DEFAULT = bytes.fromhex("02000000" "01000700ffffffff" "02000700feff0000" "04000500ffffffff" "10000700ffffffff" "20000500ffffffff")   # a folder's: user 65534 rwx


def saving(p):
    """save_file."""
    f = p.path("f")
    check("saving: a new file", (p.go(f"fill={f}=5000"), p.get("f") == "x" * 5000, os.listdir(p.dir)), (["write 1"], True, ["f"]))
    p.put("f", "old\n" * 2000)
    check("saving: one that fails leaves the old file", (p.go("full", f"fill={f}=5000"), p.get("f") == "old\n" * 2000, os.listdir(p.dir)), (["write 0"], True, ["f"]))
    check("saving: and no new one", (p.go("full", f"fill={p.path('g')}=5000"), os.listdir(p.dir)), (["write 0"], ["f"]))
    check("saving: shorter than before", (p.go(f"fill={f}=3"), p.get("f")), (["write 1"], "xxx"))
    os.makedirs(p.path("real")); os.rename(f, p.path("real/r")); os.chmod(p.path("real/r"), 0o640); os.symlink("real/r", f)
    check("saving: through a link", (p.go(f"fill={f}=4"), os.path.islink(f), p.get("real/r"), oct(os.stat(f).st_mode & 0o7777), os.listdir(p.path("real"))),
          (["write 1"], True, "xxxx", "0o640", ["r"]))
    if os.getuid() != 0:
        os.chmod(p.path("real/r"), 0o400)
        check("saving: a read-only file stays", (p.go(f"fill={f}=5"), p.get("real/r")), (["write 0"], "xxxx"))
        p.put("real/r2", "old\n" * 2000)
        os.chmod(p.path("real"), 0o500)
        check("saving: inside, where no file can be made beside it", (p.go(f"fill={p.path('real/r2')}=5"), p.get("real/r2")), (["write 1"], "xxxxx"))
        os.chmod(p.path("real"), 0o700); p.put("real/r2", "old\n" * 2000); os.chmod(p.path("real"), 0o500)
        check("saving: and the old text comes back there", (p.go("full", f"fill={p.path('real/r2')}=5000"), p.get("real/r2") == "old\n" * 2000), (["write 0"], True))
        check("saving: in a folder that takes none", p.go(f"fill={p.path('real/new')}=5"), ["write 0"])
    p.reset()
    left = lambda: [n for n in os.listdir(p.dir) if "tmp" in n]
    old = "old\n" * 100

    def fresh():
        p.reset()
        p.put("f", old)
        return os.stat(f).st_ino
    for umask, mode in ((0o77, "0o600"), (0o22, "0o644")):
        check(f"saving: a new file with umask {umask:o}", (p.go(f"fill={p.path('n')}=5", umask=umask), oct(os.stat(p.path("n")).st_mode & 0o777)), (["write 1"], mode))
        os.remove(p.path("n"))
    n = p.path("n")
    check("saving: every name beside it is taken", (p.go(f"taken=100={n}", f"fill={n}=5"), p.get("n"), len(left())), (["write 0"], None, 100))
    p.reset()
    os.symlink("gone/far", n)
    check("saving: a link to a file that is not there stays", (p.go(f"fill={n}=5", f"fill={n}=5=3"), os.path.islink(n), os.listdir(p.dir)), (["write 0", "write 0"], True, ["n"]))
    p.reset()
    for how, deny in (("", []), (" on a disk without hard links", ["deny=86"])):
        t = p.put("t", "new"); p.put("n", "old")
        check("saving: a file that was made meanwhile stays" + how, (p.go(*deny, f"putnew={t}={n}"), p.get("n"), p.get("t")), (["put 0"], "old", "new"))
        os.remove(n)
        check("saving: the new file gets its name" + how, (p.go(*deny, f"putnew={t}={n}"), p.get("n"), p.get("t")), (["put 1"], "new", None))
    node = fresh()
    check("saving: a new file in its place, and nothing beside it", (p.go(f"fill={f}=5"), p.get("f"), left(), os.stat(f).st_ino != node), (["write 1"], "xxxxx", [], True))
    long = p.path("n" * 250)
    check("saving: a name as long as they get", (p.go(f"fill={long}=5", f"fill={long}=6"), p.get(long), left()), (["write 1", "write 1"], "xxxxxx", []))
    fresh()
    check("saving: only a new file", (p.go(f"fill={f}=5=3", f"fill={p.path('n')}=5=3"), p.get("f") == old, p.get("n"), left()), (["write 0", "write 1"], True, "xxxxx", []))
    fresh()
    check("saving: the names for the new file are taken, and those files stay", (p.go(f"taken=2={f}", f"fill={f}=5"), p.get("f"), [p.get(n) for n in left()]), (["write 1"], "xxxxx", ["", ""]))
    node = fresh()
    check("saving: another one each time", (p.go(f"fill={f}=5", f"taken=1={f}", f"fill={f}=6"), p.get("f"), [p.get(n) for n in left()]), (["write 1", "write 1"], "xxxxxx", [""]))
    node = fresh()
    try: os.setxattr(f, "user.x", b"1")
    except OSError: print("not checked: files with attributes (this disk has none)")
    else: check("saving: a file with attributes, as access lists are, keeps them", (p.go(f"fill={f}=5"), p.get("f"), os.listxattr(f), os.stat(f).st_ino == node, left()), (["write 1"], "xxxxx", ["user.x"], True, []))
    node = fresh()
    try: os.setxattr(p.dir, "system.posix_acl_default", ACL_DEFAULT)
    except OSError: print("not checked: folders with an access list for new files (this disk has none)")
    else:
        os.chmod(f, 0o660)
        check("saving: a file does not get the access list of its folder", (p.go(f"fill={f}=5"), p.get("f"), os.listxattr(f), os.stat(f).st_ino == node, left()), (["write 1"], "xxxxx", [], True, []))
        os.removexattr(p.dir, "system.posix_acl_default")
    fresh()
    os.link(f, p.path("twin"))
    check("saving: both names of a file stay the same file", (p.go(f"fill={f}=5"), p.get("f"), p.get("twin"), left()), (["write 1"], "xxxxx", "xxxxx", []))
    groups = [g for g in os.getgroups() if g != os.getgid()]
    if groups:
        fresh()
        os.chown(f, -1, groups[0])
        check("saving: a file of another group keeps it", (p.go(f"fill={f}=5"), p.get("f"), os.stat(f).st_gid, left()), (["write 1"], "xxxxx", groups[0], []))
    fchmod, rename, fsync, close, ftruncate, read = (f"deny={n}" for n in (91, 82, 74, 3, 77, 0))
    for what, deny in (("permissions", fchmod), ("the rename", rename)):
        node = fresh()
        check(f"saving: a disk without {what}", (p.go(deny, f"fill={f}=5"), p.get("f"), os.stat(f).st_ino == node, left()), (["write 1"], "xxxxx", True, []))
    for what, deny in (("fsync", fsync), ("close", close)):
        fresh()
        check(f"saving: {what} fails", (p.go(deny, f"fill={f}=5", f"fill={p.path('n')}=5"), p.get("f") == old, os.listdir(p.dir)), (["write 0", "write 0"], True, ["f"]))
    fresh()
    check("saving: no room beside it", (p.go("full", rename, f"fill={f}=5000"), p.get("f") == old), (["write 0"], True))
    os.link(f, p.path("twin"))
    check("saving: no room inside it, the old text comes back and no more", (p.go("full", f"fill={f}=5000"), p.get("f") == old), (["write 0"], True))
    check("saving: it cannot be read first", (p.go(read, f"fill={f}=5"), p.get("f") == old), (["write 0"], True))
    check("saving: shorter, and then fsync fails: all of the old text is put back", (p.go(fsync, f"fill={f}=5"), p.get("f") == old), (["write damaged"], True))
    for what, deny in (("fsync", fsync), ("ftruncate", ftruncate), ("close", close)):
        check(f"saving: {what} fails twice, inside", p.go(deny, f"fill={f}=5"), ["write damaged"])
    fresh()
    os.link(f, p.path("twin"))
    check("saving: the old text cannot be put back", p.go("full", "deny=1=400", f"fill={f}=5000"), ["write damaged"])
    p.reset()


def the_end(p):
    for n in (1, 2, 15): check(f"end: signal {n} is kept back and seen", p.go("hold", f"signal={n}"), ["signal 0 1"])
    start = time.time()
    check("end: a player that hangs is ended all the same", (p.go("hold", "hang=15"), 2 < time.time() - start < 6), ([143], True))
    k = p.put("kdialog", f"#!{sys.executable} -I\nprint(next(l for l in open('/proc/self/status') if 'SigBlk' in l) + 'a.mp3')\n"); os.chmod(k, 0o755)   # sh unblocks them itself
    check("end: the dialog does not keep signals back", p.go("hold", "dialog"), ["dialog 1 0", "SigBlk:\t" + "0" * 16, "a.mp3"])
    start = time.time()
    check("end: one that hangs after a file was saved", (p.go("hold", f"fill={p.path('n')}=5", "hang=15"), time.time() - start < 6), ([143, "write 1"], True))
    start = time.time()
    check("end: and one that does not finish saving", (p.go("hold", "stuck", "hang=15"), 5 < time.time() - start < 9), ([143], True))
    for what in ("seen", "during"): check(f"end: there is time to save ({what})", p.go("hold", what + "=15"), ["saved"])
    p.put("kdialog", "#!/bin/sh\ngrep SigIgn /proc/self/status\n")
    r = p.go("pipe", "dialog")
    check("end: what goes away does not end the player, and the dialog is as ever", (r[:2], [int(x.split()[1], 16) & 0x1000 for x in r[2:]]), (["pipe 1", "dialog 1 0"], [0]))
    p.put("kdialog", "#!/bin/sh\necho a.mp3\nexec >&-\nsleep 0.5\nkill -TERM $PPID\nexec sleep 20\n")
    start = time.time()
    check("end: a signal closes a dialog that has answered", (p.go("hold", "dialog"), time.time() - start < 3), (["dialog 0 1", ""], True))
    p.put("kdialog", "#!/bin/sh\nhead -c 200000 /dev/zero | tr '\\0' x\n")
    check("end: an answer that is too long", [len(str(x)) for x in p.go("dialog")], [len("dialog 1 0"), 249])
    p.put("kdialog", "#!/bin/sh\nkill -TERM $PPID\nexec sleep 20\n")
    start = time.time()
    check("end: a signal closes the dialog", (p.go("hold", "dialog"), time.time() - start < 3), (["dialog 0 1", ""], True))
    p.reset()
    r = subprocess.run(["nohup", p.exe, "hold", "signal=1"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    check("end: one that is ignored stays so", r.stdout.split("\n")[0], "signal 0 0")


def sound(p):
    """A sound server that takes the connection, and then ends it or says nothing."""
    path = p.path("s.sock")
    for what, want in (("ends it", 0), ("says nothing", 5)):
        srv = socket.socket(socket.AF_UNIX); srv.bind(path); srv.listen(64)
        kept, stop = [], threading.Event()
        def serve():
            while not stop.is_set():
                try: c = srv.accept()[0]
                except OSError: return
                if want: kept.append(c)
                else: c.close()
        threading.Thread(target=serve, daemon=True).start()
        start = time.time()
        check(f"sound: a server that {what}", (p.go("pipe", "sound=" + path), want <= time.time() - start < want + 4), (["pipe 1", "111 0 left open"], True))
        p.put("a.mp3", mp3(60))
        check(f"sound: the window and the track go on with a server that {what}", p.go("pipe", f"scan={p.path('a.mp3')}", "load", "play=" + path), ["pipe 1", "playing 1 frames 1", "free 1", "plays on 1"])
        stop.set(); srv.shutdown(socket.SHUT_RDWR); srv.close(); p.reset()


def windows(p):
    """What only the Windows code does. The host makes a track of 2 lines, `s`."""
    win = lambda n: "Z:" + p.path(n).replace("/", "\\")
    left = lambda: [n for n in os.listdir(p.dir) if "tmp" in n]
    f, old = p.path("f"), "old\n" * 100
    check("the window is put where it fits", p.go("fit=1136=1920", "fit=1036=1024", "fit=1000=1024", "fit=904=1024", "fit=905=1024"), ["fit 120", "fit 0", "fit 24", "fit 120", "fit 119"])
    check("saving: a new file", (p.go(f"fill={win('f')}=5=1"), p.get("f"), left()), (["write 1"], "xxxxx", []))
    p.put("f", old)
    node = os.stat(f).st_ino
    check("saving: over another one, with a new file", (p.go(f"fill={win('f')}=5=1"), p.get("f"), left(), os.stat(f).st_ino != node), (["write 1"], "xxxxx", [], True))
    check("saving: only a new file", (p.go(f"fill={win('f')}=6=3"), p.get("f"), left()), (["write 0"], "xxxxx", []))
    os.link(f, p.path("twin"))
    check("saving: both names of a file stay the same file", (p.go(f"fill={win('f')}=7=1"), p.get("f"), p.get("twin"), left()), (["write 1"], "x" * 7, "x" * 7, []))
    p.reset(); p.put("f", old)
    check("saving: the old file lost its name, and the new one could not get it", (p.go("lose=1", f"fill={win('f')}=5=1"), p.get("f"), left()), (["write 1"], "xxxxx", []))
    p.reset(); p.put("f", old)
    check("saving: nothing happened", (p.go("lose=2", f"fill={win('f')}=5=1"), p.get("f"), left()), (["write 1"], "xxxxx", []))
    p.reset()
    deep = "d" * (244 - len(win("")))                                      # `deep\n` fits, and the name of a file beside it does not
    os.makedirs(p.path(deep))
    check("saving: a new file in a folder with a long name", (p.go(f"fill={win(deep)}\\n.lrc=5=1"), p.get(deep + "/n.lrc"), os.listdir(p.path(deep))), (["write 1"], "xxxxx", ["n.lrc"]))
    node = os.stat(p.path(deep + "/n.lrc")).st_ino
    check("saving: and over it, with a new file", (p.go(f"fill={win(deep)}\\n.lrc=6=1"), p.get(deep + "/n.lrc"), os.listdir(p.path(deep)), os.stat(p.path(deep + "/n.lrc")).st_ino != node), (["write 1"], "xxxxxx", ["n.lrc"], True))
    for n in range(230, 242):                                              # .spicyrift-36-1.tmp fits into most, and with .old into fewer
        name = "g" * (n - len(win("")))
        p.put(name + "/n.lrc", old)
        check(f"saving: no copy of the old file stays in a folder whose name has {n} letters", (p.go(f"fill={win(name)}\\n.lrc=6=1"), p.get(name + "/n.lrc"), os.listdir(p.path(name))), (["write 1"], "xxxxxx", ["n.lrc"]))
    mine = [f"~{i}.tmp{e}" for i in range(1, 10) for e in ("", ".old", ".ol0") if i < 4 or e]      # ~4.tmp is free, and ~4.tmp.old is not
    for n in mine: p.put(deep + "/" + n, n)
    check("saving: names that are taken there stay", (p.go(f"fill={win(deep)}\\n.lrc=7=1", f"fill={win(deep)}\\m.lrc=5=1"), p.get(deep + "/n.lrc"), p.get(deep + "/m.lrc"), sorted(os.listdir(p.path(deep))), [p.get(deep + "/" + n) for n in mine]), (["write 1", "write 1"], "xxxxxxx", "xxxxx", sorted(mine + ["n.lrc", "m.lrc"]), mine))
    p.reset()
    for n in (242, 248):
        deep = "e" * (n - len(win("")))
        p.put(deep + "/a.mp3", mp3())
        check(f"queue: a folder whose name has {n} letters", p.go(f"scan={win(deep)}", "list"), ["0 a.mp3", "1 tracks"])
        p.reset()
    p.put("s.mp3", mp3()); p.put("s.lrc", "[00:01.00]a\n[00:02.00]b\n")
    check("sync: the user does not log off after all", (p.go(f"scan={win('')}", "load", "time=0=1500", "sync", "logoff=0"), p.get("s.lrc")), (["2011 ms", "logoff"], "[00:01.00]a\n[00:02.00]b\n"))
    check("sync: the user logs off", (p.go(f"scan={win('')}", "load", "time=0=1500", "logoff=0", "sync", "logoff=0", "logoff=1"), p.get("s.lrc")), (["2011 ms", "logoff", "logoff", "logoff"], "[00:01.50]a\n[00:02.00]b\n"))
    p.reset(); p.put("a.mp3", mp3()); p.put("a.txt", "a\n"); p.put("b.mp3", mp3()); p.put("b.txt", "b\n")
    check("auto: the thread runs, and again", p.go(f"scan={win('')}a.mp3", "due", "thread", "wait", f"scan={win('')}b.mp3", "due", "thread", "wait", "due"), ["due 1", "ended, 1 failed", "due 1", "ended, 2 failed", "due 0"])
    p.reset()


def auto_sync(p):
    check("auto: the list of those that failed", p.go("fails=128", "fails=200"), ["fails 1 1 0 1", "fails 0 1 0 1"])
    m = p.put("a.mp3", mp3()); p.put("b.mp3", mp3()); p.put("b.lrc", "[00:01.00]b\n"); p.put("b.txt", "b\n")
    check("auto: nothing to do", p.go(f"scan={p.dir}", "due", "due"), ["due 0", "due 0"])
    p.put("a.txt", "a\n")
    check("auto: once for every change", p.go(f"scan={p.dir}", "due"), ["due 1"])
    check("auto: without a model it ends, and no .lrc is left", (p.go(f"scan={p.dir}", "due", "thread", "wait", "due", "due"), p.get("a.lrc")), (["due 1", "done 0", "due 0", "due 0"], None))
    p.put("d.mp3", mp3())
    check("auto: what failed is not tried again", p.go(f"scan={m}", "due", "thread", "wait", f"scan={p.path('d.mp3')}", "due"), ["due 1", "done 0", "due 0"])
    os.remove(p.path("d.mp3"))
    check("auto: the thread cannot be started", p.go(f"scan={m}", "due", "deny=56", "thread", "wait", f"scan={p.path('b.mp3')}", "due"), ["due 1", "done 0", "due 1"])
    p.put("c.mp3", mp3()); p.put("c.txt", "c\n")
    check("auto: a track added later", p.go(f"scan={m}", "due", "thread", "wait", f"scan={p.path('c.mp3')}", "due"), ["due 1", "done 0", "due 1"])
    p.reset()

    model = os.environ.get("WHISPER_MODEL", os.path.join(ROOT, "models", "whisper-tiny.en"))
    if not os.path.exists(os.path.join(model, "model.safetensors")):
        print("not checked: the auto-sync itself (no models/whisper-tiny.en)")
        return
    os.makedirs(p.path("models")); os.symlink(os.path.abspath(model), p.path("models/whisper-tiny.en"))
    a, b = p.put("a.mp3", mp3(3)), p.put("b.mp3", mp3(3))
    words = " ".join(f"word{i}" for i in range(700))                        # more words, and bytes, than one window takes
    huge = "z" * 70000                                                     # and than 64 KiB
    p.put("b.txt", f"hello there\n{words}\n{huge}\n" + "more of it\n" * 200)
    r = p.go(f"scan={p.dir}", "due", "thread", "wait", "rm=0", "take", "list", "load", "lyrics")
    out = p.get("b.lrc") or ""
    plain = re.sub(r"[<\[]\d\d:\d\d\.\d\d[>\]]", "", out).splitlines()
    check("auto: whole, for the right track", (r[:6], plain), (["due 1", "done 1", "rm 1", "take 1", ">0 b.mp3 b.lrc", "1 tracks"], ["hello there", words, huge] + ["more of it"] * 200))
    stamps = [int(x[0]) * 60000 + int(x[1]) * 1000 + int(x[2]) * 10 for x in re.findall(r"\[(\d\d):(\d\d)\.(\d\d)\]", out)]
    check("auto: the times go up", (stamps == sorted(stamps), len(stamps)), (True, 203))
    os.remove(p.path("b.lrc"))
    r = p.go(f"scan={p.dir}", "due", "thread", "wait", "rm=1", "take", "list")
    check("auto: the track was removed meanwhile", r[-3:], ["take 0", ">0 a.mp3 ", "1 tracks"])
    p.put("a.txt", "hello\n"); p.put("a.lrc", "[00:01.00]by hand\n")
    check("auto: lyrics timed by hand meanwhile stay", (p.go("whisper=" + p.path("a")), p.get("a.lrc")), (["whisper 0"], "[00:01.00]by hand\n"))
    os.remove(p.path("a.lrc"))
    check("auto: the .lrc cannot be written", (p.go("deny=86", "deny=82", "whisper=" + p.path("a")), p.get("a.lrc")), (["whisper 0"], None))
    check("auto: and when it can", p.go("whisper=" + p.path("a")), ["whisper 1"])
    p.reset()


def wiring():
    """What cannot be run here: every player uses the shared functions, and the Android one touches its window under the lock."""
    s = {n: re.sub(r"//[^\n]*", "", open(os.path.join(ROOT, "src", n)).read()) for n in os.listdir(os.path.join(ROOT, "src")) if n.endswith(".kr")}
    for n in ("main.kr", "main_win.kr", "main_fat.kr"):
        for t in ("{ ui_saved(ui, rt_save_current_lrc(rt)) }", "if ui_timing(ui) == 0 {\n            if sync_take(rt + 0x1000)", "if ui_timing(ui) != 0 { rt_save_current_lrc(rt) }", "if sync_take(rt + 0x1000) != 0", "if sync_due(rt + 0x1000) != 0", "{ rt_unload_track(rt) }", "store64(rt + 0x1000, st)"):
            check(f"wiring: {n}: {t[:40]}", s[n].count(t), 1)
        check(f"wiring: {n} drops the old track first", re.search(r"fn rt_load_current_track\(u64 rt\) \{(.*?)rt_drop_lyrics\(rt\).*?(rt_read_whole_file|syscall_raw\(2)", s[n], re.S) is not None, True)
    a = s["main_android_apk.kr"]
    check("wiring: the activity is used under the lock only", sorted(set(re.findall(r"fn (\w+)\(", "".join(m.group(0)[:60] for m in re.finditer(r"\nfn \w+\([^{]*\{.*?\n\}", a, re.S) if "g_activity" in m.group(0))))),
          ["ANativeActivity_onCreate", "on_destroy", "spicy_apk_thread"])
    for f in re.findall(r"\nfn (on_\w+)\([^{]*\{(.*?)\n\}", a, re.S):
        if "g_window" in f[1] or "_iq" in f[1] or "g_activity" in f[1]:
            check(f"wiring: {f[0]} takes the lock", (f[1].count("pthread_mutex_lock(g_ui_lock)"), f[1].count("pthread_mutex_unlock(g_ui_lock)")), (1, 1))
    ints = "open close closedir munmap rename unlink access fsync ftruncate fchmod usleep pthread_create pthread_mutex_lock AInputQueue_getEvent AInputQueue_preDispatchEvent".split()
    check("wiring: what is an int in C is one here", [f for f in ints if re.search(rf"extern fn {f}\([^\n]*-> i32\n", a) is None], [])
    check("wiring: a line that waits for the next window is not in this one", s["whisper_sync.kr"].count("if li > cur_line { M = line_M; end_line = li }"), 1)
    for n, t, c in (("main_fat.kr", "if done != sz { rt_munmap(buf, sz + 16); return 0 }", 2), ("main_win.kr", "if done != sz { rt_munmap(buf, sz + 16); return 0 }", 1),
                    ("main_android_apk.kr", "if got != sz { rt_munmap(buf, sz + 16); return 0 }", 1), ("main.kr", "if got != sz { rt_munmap(buf, sz + 16); return 0 }", 1),
                    ("main_fat.kr", "if ok == 0 { atomic_store(rt + 0x1010, 0) }", 1), ("main_win.kr", "g_sync_pair) == 0 { atomic_store(rt + 0x1010, 0) }", 1),
                    ("main.kr", "g_sync_turn = 1 - g_sync_turn", 1), ("main.kr", "+ 65536 + g_sync_turn * 65536)", 1), ("main_fat.kr", "g_sync_turn = 1 - g_sync_turn", 1), ("main_fat.kr", "g_sync_stks + g_sync_turn * 65536)", 1),
                    ("main.kr", "if sx_signalled() != 0 { break }", 1), ("main_fat.kr", "if sx_signalled() != 0 { break }", 1), ("main.kr", "sx_no_sigpipe(1)\n    sx_hold_signals(1)\n    u64 sstk = rt_mmap(65536)\n", 1), ("main.kr", "if stid < 0 { sx_hold_signals(0) }", 1), ("main_fat.kr", "sx_no_sigpipe(1)\n        sx_hold_signals(1)\n        if rt_spawn_worker(fn_addr(\"sx_signal_thread\"), 0, 0) == 0 { sx_hold_signals(0) }", 1),
                    ("save_over.kr", "    lx_saving(1)\n    i64 r = save_whole(path, buf, len, how)\n    lx_saving(0 - 1)\n", 1), ("main.kr", "{ sx_saving(n) }", 1), ("main_fat.kr", "{ sx_saving(n) }", 1),
                    ("main_fat.kr", "win_bind_ui(ui, rt, fb_bytes)", 1), ("main_win.kr", "win_bind_ui(ui, rt, fb_bytes)", 1),
                    ("main_fat.kr", "if rt_strlen(path) > 250 {", 2), ("main_win.kr", "if rt_strlen(path) > 250 {", 1), ("player_core.kr", "dmb()", 2),
                    ("main_android_apk.kr", "static u64[134] g_sync", 1), ("auto_sync.kr", "const u64 SYNC_BYTES = 1072", 1), ("win_files.kr", 'if wf_bool("MoveFileA", tmp, real, 0, 0, 0) == 0 { return 0 }', 1)):
        check(f"wiring: {n}: {t[:50]}", s[n].count(t), c)
    w = s["win32_platform.kr"]
    check("wiring: Windows: a drag goes on outside the window", re.search(r"0x0201 \{[^}]*w64_c1\(p_SetCapture, hwnd\).*0x0202 \{[^}]*w64_c1\(p_ReleaseCapture, 0\).*0x0215 \{\s*win_push_ev\(xw, 5, 1", w, re.S) is not None, True)
    check("wiring: Windows: in this order, as a capture that is taken again ends a drag", w.index("w64_c1(p_SetCapture, hwnd)") < w.index("win_push_ev(xw, 2, 1, mx, my)"), True)
    check("wiring: Windows: the size that the window really has", re.search(r"fn win_bind_ui\(.*?p_GetClientRect, load64\(g_active_xw\), rc\).*?store64\(ui \+ 0x20, nw\)\s*store64\(ui \+ 0x28, nh\).*?\n\}", w, re.S) is not None, True)
    check("wiring: Windows: the window is put on the screen", [w.count(t) for t in ("w64_c4(p_SystemParametersInfoA, 0x30, 0, wa, 0)", "= at_x ", "= at_y ", "if ww > wa_r - wa_l { ww = wa_r - wa_l }", "if wh > wa_b - wa_t { wh = wa_b - wa_t }", "at_x = win_fit(wa_l + at_x, ww, wa_l, wa_r)", "at_y = win_fit(wa_t + at_y, wh, wa_t, wa_b)")], [1] * 7)
    for n in ("main.kr", "main_win.kr", "main_fat.kr", "main_android_apk.kr"):
        check(f"wiring: {n}: room for a large window", (s[n].count("= rt_mmap(FB_TILE_BYTES)"), s[n].count("u64 fb_bytes = FB_MAX_BYTES")), (1, int("android" not in n)))
    f = dict(re.findall(r"const u64 (FB_\w+)\s*= (\d+)", s["fb_renderer.kr"]))
    check("wiring: every tile has its room", int(f["FB_TILE_BYTES"]), int(f["FB_TILES_W"]) * int(f["FB_TILES_H"]) * 4)
    check("wiring: 4K and more fit into what is allocated", int(f["FB_MAX_BYTES"]) >= 7680 * 2160 * 4, True)
    check("wiring: Windows: and nothing returns before it is stored", re.search(r"\nfn win_bind_ui\(.*?\n\}", w, re.S).group(0).count("return"), 1)
    check("wiring: Android: drawn directly only where it fits", a.count("bstride >= bw && g_pad_top + g_ui_h <= bh {"), 1)
    m = s["android_media_svc.kr"]
    check("wiring: Android: headset buttons before Android 8", re.search(r'"setFlags", "\(I\)V"\)\s*if m_flg != 0 \{\s*store64\(args \+ 0, 3\)\s*call_ptr\(fn_call_voi_a, env, g_ams_session, m_flg, args\)', m) is not None, True)
    check("wiring: Android: the service of this package, whatever its name is", (len(re.findall(r'cn_cls, "<init>", "\(Landroid/content/Context;Ljava/lang/String;\)V"\)\s*u64 s_svc = [^\n]*\n\s*if m_cn != 0 && s_svc != 0 \{\s*store64\(args \+ 0, clazz\)', m)), [n for n in s if "org.heniokhos.spicyrift" in s[n]]), (2, []))
    check("wiring: git ignores the keys", "keys/" in open(os.path.join(ROOT, ".gitignore")).read().split(), True)


# krc for the checks below: writes down how it was called, and "compiles" itself
FAKE = """#!/bin/sh
echo "krc $@" >> "$LOG"
case "$1" in --version) echo "krc $V (KernRift self-hosted compiler)"; exit 0;; --apk-key-info=*) echo "$FP"; exit 0;; esac
out=
for a; do [ "$last" = -o ] && out=$a; last=$a; done
case "$*" in *--emit=apk*) [ -z "$NOAPK" ] || exit 1; echo "an APK" > "$out";; *) cp "$0" "$out";; esac
"""


def tree(top):
    d = os.path.join(top, "tree")
    for n in ("src", "assets", "tools"): shutil.copytree(os.path.join(ROOT, n), os.path.join(d, n))
    for n in ("Makefile", ".gitignore"): shutil.copy(os.path.join(ROOT, n), d)
    fake = os.path.join(top, "krc")
    open(fake, "w").write(FAKE)
    os.chmod(fake, 0o755)
    env = {k: v for k, v in os.environ.items() if k not in ("SPICYRIFT_APK_KEY", "KERNRIFT_DIR", "MAKEFLAGS", "MAKELEVEL", "MFLAGS", "CI")}
    env.update(HOME=top, XDG_CONFIG_HOME=top, LOG=os.path.join(top, "log"), V="2.12.1", FP="", NOAPK="")
    return d, fake, env


def making(tmp):
    """`make apk`: which key signs."""
    top = os.path.join(tmp, "make")
    d, fake, env = tree(top)
    apk, keys, own = os.path.join(d, "SpicyRift.apk"), os.path.join(d, "keys"), os.path.join(top, "own.key")
    open(own, "w").write("a key\n")

    def run(*args, **more):
        if os.path.exists(env["LOG"]): os.remove(env["LOG"])
        open(apk, "w").write("an older one")
        r = subprocess.run(["make", "-s", "apk", "KRC=" + fake, *args], cwd=d, env=dict(env, **more), capture_output=True, text=True)
        log = open(env["LOG"]).read() if os.path.exists(env["LOG"]) else ""
        return (r.returncode, re.findall(r"--apk-key=(\S*)", log) if "--emit=apk" in log else None, os.path.exists(apk) and open(apk).read() == "an APK\n",
                "note: no keys/spicyrift.key: signed with krc's own key" in r.stdout and "note: do not uninstall SpicyRift for it" in r.stdout, "error:" in r.stdout)

    stop, plain = (2, None, False, False, True), (0, [], True, True, False)
    check("make: no key: krc's own, and a note", run(), plain)
    check("make: and no keys folder", os.path.exists(keys), False)
    for v in ("2.12.2", "2.13.0", "3.0", "2.12.10"): check(f"make: krc {v}", run(V=v), plain)
    for v in ("2.11.0", "2.12.0", "2.9.9", "", "dev"): check(f"make: krc {v!r} would sign with a public key", run(V=v), stop)
    check("make: a key that was named and is not there", (run("SPICYRIFT_APK_KEY=/none.key"), run(SPICYRIFT_APK_KEY="/none.key"), run("SPICYRIFT_APK_KEY=keys/spicyrift.key")), (stop,) * 3)
    check("make: an empty name", (run("SPICYRIFT_APK_KEY="), run(SPICYRIFT_APK_KEY="")), (stop, stop))
    check("make: one that is there", run("SPICYRIFT_APK_KEY=" + own, V="2.11.0"), (0, [own], True, False, False))
    odd = os.path.join(top, "it's.key")
    shutil.copy(own, odd)
    check("make: an apostrophe in the key's path", run("SPICYRIFT_APK_KEY=" + odd), (0, [odd], True, False, False))
    check("make: krc fails: no APK is left, nor an older one", (run(NOAPK="1")[:3], os.path.exists(apk)), ((2, [], False), False))
    os.makedirs(keys)
    check("make: an empty keys folder", run(), plain)
    os.symlink("/none.key", keys + "/spicyrift.key")
    check("make: the key is a link to nothing", run(), stop)
    os.remove(keys + "/spicyrift.key")
    os.makedirs(keys + "/spicyrift.key")
    check("make: or a folder", run(), stop)
    os.rmdir(keys + "/spicyrift.key")
    shutil.copy(own, keys + "/spicyrift.key")
    check("make: the key is there", run(), (0, ["keys/spicyrift.key"], True, False, False))
    if os.getuid() != 0:
        os.chmod(keys, 0)
        check("make: the keys folder is closed", run(), stop)
        os.chmod(keys, 0o700)


GH = """#!/bin/sh
echo "gh $@" >> "$LOG"
case "$2" in
view) echo "$DRAFT";;
download) [ -z "$NOSUMS" ] || exit 1; while [ "$1" != --dir ]; do shift; done; printf '%s' "$SUMS" > "$2/SHA256SUMS.txt";;
upload) cat "$5" > "$UP";;
esac
"""


def publishing(tmp):
    """tools/publish_apk.sh, with a krc and a gh that only write down how they are called, and GitHub in a folder."""
    top = os.path.join(tmp, "pub")
    d, fake, env = tree(top)
    script = os.path.join(d, "tools/publish_apk.sh")
    text = open(script).read()
    refs = re.findall(r"^REF=(\S+)", text, re.M)
    pin = open(os.path.join(ROOT, "assets/apk-signing.sha256")).read().strip()
    check("publish: a fixed compiler and a fixed key", (len(refs), [bool(re.fullmatch("[0-9a-f]{40}", r)) for r in refs], bool(re.fullmatch("[0-9a-f]{64}", pin))), (1, [True], True))
    os.makedirs(top + "/bin")
    open(top + "/bin/gh", "w").write(GH)
    os.chmod(top + "/bin/gh", 0o755)
    env.update(PATH=top + "/bin:" + env["PATH"], GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", UP=top + "/up", NOSUMS="", DRAFT="true", FP=pin,
               SUMS="aaa  spicy_player\nbbb  SpicyRift.apk\nccc *SpicyRift.apk\n", KRC=fake, KERNRIFT_DIR=top + "/kr", SPICYRIFT_APK_KEY=top + "/own.key", TMPDIR=top)
    git = lambda at, *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=at, env=env, capture_output=True, text=True, check=True).stdout.strip()
    open(top + "/own.key", "w").write("a key\n")
    os.makedirs(top + "/kr/src")
    open(top + "/kr/src/main.kr", "w").close()
    for at in (top + "/kr",): git(at, "init", "-q"); git(at, "add", "."); git(at, "commit", "-qm", "x")
    open(script, "w").write(text.replace(refs[0], git(top + "/kr", "rev-parse", "HEAD")))
    git(top, "init", "-q", "--bare", "hub")
    git(d, "init", "-q"); git(d, "add", "."); git(d, "commit", "-qm", "x"); git(d, "remote", "add", "origin", top + "/hub")
    git(d, "tag", "v1"); git(d, "tag", "-a", "v2", "-m", "x"); git(d, "tag", "v3"); git(d, "push", "-q", "origin", "v1", "v2")

    def run(tag="v1", **more):
        for p in (env["LOG"], env["UP"]):
            if os.path.exists(p): os.remove(p)
        r = subprocess.run([script, tag], cwd=d, env=dict(env, **more), capture_output=True, text=True)
        log = open(env["LOG"]).read() if os.path.exists(env["LOG"]) else ""
        return r.returncode, "gh release upload" in log, "--draft=false" in log, r.stderr

    for tag in ("v1", "v2"):
        rc, up, out, err = run(tag)
        check(f"publish: {tag}", (rc, up, out), (0, True, True))
        if rc == 0: check(f"publish: {tag}: the sums", re.sub("[0-9a-f]{64}", "<sha>", open(env["UP"]).read()), "aaa  spicy_player\n<sha>  SpicyRift.apk\n")
    sha = subprocess.run(["sha256sum", "SpicyRift.apk"], cwd=d, capture_output=True, text=True).stdout
    check("publish: the sum is the APK's", open(env["UP"]).read().splitlines()[-1:], [sha.strip()])

    def stops(what, word, tag="v1", **more):
        rc, up, out, err = run(tag, **more)
        check(f"publish: stops: {what}", (rc != 0, up, out, word in err), (True, False, False, True))

    stops("no key", "no signing key", SPICYRIFT_APK_KEY="/none")
    stops("another key", "is not the key of", FP="0" * 64)
    stops("the tag is not on GitHub", "it is not there", tag="v3")
    stops("no draft", "no draft release", DRAFT="false")
    stops("the draft has no sums", "no SHA256SUMS.txt", NOSUMS="1")
    stops("empty sums", "no SHA256SUMS.txt", SUMS="")
    stops("sums of the APK only", "names no other file", SUMS="bbb  SpicyRift.apk\nccc *SpicyRift.apk\n")
    stops("the APK is not built", "", NOAPK="1")
    open(d + "/new", "w").close()
    stops("a file that is not committed", "not committed")
    os.remove(d + "/new")
    open(top + "/kr/src/main.kr", "w").write("//")
    stops("KernRift was changed", "has changes")
    git(top + "/kr", "commit", "-qam", "y")
    stops("KernRift is at another commit", "is not at")
    git(top + "/kr", "reset", "-q", "--hard", "HEAD~1")
    git(d, "commit", "-q", "--allow-empty", "-m", "y")
    stops("not the commit of the tag", "not the commit of")
    git(d, "tag", "-f", "v1")
    stops("the tag is another commit on GitHub", "another commit on GitHub")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=os.environ.get("CHECK_TMP")) as tmp:
        for main in ("main.kr", "main_fat.kr"):
            which = main + ": "
            p = Player(tmp, main)
            for part in (queue, lyrics, sync_mode, saving, the_end, sound, auto_sync): part(p)
        wine = os.environ.get("WINE")
        if not wine: print("not checked: the Windows code (WINE=wine runs it)")
        for main in ("main_win.kr", "main_fat.kr") if wine else ():
            which = main + " on Windows: "
            windows(Player(tmp, main, "win_host.kr", "windows", (wine,)))
        which = ""
    wiring()
    with tempfile.TemporaryDirectory(dir=os.environ.get("CHECK_TMP")) as tmp: making(tmp); publishing(tmp)
    print(f"{passed}/{passed + failed} checks passed")
    sys.exit(failed != 0)
