#!/usr/bin/env python3
"""Puts a flight into DaVinci Resolve, shows real frames of it and renders it.

    python in_resolve.py make   <song.json> <song.setting> <the song> [--project NAME] [--name TIMELINE]
    python in_resolve.py look   <song.json> <sheet.png> [frame frame ...]     frames of the song; none: the important ones
    python in_resolve.py render <folder> <name>                               the film goes there; comes back at once
    python in_resolve.py render <folder> <name> <song.json> <first> <last>    only these frames of the song, to show a change
    python in_resolve.py wait   [seconds]                                     how far is it? waits up to 500 seconds
    python in_resolve.py copy   <song.setting>                                on the clipboard, for the free Resolve

All but `copy` need DaVinci Resolve Studio, running, with Preferences > System > General > "External scripting using" on
Local. Or run this file inside Resolve's own MCP server with its tool run_script_unsafe (timeout 300):

    import runpy, sys
    sys.argv = ["in_resolve.py", "make", r"C:/full/path/song.json", r"C:/full/path/song.setting", r"C:/full/path/Song.wav"]
    runpy.run_path(r"C:/full/path/scripts/in_resolve.py", run_name="__main__")

Use full paths there. Resolve doesn't answer while a flight is pasted (10 to 60 seconds, in 4K up to two minutes). That is normal.

Made and tested with Resolve 21.2. Where an older version can't do a step this way, the script takes another one by itself."""

import builtins, json, os, shutil, string, subprocess, sys, time
from collections import OrderedDict

P3, P2 = "ofx.com.clipizo.textizo3dfx", "ofx.com.clipizo.textizofx"
HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or sys.argv[0]))


def bridge():
    try:
        import DaVinciResolveScript as bmd

        return bmd
    except ImportError:
        pass
    if sys.platform == "win32":
        api = os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), r"Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting")
        lib = r"C:\Program Files\Blackmagic Design\DaVinci Resolve\fusionscript.dll"
    elif sys.platform == "darwin":
        api = "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"
        lib = "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so"
    else:
        api, lib = "/opt/resolve/Developer/Scripting", "/opt/resolve/libs/Fusion/fusionscript.so"
    os.environ.setdefault("RESOLVE_SCRIPT_API", api)
    os.environ.setdefault("RESOLVE_SCRIPT_LIB", lib)
    sys.path.append(os.path.join(os.environ["RESOLVE_SCRIPT_API"], "Modules"))
    try:
        import DaVinciResolveScript as bmd

        return bmd
    except ImportError as e:
        raise SystemExit("can't find Resolve's scripting files (%s). Is DaVinci Resolve installed?" % e)


def connect(bmd):
    for tries in range(20):
        r = bmd.scriptapp("Resolve")
        if r and r.GetProjectManager() and r.GetProjectManager().GetCurrentProject():
            if tries:  # it has only just started, and it crashes when a script changes the project before it is ready
                time.sleep(15)
            return r
        time.sleep(1)
    raise SystemExit(
        "Resolve doesn't answer. It must be DaVinci Resolve Studio, running, with Preferences > System > General > "
        "\"External scripting using\" on Local (then restart Resolve). In the free Resolve paste by hand: "
        "python in_resolve.py copy <song.setting>"
    )


def read(path):
    with open(path, encoding="utf-8-sig") as f:
        return f.read()


def ffmpeg():
    tool = shutil.which("ffmpeg")
    if not tool:
        try:
            import imageio_ffmpeg

            tool = imageio_ffmpeg.get_ffmpeg_exe()
        except ImportError:
            pass
    return tool


def as_wav(song, folder):
    """MP3 and M4A begin with a little silence that every program cuts differently, so Resolve gets a WAV"""
    if song.lower().endswith((".wav", ".aif", ".aiff")):
        return song
    tool = ffmpeg()
    if not tool:
        print("LOOK: no ffmpeg found, so Resolve gets the song as it is. If the words are off by the same amount everywhere, give it a WAV.")
        return song
    wav = os.path.join(folder, os.path.splitext(os.path.basename(song))[0] + ".wav")
    if not os.path.exists(wav) or os.path.getmtime(wav) < os.path.getmtime(song):
        subprocess.run([tool, "-nostdin", "-v", "error", "-y", "-i", song, "-map", "0:a:0", "-c:a", "pcm_s16le", wav], check=True)
    return wav


