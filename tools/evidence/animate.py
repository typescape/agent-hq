#!/usr/bin/env python3
"""Turns a recording into an animated picture, which plays inline in a pull request.

  animate.py RECORDING [--out FILE.gif]   make it, and print where it is
  animate.py --check                      say whether this machine can make one

GitHub plays a video inline only when a person uploads it in the browser. A
recording a program stores can only be downloaded. An animated picture shows
inline like any other picture, so it is what a reader watches. The recording
itself is not kept: after a few final evals a founder found the animated
picture enough.

It needs ffmpeg. The picture is made smaller, in size and in frames a second,
until it fits the size limit for pictures in evidence.json.
"""
import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
KEPT = ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg")
TRIES = ((960, 8), (800, 6), (640, 5), (480, 4))


def ffmpeg():
    """Find ffmpeg on the search path, or where Homebrew keeps it. None when this machine has none."""
    found = shutil.which("ffmpeg")
    return found or next((place for place in KEPT if os.access(place, os.X_OK)), None)


def main():
    parser = argparse.ArgumentParser(description="Turn a recording into an animated picture that plays inline.")
    parser.add_argument("recording", nargs="?")
    parser.add_argument("--out")
    parser.add_argument("--check", action="store_true")
    asked = parser.parse_args()
    program = ffmpeg()
    if not program:
        print("ffmpeg is not installed, so a recording can't be turned into a picture that plays inline. "
              "Install it with: brew install ffmpeg. Until then, post pictures of its key moments.", file=sys.stderr)
        return 3
    if asked.check:
        print("ready")
        return 0
    source = pathlib.Path(asked.recording or "")
    if not source.is_file() or source.stat().st_size == 0:
        print(f"refused: {source} is missing or empty", file=sys.stderr)
        return 1
    out = pathlib.Path(asked.out) if asked.out else source.with_suffix(".gif")
    limit = json.loads((HERE / "evidence.json").read_text())["largest_file_mb"] * 1024 * 1024
    for width, frames in TRIES:
        look = f"fps={frames},scale='min({width},iw)':-2:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4"
        done = subprocess.run([program, "-y", "-loglevel", "error", "-i", str(source), "-filter_complex", look, str(out)], capture_output=True, text=True)
        if done.returncode != 0 or not out.is_file():
            print(f"ffmpeg could not make the picture: {(done.stderr or done.stdout).strip()[:300]}", file=sys.stderr)
            return 2
        if out.stat().st_size <= limit:
            print(out)
            return 0
    print(f"refused: {source.name} is too long to fit a picture under {limit // (1024 * 1024)} MB. Record a shorter one, or several short ones.", file=sys.stderr)
    out.unlink(missing_ok=True)
    return 1


if __name__ == "__main__":
    sys.exit(main())
