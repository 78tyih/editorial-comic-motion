#!/usr/bin/env python3
"""MP4 -> 6s non-loop GIF -> verification -> QC sheet -> preview -> ZIP.

Usage:
    python3 build_gifs.py --dir ./gifs --manifest ./tasks.json --out ./demo.zip

Manifest is a JSON array of task objects (stable id is required):

    [
      {
        "id": "01",
        "mp4": "01-wallet.mp4",
        "caption": "钱包",
        "group": "web3",
        "status": "pass",
        "retries": 0
      }
    ]

Only tasks with status == "pass" are encoded and delivered. Other statuses
("fail", "review", "rejected", ...) are copied to --failed-dir and excluded
from the ZIP, preview and contact sheet. Nothing is deleted or overwritten
outside the given --dir.

Requires: ffmpeg, ffprobe, Pillow. No absolute paths, no service secrets.
"""
import argparse
import html
import json
import os
import shutil
import subprocess
import sys
import zipfile

from PIL import Image, ImageDraw, ImageStat


def run(cmd):
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"command failed ({proc.returncode}): {' '.join(cmd)}\n"
                           f"{proc.stderr.strip()[:800]}")
    return proc.stdout.strip()


def probe_video(path):
    """Return (width, height, duration_seconds, has_audio)."""
    out = run([
        "ffprobe", "-v", "error", "-show_entries",
        "format=duration:stream=codec_type,width,height",
        "-of", "json", path,
    ])
    data = json.loads(out)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        raise RuntimeError(f"no video stream: {path}")
    duration = (float(data.get("format", {}).get("duration", 0) or 0)
                or float(video.get("duration", 0) or 0))
    audio = any(s.get("codec_type") == "audio" for s in streams)
    return int(video["width"]), int(video["height"]), duration, audio


