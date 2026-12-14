#!/usr/bin/env python3
"""Checks SpicyRift's queue, lyrics and files with the real functions, without a window or sound.

    make check                       needs krc, and runs on Linux x86_64
"""
import os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
KRC = os.environ.get("KRC", "krc")
passed = failed = 0


def check(name, got, want):
    global passed, failed
    if got == want: passed += 1
    else:
        failed += 1
        print(f"FAIL {name}\n  want {want!r}\n  got  {got!r}")


def build(tmp):
    """src/main.kr with its main() and its window events taken away, and player_host.kr behind it."""
    src = os.path.join(tmp, "src")
    shutil.copytree(os.path.join(ROOT, "src"), src)

    def sub(name, old, new):
        p = os.path.join(src, name)
        text = open(p).read()
        assert text.count(old) == 1, (name, old)
        open(p, "w").write(text.replace(old, new))
    sub("main.kr", "\nfn main() {", "\nfn player_main() {")
    sub("app_ui.kr", "u64 et = kr_x11_poll_event(xw, ev)", "u64 et = h_poll(xw, ev)")
    with open(os.path.join(src, "main.kr"), "a") as f: f.write("\n" + open(os.path.join(HERE, "player_host.kr")).read())
    exe = os.path.join(tmp, "host")
    r = subprocess.run([KRC, "--arch=x86_64", "--target=linux", "--emit=elfexe", os.path.join(src, "main.kr"), "-o", exe], capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(exe): sys.exit("the test program cannot be built:\n" + r.stdout[-3000:] + r.stderr[-3000:])
    return exe


class Player:
    def __init__(self, tmp):
        self.exe, self.dir = build(tmp), os.path.join(tmp, "music")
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
        r = subprocess.run(["timeout", "60", self.exe, *steps], capture_output=True, cwd=cwd or self.dir, umask=umask)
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
    check("lyrics: and the .lrc is the track's from now on", r[2], ">0 s.mp3 s.lrc")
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
    r = p.go(*load, L, "step", "pos=1000", ENTER, "step", N, "step", "load", "save")
    check("sync: another track", (r[3:], p.get("s.lrc"), p.get("t.lrc")), (["flags 16 sync 0 line 1 slot 1", "playing 1 frames 1", "save 1"], "[00:01.00]a\n[00:01.90]b\n", "[00:01.00]t\n"))
    p.reset()


def saving(p):
    """rt_write_whole_file."""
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
    node = fresh()
    p.put("f.spicyrift-tmp", "half")
    check("saving: what an ended player left is cleared away", (p.go(f"fill={f}=5"), p.get("f"), left(), os.stat(f).st_ino != node), (["write 1"], "xxxxx", [], True))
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
    for what, deny in (("fsync", fsync), ("ftruncate", ftruncate), ("close", close)):
        check(f"saving: {what} fails twice, inside", p.go(deny, f"fill={f}=5"), ["write damaged"])
    p.reset()


def auto_sync(p):
    m = p.put("a.mp3", mp3()); p.put("b.mp3", mp3()); p.put("b.lrc", "[00:01.00]b\n"); p.put("b.txt", "b\n")
    check("auto: nothing to do", p.go(f"scan={p.dir}", "due", "due"), ["due 0", "due 0"])
    p.put("a.txt", "a\n")
    check("auto: once for every change", p.go(f"scan={p.dir}", "due"), ["due 1"])
    check("auto: without a model it ends, and no .lrc is left", (p.go(f"scan={p.dir}", "due", "thread", "wait", "due", "due"), p.get("a.lrc")), (["due 1", "done 0", "due 0", "due 0"], None))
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
    check("auto: the .lrc cannot be written", (p.go("full", "deny=82", "whisper=" + p.path("a")), p.get("a.lrc")), (["whisper 0"], None))
    check("auto: and when it can", p.go("whisper=" + p.path("a")), ["whisper 1"])
    p.reset()


def wiring():
    """What cannot be run here: every player uses the shared functions, and the Android one touches its window under the lock."""
    s = {n: re.sub(r"//[^\n]*", "", open(os.path.join(ROOT, "src", n)).read()) for n in os.listdir(os.path.join(ROOT, "src")) if n.endswith(".kr")}
    for n in ("main.kr", "main_win.kr", "main_fat.kr"):
        for t in ("if rt_save_current_lrc(rt) == 0 { store64(ui + 0x9A8", "if sync_take(rt + 0x1000) != 0", "if sync_due(rt + 0x1000) != 0", "{ rt_unload_track(rt) }", "store64(rt + 0x1000, st)"):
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
    mk = open(os.path.join(ROOT, "Makefile")).read()
    check("wiring: the APK is signed with the project's key", ('--apk-key="$(SPICYRIFT_APK_KEY)"' in mk, "keys/" in open(os.path.join(ROOT, ".gitignore")).read().split()), (True, True))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=os.environ.get("CHECK_TMP")) as tmp:
        p = Player(tmp)
        for part in (queue, lyrics, sync_mode, saving, auto_sync): part(p)
    wiring()
    print(f"{passed}/{passed + failed} checks passed")
    sys.exit(failed != 0)