def idle(project):
    """while Resolve renders, it can't switch to another project, make a timeline or start a second film"""
    export = getattr(project, "GetRenderWithQuickExportStatus", None)  # (a Quick Export doesn't count as rendering in progress)
    status = export() if export else None
    if project.IsRenderingInProgress() or (isinstance(status, dict) and status.get("JobStatus") == "Rendering"):
        raise SystemExit("Resolve is still rendering a film. Run \"in_resolve.py wait 90\" until it says that it is complete, then run this again.")


def timelines(project):
    return [project.GetTimelineByIndex(i) for i in range(1, project.GetTimelineCount() + 1)]


def imported(pool, path):
    item = (pool.ImportMedia([path]) or [None])[0]  # None: it is in the media pool already
    return item or next((c for c in pool.GetRootFolder().GetClipList() if c.GetClipProperty("File Path") == path), None)


def mark(timeline, *span):
    """sets the in and out marks, or clears them"""
    if getattr(timeline, "SetMarkInOut", None):
        timeline.SetMarkInOut(*span) if span else timeline.ClearMarkInOut()


def fusion_clip(timeline, frames):
    """an empty Fusion clip as long as the film. None if this version gives it another length"""
    mark(timeline, 0, frames - 1)
    clip = timeline.InsertFusionCompositionIntoTimeline()
    mark(timeline)
    if clip and clip.GetDuration() != frames:
        timeline.DeleteClips([clip])
        clip = None
    return clip


def black_clip(pool, timeline, folder, frames, fps, W, H):
    """in that case a black film of the right length carries the composition"""
    tool = ffmpeg()
    if not tool:
        raise SystemExit("this version of Resolve can't make a Fusion clip of %d frames by script. With ffmpeg installed there is another way: install it and run this again." % frames)
    path = os.path.join(folder, "black %dx%d, %g fps, %d frames.mp4" % (W, H, fps, frames))
    if not os.path.exists(path):
        rate = {23.976: "24000/1001", 29.97: "30000/1001", 59.94: "60000/1001"}.get(round(float(fps), 3), "%g" % fps)
        subprocess.run([tool, "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:s=%dx%d:r=%s" % (W, H, rate), "-frames:v", str(frames), "-c:v", "libx264", "-pix_fmt", "yuv420p", path], check=True)
    pool.AppendToTimeline([{"mediaPoolItem": imported(pool, path), "mediaType": 1}])
    return (timeline.GetItemListInTrack("video", 1) or [None])[0]


def last_node(text):
    """the node that goes into MediaOut1"""
    import re

    m = re.search(r'ActiveTool = "([^"]+)"', text)
    if m:
        return m.group(1)
    return "Grain" if "\t\tGrain = " in text else "Title"


