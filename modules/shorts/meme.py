"""Meme layers for Shorts (generic: any style's builder can call resolve() / compose() / frame_at()).

Config block "memes" (modules/shorts/config.py MEME_LAYER) - a list of layers, each referencing a clip in the meme library:
    mode overlay     -> a box on top of the board between start and start+duration (optional green-screen key)
    mode cut_before  -> full-screen clip BEFORE the board (blurred copy fills the 9:16 canvas; with chroma key: the keyed clip
                        sits on the background colour)
    mode cut_after   -> same, after the board
Cuts add their length to the video; cfg["duration"] stays the board part. Music runs under the whole video; while a layer's
own audio plays the music is ducked to layer["duck"].

compose() builds ONE ffmpeg filter graph (video concat + overlays + audio mix). frame_at() renders the same layout for one
time with PIL, for the studio's live preview.
"""

import io
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageFilter

from modules.memes import library as L
from modules.shorts.common import run

W, H, FPS = 1080, 1920, 30


@dataclass
class Layer:
    id: str
    name: str
    mode: str
    path: Path
    clip_start: float
    dur: float                 # seconds shown
    start: float               # overlay: seconds into the board; cuts: 0
    loop: bool
    audio: bool                # effective: wanted AND the clip has sound
    volume: float
    duck: float
    x: float
    y: float
    w: float
    chroma: dict               # {"on": bool, "color": "#rrggbb", "similarity": f, "blend": f}
    clip_len: float
    t0: float = 0.0            # absolute start on the final timeline (set by resolve)
    source_url: str = ""


@dataclass
class Plan:
    pre: list = field(default_factory=list)
    overlays: list = field(default_factory=list)
    post: list = field(default_factory=list)
    board_dur: float = 15.0
    pre_dur: float = 0.0
    total: float = 15.0

    @property
    def layers(self):
        return self.pre + self.overlays + self.post

    @property
    def has_meme_audio(self) -> bool:
        return any(l.audio for l in self.layers)


def resolve(cfg: dict) -> Plan | None:
    """Turn cfg["memes"] into a timeline. None when there is no visible layer. Raises ValueError for a missing clip."""
    rows = [m for m in cfg.get("memes", []) if m.get("show", True) and m.get("meme")]
    if not rows:
        return None
    plan = Plan(board_dur=float(cfg["duration"]))
    for m in rows:
        try:
            meta = L.get(m["meme"])
        except FileNotFoundError as e:
            raise ValueError(str(e))
        if not L.clip_path(m["meme"]).exists():
            raise ValueError(f"meme '{m['meme']}' has no clip file")
        ch = m.get("chroma") or {}
        chroma = {"on": meta["chroma"]["on"] if ch.get("on") is None else ch["on"],
                  "color": ch.get("color") or meta["chroma"]["color"], "similarity": ch.get("similarity", 0.3), "blend": ch.get("blend", 0.1)}
        avail = max(0.2, meta["duration"] - float(m["clip_start"]))
        dur = float(m["duration"]) if m.get("duration") else avail
        if not m.get("loop"):
            dur = min(dur, avail)
        start = float(m["start"]) if m["mode"] == "overlay" else 0.0
        if m["mode"] == "overlay":
            start = min(start, max(0.0, plan.board_dur - 0.2))
            dur = min(dur, plan.board_dur - start)
        lay = Layer(m["meme"], meta["name"], m["mode"], L.clip_path(m["meme"]), float(m["clip_start"]), round(dur, 3), start,
                    bool(m.get("loop")), bool(m.get("audio", True)) and meta["has_audio"], float(m["volume"]), float(m["duck"]),
                    float(m["x"]), float(m["y"]), float(m["w"]), chroma, meta["duration"], source_url=meta.get("source_url", ""))
        {"overlay": plan.overlays, "cut_before": plan.pre, "cut_after": plan.post}[m["mode"]].append(lay)
    t = 0.0
    for l in plan.pre:
        l.t0, t = t, t + l.dur
    plan.pre_dur = t
    for l in plan.overlays:
        l.t0 = plan.pre_dur + l.start
    t = plan.pre_dur + plan.board_dur
    for l in plan.post:
        l.t0, t = t, t + l.dur
    plan.total = round(t, 3)
    return plan