def target_scale(width, height, target_w, target_h, mode):
    """Return (vf_scale, correct) for the requested aspect policy."""
    ratio = width / height
    target_ratio = target_w / target_h
    if abs(ratio - target_ratio) < 0.01:
        return f"scale={target_w}:{target_h}:flags=lanczos", True
    if mode == "reject":
        raise ValueError(
            f"source {width}x{height} is not {target_w}:{target_h}; "
            f"crop or pad it first (or pass --aspect-mode pad/crop)")
    if mode == "pad":
        return (f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
                f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:white"), True
    return (f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
            f"crop={target_w}:{target_h}"), True


def convert(mp4_path, gif_path, palette_path, seconds, width, height, fps,
            aspect_mode):
    """Two-pass palette. GIF height is odd-safe because GIF has no even requirement."""
    w0, h0, duration, _ = probe_video(mp4_path)
    if duration < seconds - 0.05:
        raise ValueError(f"source too short: {duration:.2f}s < {seconds}s")
    scale, _ = target_scale(w0, h0, width, height, aspect_mode)
    vf = f"fps={fps},{scale},palettegen=stats_mode=diff"
    run(["ffmpeg", "-y", "-v", "error", "-t", str(seconds), "-i", mp4_path,
         "-vf", vf, palette_path])
    # -loop -1 omits the NETSCAPE loop extension. -loop 0 would loop forever.
    run(["ffmpeg", "-y", "-v", "error", "-t", str(seconds), "-i", mp4_path,
         "-i", palette_path, "-lavfi",
         f"fps={fps},{scale}[x];[x][1:v]paletteuse=dither=sierra2_4a",
         "-loop", "-1", gif_path])


def verify_gif(path, expected_frames, expected_seconds, width, height,
               min_luma=18.0):
    """Verify using Pillow, not ffprobe TAG:loop.

    Pillow exposes no 'loop' key when the NETSCAPE loop extension is absent.
    That is the machine-checkable non-loop signal; player behaviour is a
    separate manual check.
    """
    report = {}
    with Image.open(path) as im:
        report["frames"] = getattr(im, "n_frames", 1)
        report["loop_extension"] = "loop" in im.info
        report["width"], report["height"] = im.size
        durations = []
        luma = []
        for i in range(report["frames"]):
            im.seek(i)
            durations.append(im.info.get("duration", 0))
            luma.append(ImageStat.Stat(im.convert("L")).mean[0])
    report["duration_sec"] = round(sum(durations) / 1000, 3)
    report["min_luma"] = round(min(luma), 2)
    errors = []
    if report["loop_extension"]:
        errors.append("NETSCAPE loop extension present (infinite loop)")
    if abs(report["frames"] - expected_frames) > 2:
        errors.append(f"frame count {report['frames']} != ~{expected_frames}")
    if abs(report["duration_sec"] - expected_seconds) > 0.25:
        errors.append(f"duration {report['duration_sec']}s != ~{expected_seconds}s")
    if (report["width"], report["height"]) != (width, height):
        errors.append(f"size {report['width']}x{report['height']} != {width}x{height}")
    if report["min_luma"] < min_luma:
        errors.append(f"suspected black frame (min luma {report['min_luma']})")
    report["status"] = "pass" if not errors else "fail"
    report["errors"] = errors
    return report


def build_qc_sheet(entries, out_path, frames=(0.0, 2.0, 4.0, 5.8),
                   per_sheet=12, fw=360, fh=203, label_w=96):
    """Four-frame screening only; not proof of full-clip quality."""
    paths = []
    for start in range(0, len(entries), per_sheet):
        chunk = entries[start:start + per_sheet]
        sheet = Image.new("RGB", (label_w + len(frames) * fw,
                                  len(chunk) * (fh + 6)), "white")
        draw = ImageDraw.Draw(sheet)
        for row, (task, gif_path) in enumerate(chunk):
            draw.text((6, row * (fh + 6) + 8), str(task["id"]),
                      fill=(180, 40, 30))
            for col, sec in enumerate(frames):
                frame = gif_path + f".qc{col}.png"
                run(["ffmpeg", "-y", "-v", "error", "-ss", str(sec),
                     "-i", gif_path, "-frames:v", "1", frame])
                with Image.open(frame) as src:
                    im = src.convert("RGB").resize((fw, fh), Image.LANCZOS)
                sheet.paste(im, (label_w + col * fw, row * (fh + 6)))
                os.remove(frame)
        path = out_path if len(entries) <= per_sheet else (
            os.path.splitext(out_path)[0] + f"-{start // per_sheet + 1}.png")
        sheet.save(path)
        paths.append(path)
    return paths


def build_preview(entries, out_path, title, seconds, frames, fps):
    cards = []
    for task, gif_name in entries:
        cap = html.escape(str(task.get("caption", task["id"])))
        cards.append(f"""    <article class="card">
      <img src="{html.escape(gif_name)}" alt="{cap}" loading="lazy">
      <div class="meta"><span class="num">{html.escape(str(task['id']))}</span>
        <span class="grp">{html.escape(str(task.get('group', '')))}</span>
        <span class="cap">{cap}</span></div>
      <div class="spec">{seconds:.2f}s · ~{frames} frames · {fps}fps · no loop extension</div>
    </article>""")
    doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<style>
:root{{--bg:#f7f7f5;--ink:#2d2d2a;--muted:#77756f;--accent:#d88060;--line:#e3e2dd}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);
  font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Helvetica Neue",sans-serif}}
header{{padding:32px 28px 18px;border-bottom:1px solid var(--line)}}
h1{{margin:0 0 6px;font-size:22px;font-weight:600}}
p{{margin:0;color:var(--muted);font-size:13px;line-height:1.7}}
main{{padding:24px 28px 48px;display:grid;
  grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:18px}}
.card{{background:#fff;border:1px solid var(--line);border-radius:10px;overflow:hidden}}
.card img{{display:block;width:100%;background:#fff}}
.meta{{display:flex;align-items:center;gap:10px;padding:12px 14px 4px}}
.num{{font-size:12px;color:var(--accent);font-weight:700}}
.grp{{font-size:11px;color:var(--muted);background:#f1f0ec;padding:2px 7px;border-radius:9px}}
.cap{{font-size:14px;font-weight:600}}
.spec{{padding:2px 14px 12px;color:var(--muted);font-size:11px}}
@media(max-width:640px){{main{{padding:16px;grid-template-columns:1fr}}}}
</style></head><body>
<header><h1>{html.escape(title)}</h1>
<p>默认规格：{seconds:.2f} 秒 · 约 {frames} 帧 · {fps}fps · 不写入循环扩展 · 无音轨。</p>
</header><main>
{chr(10).join(cards)}
</main></body></html>"""
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(doc)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="directory containing the .mp4 files")
    ap.add_argument("--manifest", required=True, help="JSON array of task objects")
    ap.add_argument("--out", required=True, help="output ZIP path")
    ap.add_argument("--qc", default="qc-sheet.png", help="QC sheet path")
    ap.add_argument("--report", default=None, help="verification JSON path")
    ap.add_argument("--failed-dir", default=None, help="where failed items are copied")
    ap.add_argument("--title", default="动态图预览")
    ap.add_argument("--seconds", type=float, default=6.0)
    ap.add_argument("--width", type=int, default=720)
    ap.add_argument("--height", type=int, default=405)
    ap.add_argument("--fps", type=int, default=15)
    ap.add_argument("--aspect-mode", choices=("reject", "pad", "crop"),
                    default="reject")
    args = ap.parse_args()

    tasks = json.load(open(args.manifest, encoding="utf-8"))
    expected_frames = round(args.seconds * args.fps)
    failed_dir = args.failed_dir or os.path.join(args.dir, "_failed")
    os.makedirs(failed_dir, exist_ok=True)

    passed, reports = [], []
    for task in tasks:
        tid = str(task["id"])
        if task.get("status", "pass") != "pass":
            reports.append({"id": tid, "status": "excluded",
                            "reason": task.get("status")})
            print(f"[EXCLUDED] {tid}: status={task.get('status')}")
            continue
        mp4 = os.path.join(args.dir, task["mp4"])
        gif = os.path.join(args.dir, tid + ".gif")
        palette = os.path.join(args.dir, f"_palette_{tid}.png")
        try:
            convert(mp4, gif, palette, args.seconds, args.width, args.height,
                    args.fps, args.aspect_mode)
            info = verify_gif(gif, expected_frames, args.seconds,
                              args.width, args.height)
            if info["status"] != "pass":
                shutil.copy2(gif, os.path.join(failed_dir, tid + ".gif"))
            else:
                passed.append((task, gif, tid + ".gif"))
        except (ValueError, RuntimeError, OSError) as exc:
            info = {"status": "fail", "errors": [str(exc)]}
            reports.append({"id": tid, **info})
            print(f"[FAIL] {tid}: {exc}")
            continue
        finally:
            if os.path.exists(palette):
                os.remove(palette)
        reports.append({"id": tid, "mp4": task["mp4"], "gif": tid + ".gif", **info})
        print(f"[{info['status'].upper()}] {tid}: frames={info['frames']} "
              f"dur={info['duration_sec']}s loop_ext={info['loop_extension']} "
              f"size={info['width']}x{info['height']}")

    if not passed:
        print("No passing GIF; ZIP not written.", file=sys.stderr)
        if args.report:
            json.dump(reports, open(args.report, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=2)
        return 1

    entries = [(task, gif) for task, gif, _ in passed]
    build_qc_sheet(entries, args.qc)
    preview = os.path.join(args.dir, "preview.html")
    build_preview([(task, name) for task, _, name in passed], preview,
                  args.title, args.seconds, expected_frames, args.fps)

    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            json.dump(reports, f, ensure_ascii=False, indent=2)
    with zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(preview, "preview.html")
        for task, _, name in passed:
            z.write(os.path.join(args.dir, task["mp4"]), task["mp4"])
            z.write(os.path.join(args.dir, name), name)
        if args.report:
            z.write(args.report, "verification.json")
    with zipfile.ZipFile(args.out) as z:
        print("ZIP:", args.out, "entries:", len(z.namelist()),
              "testzip:", z.testzip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