def make(spec_path, setting, song, project_name=None, name=None):
    bmd = bridge()
    spec, text = json.loads(read(spec_path)), read(setting)
    song = os.path.abspath(song)
    if not os.path.exists(song):
        raise SystemExit("no such song: " + song)
    folder = os.path.dirname(os.path.abspath(spec_path))
    song = as_wav(song, folder)
    start, end, fps = int(spec["start"]), int(spec["end"]), spec["fps"]
    frames = end - start
    W, H = spec.get("size") or [1920, 1080]
    title = string.capwords(spec["title"]) if isinstance(spec.get("title"), str) else None
    name = name or title or os.path.splitext(os.path.basename(spec_path))[0]
    shape = {(1920, 1080): "", (1080, 1920): ", vertical", (3840, 2160): ", 4K"}.get((W, H), ", %dx%d" % (W, H))
    project_name = project_name or "3D lyric video - " + (title or name) + shape  # every song and every size has its own project
    resolve = connect(bmd)
    pm = resolve.GetProjectManager()
    project = pm.GetCurrentProject()
    idle(project)
    if project.GetName() != project_name:
        if project.GetTimelineCount() and project.GetName() != "Untitled Project":
            pm.SaveProject()
            print("the project that was open, \"%s\", is saved" % project.GetName())
        elif project.GetTimelineCount():
            raise SystemExit("the open project is an unsaved \"Untitled Project\" with timelines in it. Save it in Resolve first, then run this again.")
        if not (pm.LoadProject(project_name) or pm.CreateProject(project_name)):
            raise SystemExit("can't open or create the project " + project_name)
        project = pm.GetCurrentProject()
    rate = "%g" % fps
    if project.GetTimelineCount() == 0:
        for k, v in (("timelineFrameRate", rate), ("timelinePlaybackFrameRate", rate), ("timelineResolutionWidth", str(W)), ("timelineResolutionHeight", str(H))):
            project.SetSetting(k, v)
    have = [str(project.GetSetting(k)) for k in ("timelineFrameRate", "timelineResolutionWidth", "timelineResolutionHeight")]
    if abs(float(have[0]) - float(fps)) > 0.01 or have[1:] != [str(W), str(H)]:
        # a timeline can have a size of its own, but Resolve draws a Fusion clip in the project's size
        raise SystemExit("the project \"%s\" is %sx%s with %s frames a second, the film %dx%d with %s: choose another --project name" % (project_name, have[1], have[2], have[0], W, H, rate))
    names = [t.GetName() for t in timelines(project)]
    base, n = name, 1
    while name in names:
        n += 1
        name = "%s %d" % (base, n)
    pool = project.GetMediaPool()
    resolve.OpenPage("edit")
    timeline = pool.CreateEmptyTimeline(name)
    project.SetCurrentTimeline(timeline)
    # the Fusion clip first, as long as the film: put in later, it would push the song away
    clip = fusion_clip(timeline, frames) or black_clip(pool, timeline, folder, frames, fps, W, H)
    if not clip or clip.GetDuration() != frames:
        raise SystemExit("the Fusion clip has %s frames instead of %d" % (clip and clip.GetDuration(), frames))
    item = imported(pool, song)
    if not item:
        raise SystemExit("Resolve can't import " + song)
    pool.AppendToTimeline([{"mediaPoolItem": item, "mediaType": 2, "trackIndex": 1, "startFrame": start, "endFrame": end, "recordFrame": clip.GetStart()}])
    sound = (timeline.GetItemListInTrack("audio", 1) or [None])[0]
    if not sound or sound.GetStart() != clip.GetStart() or abs(sound.GetDuration() - frames) > 1:
        print("LOOK: the song lies from %s for %s frames, the film from %s for %d" % (sound and sound.GetStart(), sound and sound.GetDuration(), clip.GetStart(), frames))
    soft = {"FadeIn": round(0.5 * float(fps)) if start else 0, "FadeOut": round(0.5 * float(fps))}  # a part of a song mustn't start or stop hard
    try:
        soft = soft if sound.SetFades(soft) else None
    except Exception:  # before Resolve 21
        soft = None
    timeline.SetCurrentTimecode(timeline.GetStartTimecode())
    resolve.OpenPage("fusion")
    comp = None
    for _ in range(20):
        comp = resolve.Fusion().GetCurrentComp()
        if comp and comp.FindTool("MediaOut1") and comp.CurrentFrame:
            break
        time.sleep(0.5)
    if not comp or not comp.FindTool("MediaOut1"):
        raise SystemExit("the new Fusion clip didn't open on the Fusion page")
    builtins.OrderedDict = OrderedDict  # readstring looks for this name in the main program
    table = bmd.readstring(text)
    if not table or not table.get("Tools"):
        raise SystemExit("Resolve can't read " + setting)
    comp.CurrentFrame.FlowView.Select()  # nothing selected, or the first node would hang on the selected one
    before, t = len(comp.GetToolList()), time.time()
    comp.Paste(table)
    want, got, curves = len(table["Tools"]), len(comp.GetToolList()) - before, text.count("= BezierSpline {")
    out = comp.FindTool(last_node(text))
    ids = {q.GetAttrs()["TOOLS_RegID"] for q in comp.GetToolList().values()}
    if P3 not in ids:
        raise SystemExit("Textizo3D is not in this Resolve: the words are missing. Install it (free, clipizo.com/textizo3d), restart Resolve and run this again.")
    if not out:
        raise SystemExit("the node for MediaOut1 is missing after the paste")
    comp.FindTool("MediaOut1").ConnectInput("Input", out)
    resolve.OpenPage("edit")
    pm.SaveProject()
    print("made: project \"%s\", timeline \"%s\", %d frames, %d nodes with %d animation curves pasted in %.0f s, %s goes into MediaOut1" % (project_name, name, frames, want - curves, curves, time.time() - t, out.Name))
    if got not in (want, want - curves):  # some versions list the curves with the nodes, some don't
        print("LOOK: only %d of %d nodes and curves have arrived" % (got, want))
    print("the song lies under it from song frame %d, %s.%s" % (start, "with a fade of half a second at the end" + (" and at the start" if start else "") if soft else "without fades: this Resolve can't set them by script", " The title is made with %s." % ("TextizoFX" if P2 in ids else "Textizo3D") if spec.get("title") else ""))