def credits(plan: Plan | None) -> list[dict]:
    return [{"id": l.id, "name": l.name, "mode": l.mode, "source_url": l.source_url} for l in plan.layers] if plan else []


# ---- ffmpeg composite ---------------------------------------------------------------------------------------

def _key(ch: dict) -> str:
    return f"format=yuva420p,chromakey=color=0x{ch['color'].lstrip('#')}:similarity={ch['similarity']:.3f}:blend={ch['blend']:.3f}"


def build_command(plan: Plan, still: Path, music: Path | None, out: Path, bg_hex: str) -> list[str]:
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loop", "1", "-framerate", str(FPS), "-t", f"{plan.board_dur:.3f}", "-i", str(still)]
    idx = {}
    for n, l in enumerate(plan.pre + plan.overlays + plan.post, start=1):
        if l.loop:
            cmd += ["-stream_loop", "-1"]
        cmd += ["-ss", f"{l.clip_start:.3f}", "-t", f"{l.dur:.3f}", "-i", str(l.path)]
        idx[id(l)] = n
    mus = None
    if music:
        mus = len(idx) + 1
        cmd += ["-i", str(music)]
    f = [f"[0:v]format=yuv420p,setsar=1,fps={FPS}[b0]"]
    cur = "b0"
    for k, l in enumerate(plan.overlays, start=1):
        i, pw = idx[id(l)], max(2, round(l.w * W / 2) * 2)
        key = _key(l.chroma) + "," if l.chroma["on"] else ""
        f.append(f"[{i}:v]fps={FPS},setpts=PTS-STARTPTS,{key}scale={pw}:-2,setsar=1,setpts=PTS+{l.start:.3f}/TB[o{k}]")
        f.append(f"[{cur}][o{k}]overlay=x='W*{l.x:.4f}-w/2':y='H*{l.y:.4f}-h/2':enable='between(t,{l.start:.3f},{l.start + l.dur:.3f})'"
                 f":eof_action=pass:format=auto[b{k}]")
        cur = f"b{k}"
    segs = []
    for j, l in enumerate(plan.pre + plan.post):
        i = idx[id(l)]
        if l.chroma["on"]:
            f.append(f"[{i}:v]fps={FPS},setpts=PTS-STARTPTS,{_key(l.chroma)},scale={W}:{H}:force_original_aspect_ratio=decrease[cf{j}]")
            f.append(f"color=c=0x{bg_hex.lstrip('#')}:s={W}x{H}:r={FPS}[cg{j}]")
            f.append(f"[cg{j}][cf{j}]overlay=(W-w)/2:(H-h)/2:shortest=1:format=auto,setsar=1,format=yuv420p[s{j}]")
        else:
            f.append(f"[{i}:v]fps={FPS},setpts=PTS-STARTPTS,split[ca{j}][cb{j}]")
            f.append(f"[ca{j}]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:3,eq=brightness=-0.15[cg{j}]")
            f.append(f"[cb{j}]scale={W}:{H}:force_original_aspect_ratio=decrease[cf{j}]")
            f.append(f"[cg{j}][cf{j}]overlay=(W-w)/2:(H-h)/2:format=auto,setsar=1,format=yuv420p[s{j}]")
        segs.append(f"[s{j}]")
    pre_n = len(plan.pre)
    if segs:
        order = segs[:pre_n] + [f"[{cur}]"] + segs[pre_n:]
        f.append("".join(order) + f"concat=n={len(order)}:v=1:a=0[v]")
    else:
        f.append(f"[{cur}]null[v]")
    # audio
    ins = []
    aud = [l for l in plan.layers if l.audio]
    wins = [(l.t0, l.t0 + l.dur, l.duck) for l in aud if l.duck < 1]
    if music:
        duck = ""
        if wins:
            terms = "+".join(f"between(t,{a:.3f},{b:.3f})*{1 - d:.3f}" for a, b, d in wins)
            duck = f",volume='max(0,1-min(1,{terms}))':eval=frame"
        f.append(f"[{mus}:a]aresample=48000,aformat=channel_layouts=stereo{duck}[am]")
        ins.append("[am]")
    for n, l in enumerate(aud):
        ms = round(l.t0 * 1000)
        f.append(f"[{idx[id(l)]}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{l.dur:.3f},asetpts=PTS-STARTPTS,"
                 f"volume={l.volume:.3f},adelay={ms}|{ms}[ak{n}]")
        ins.append(f"[ak{n}]")
    maps = ["-map", "[v]"]
    if ins:
        mix = f"{''.join(ins)}amix=inputs={len(ins)}:normalize=0:duration=longest," if len(ins) > 1 else f"{ins[0]}"
        f.append(f"{mix}alimiter=limit=0.89:level=disabled,apad=whole_dur={plan.total:.3f}[a]")
        maps += ["-map", "[a]", "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    cmd += ["-filter_complex", ";".join(f)] + maps
    return cmd + ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS),
                  "-t", f"{plan.total:.3f}", "-movflags", "+faststart", str(out)]