def important(spec_path, most=30):
    """song frames worth looking at: the title, every big word shortly after its light, the small words, some flights"""
    sys.path.insert(0, HERE)
    sys.dont_write_bytecode = True
    import textizo3d_flight as T

    spec = json.loads(read(spec_path))
    F, start = T.Flight(spec), int(spec["start"])
    out = [max(0, min(w.at for w in F.words) // 2)] if spec.get("title") else []
    for st, nxt in zip(F.stops, F.stops[1:] + [None]):
        ws = [int(w[1]) for w in st["words"]]
        gap = int(nxt["words"][0][1]) - ws[-1] if nxt else 99
        out += [ws[-1] + min(3, max(0, gap // 2 - 1))] + ([ws[len(ws) // 2] + 1] if len(ws) > 3 else [])
    flights = [int(st["words"][0][1]) - 5 for st in F.stops[1:]]
    room = max(0, min(len(flights), most - len(out)))
    out += [flights[round((i + 0.5) * len(flights) / room - 0.5)] for i in range(room)]
    return sorted({min(max(0, f), int(spec["end"]) - start - 1) + start for f in out})


def thumbnails(timeline, frames, start, png):
    """all frames in one picture, made by Resolve (21.2 and later)"""
    if not getattr(timeline, "ExportThumbnails", None):
        return False
    before = os.path.getmtime(png) if os.path.exists(png) else 0
    r = timeline.ExportThumbnails([{"frameOffset": f - start, "label": str(f)} for f in frames], {"outputType": "file", "filePath": png, "maxDimension": 1920})
    if os.path.exists(png) and os.path.getmtime(png) != before:  # not the picture of an earlier look
        return True
    why = r.get("error") if isinstance(r, dict) else None
    print("Resolve can't make the picture itself (%s), so every frame is exported on its own" % (why or "it doesn't say why"))
    return False


def stills(project, timeline, frames, start, fps, png):
    """for older versions and for frames that take too long for that: one still a frame, put together here"""
    stem, first, fps, paths, last = os.path.splitext(png)[0], timeline.GetStartFrame(), int(round(float(fps))), [], None

    def still(path):
        open(path, "wb").close()  # never the picture of an earlier look
        project.ExportCurrentFrameAsStill(path)
        with open(path, "rb") as f:
            return f.read()

    for f in frames:
        n = first + f - start
        code = "%02d:%02d:%02d:%02d" % (n // (3600 * fps), n // (60 * fps) % 60, n // fps % 60, n % fps)
        paths.append("%s-%05d.png" % (stem, f))
        if last is None and timeline.GetCurrentTimecode() != code:
            last = still(paths[-1])
        timeline.SetCurrentTimecode(code)
        t, now = time.time(), still(paths[-1])
        while (not now or now == last) and time.time() - t < 60:  # Resolve still shows the frame before: this one takes longer
            time.sleep(1)
            now = still(paths[-1])
        if not now:
            raise SystemExit("Resolve can't export frame %d" % f)
        last = now
    try:
        sys.path.insert(0, HERE)
        sys.dont_write_bytecode = True
        import numpy as np
        from PIL import Image
        from check import sheet

        sheet([(np.asarray(Image.open(p).convert("RGB")), str(f)) for p, f in zip(paths, frames)], 4, png)
        return png
    except ImportError:
        return stem + "-*.png"


def look(spec_path, png, frames):
    bmd = bridge()
    spec = json.loads(read(spec_path))
    frames = [int(f) for f in frames] or important(spec_path)
    if len(frames) > 36:
        frames = [frames[round(i * (len(frames) - 1) / 35)] for i in range(36)]
    start = int(spec["start"])
    resolve = connect(bmd)
    project = resolve.GetProjectManager().GetCurrentProject()
    idle(project)
    timeline = project.GetCurrentTimeline()
    png = os.path.abspath(png)
    os.makedirs(os.path.dirname(png), exist_ok=True)
    t = time.time()
    if not thumbnails(timeline, frames, start, png):
        png = stills(project, timeline, frames, start, spec["fps"], png)
    print("%d frames of \"%s\" in %.0f s: %s\nsong frames: %s" % (len(frames), timeline.GetName(), time.time() - t, png, " ".join(map(str, frames))))


def old(resolve):
    """before Resolve 21.1.1 a Quick Export keeps the script waiting until the film is done, the render queue doesn't"""
    return [int(n) for n in resolve.GetVersion()[:3]] < [21, 1, 1]


def render(folder, name, spec_path=None, first=None, last=None):
    bmd = bridge()
    resolve = connect(bmd)
    project = resolve.GetProjectManager().GetCurrentProject()
    idle(project)
    folder = os.path.abspath(folder)
    os.makedirs(folder, exist_ok=True)
    resolve.OpenPage("edit")  # on the Fusion page it refuses
    timeline = project.GetCurrentTimeline()
    mark(timeline)
    what, span = "the whole film", None
    if spec_path:
        spec = json.loads(read(spec_path))
        start, end = int(spec["start"]), int(spec["end"])
        first, last = max(int(first), start), min(int(last), end - 1)
        if first >= last:
            raise SystemExit("the film goes from song frame %d to %d" % (start, end - 1))
        what, span = "song frames %d to %d" % (first, last), (first - start, last - start)
    if old(resolve):
        resolve.OpenPage("deliver")
        zero = timeline.GetStartFrame()
        part = {"SelectAllFrames": False, "MarkIn": zero + span[0], "MarkOut": zero + span[1]} if span else {"SelectAllFrames": True}
        project.SetCurrentRenderMode(1)
        project.SetCurrentRenderFormatAndCodec("mov", "H264")
        project.SetRenderSettings(dict(part, TargetDir=folder, CustomName=name, ExportVideo=True, ExportAudio=True))
        job = project.AddRenderJob()
        ok = bool(job) and project.StartRendering([job], False)
    else:
        if span:
            mark(timeline, *span)
        ok = project.RenderWithQuickExport("H.264 Master", {"TargetDir": folder, "CustomName": name})
    print("started: %s, \"%s\", %s. It takes about a second a frame. Ask with: in_resolve.py wait" % (ok, timeline.GetName(), what))


def wait(seconds=0):
    resolve = connect(bridge())
    project = resolve.GetProjectManager().GetCurrentProject()
    t = time.time()
    while True:
        if old(resolve):
            jobs = project.GetRenderJobList() or []
            s = project.GetRenderJobStatus(jobs[-1]["JobId"]) if jobs else {}
        else:
            s = project.GetRenderWithQuickExportStatus() or {}
        if s.get("JobStatus") in ("Render Complete", "Complete", "Failed", "Cancelled") or time.time() - t > min(float(seconds), 500):
            print(json.dumps(s, default=str))
            return
        time.sleep(5)


def copy(setting):
    path = os.path.abspath(setting)
    if sys.platform == "win32":
        subprocess.run(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value ([IO.File]::ReadAllText($env:FLIGHT))"], env=dict(os.environ, FLIGHT=path), check=True)
    else:
        tool = ["pbcopy"] if sys.platform == "darwin" else ["xclip", "-selection", "clipboard"]
        subprocess.run(tool, input=read(path).encode("utf-8"), env=dict(os.environ, LANG="en_US.UTF-8"), check=True)  # (every alphabet)
    print("on the clipboard. In Resolve, on the Fusion page, click an empty place among the nodes, paste, and connect %s to MediaOut1." % last_node(read(path)))


def main(a):
    if len(a) < 2 or a[1] not in ("make", "look", "render", "wait", "copy"):
        raise SystemExit(__doc__)
    rest, named = [], {}
    q = iter(a[2:])
    for x in q:
        if x in ("--project", "--name"):
            named["project_name" if x == "--project" else "name"] = next(q)
        else:
            rest.append(x)
    need = {"make": 3, "look": 2, "render": 2, "wait": 0, "copy": 1}[a[1]]
    if len(rest) < need or (a[1] == "render" and len(rest) not in (2, 5)):
        raise SystemExit(__doc__)
    if a[1] == "make":
        make(*rest[:3], **named)
    elif a[1] == "look":
        look(rest[0], rest[1], rest[2:])
    elif a[1] == "render":
        render(*rest)
    elif a[1] == "wait":
        wait(*rest[:1])
    else:
        copy(rest[0])


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    main(sys.argv)