def compose(plan: Plan, still: Path, music: Path | None, out: Path, bg_hex: str = "#050a12") -> None:
    run(build_command(plan, still, music, out, bg_hex))


# ---- single-frame preview (PIL) -----------------------------------------------------------------------------

def _grab(l: Layer, t_clip: float) -> Image.Image:
    """One RGBA frame of the clip at t_clip seconds (looped), chroma key applied when on."""
    if l.loop and l.clip_len > 0:
        t_clip = l.clip_start + ((t_clip - l.clip_start) % max(0.1, l.clip_len - l.clip_start))
    vf = (_key(l.chroma) + ",") if l.chroma["on"] else ""
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-ss", f"{max(0.0, t_clip):.3f}", "-i", str(l.path),
                        "-frames:v", "1", "-vf", vf + "format=rgba", "-f", "image2pipe", "-vcodec", "png", "-"],
                       capture_output=True)
    if p.returncode != 0 or not p.stdout:
        raise RuntimeError("could not read a frame of the meme clip: " + p.stderr.decode(errors="replace")[-300:])
    return Image.open(io.BytesIO(p.stdout)).convert("RGBA")


def _cut_frame(l: Layer, t_clip: float, bg_rgb) -> Image.Image:
    fg = _grab(l, t_clip)
    if l.chroma["on"]:
        base = Image.new("RGB", (W, H), bg_rgb)
    else:
        s = max(W / fg.width, H / fg.height)
        cover = fg.convert("RGB").resize((round(fg.width * s), round(fg.height * s)))
        cover = cover.crop(((cover.width - W) // 2, (cover.height - H) // 2, (cover.width - W) // 2 + W, (cover.height - H) // 2 + H))
        base = cover.filter(ImageFilter.GaussianBlur(20)).point(lambda v: int(v * 0.85))
    s = min(W / fg.width, H / fg.height)
    fg = fg.resize((round(fg.width * s), round(fg.height * s)))
    base.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2), fg)
    return base


def frame_at(cfg: dict, board: Image.Image, t: float, plan: Plan | None = None) -> Image.Image:
    """What the video shows at time t (seconds on the final timeline): the board with overlays, or a full-screen cut."""
    plan = plan or resolve(cfg)
    if not plan:
        return board
    bg = tuple(int(cfg["canvas"]["bg"]["color"][i:i + 2], 16) for i in (1, 3, 5))
    t = max(0.0, min(t, plan.total - 0.01))
    for l in plan.pre + plan.post:
        if l.t0 <= t < l.t0 + l.dur:
            return _cut_frame(l, l.clip_start + t - l.t0, bg)
    img = board.convert("RGBA")
    for l in plan.overlays:
        if l.t0 <= t < l.t0 + l.dur:
            fr = _grab(l, l.clip_start + t - l.t0)
            pw = max(2, round(l.w * W / 2) * 2)
            fr = fr.resize((pw, round(fr.height * pw / fr.width)))
            img.paste(fr, (round(W * l.x - fr.width / 2), round(H * l.y - fr.height / 2)), fr)
    return img.convert("RGB")
