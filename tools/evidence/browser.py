#!/usr/bin/env python3
"""Runs a Playwright script with the browser this machine keeps for the roles.

  browser.py SCRIPT [ARGUMENT ...]   run a script, such as one that opens a page and takes pictures
  browser.py --check                 say whether the browser is ready
  browser.py --install               install Playwright and its own Chromium, about 300 MB

The browser lives under the state folder, in browser/, apart from any project.
A script is ordinary Playwright: const { chromium } = require("playwright").

Playwright needs Node.js 20 or newer. When the machine's own node is older,
a newer one is looked for where version managers and Homebrew keep theirs.
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys

STATE = pathlib.Path(os.environ.get("AGENT_HQ_STATE", pathlib.Path.home() / ".agent-hq"))
HOME = STATE / "browser"
PROBE = ("const { chromium } = require('playwright');"
         "chromium.launch().then(async (b) => { const p = await b.newPage(); await p.setContent('<p>ready</p>');"
         " console.log(await p.textContent('p')); await b.close(); }).catch((e) => { console.error(String(e).split('\\n')[0]); process.exit(1); });")


NEEDS_NODE = 20
KEPT = ("~/.nvm/versions/node/*/bin/node", "~/.volta/tools/image/node/*/bin/node", "~/.asdf/installs/nodejs/*/bin/node",
        "~/.local/share/fnm/node-versions/*/installation/bin/node", "~/Library/Application Support/fnm/node-versions/*/installation/bin/node",
        "/opt/homebrew/opt/node*/bin/node", "/usr/local/opt/node*/bin/node", "/opt/homebrew/bin/node", "/usr/local/bin/node")


def version_of(node):
    """Return a node program's version as numbers, such as (22, 3, 0), or None when it won't say."""
    try:
        done = subprocess.run([str(node), "--version"], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = re.match(r"v?(\d+)\.(\d+)\.(\d+)", done.stdout.strip())
    return tuple(int(part) for part in found.groups()) if found else None


def find_node():
    """Return (path, version) of a node new enough for Playwright: the machine's own, else the newest one kept elsewhere. (None, own version) if none."""
    own = shutil.which("node")
    own_version = version_of(own) if own else None
    if own_version and own_version[0] >= NEEDS_NODE:
        return own, own_version
    home = pathlib.Path.home()
    kept = []
    for pattern in KEPT:
        base = home if pattern.startswith("~/") else pathlib.Path("/")
        for path in base.glob(pattern[2:] if pattern.startswith("~/") else pattern[1:]):
            found = version_of(path)
            if found and found[0] >= NEEDS_NODE:
                kept.append((found, str(path)))
    if kept:
        found, path = max(kept)
        return path, found
    return None, own_version


def node_problem():
    """Return None when a node new enough is on this machine, or a sentence that says what is there instead."""
    path, version = find_node()
    if path:
        return None
    have = "no Node.js" if not version else "Node.js " + ".".join(str(part) for part in version)
    return f"Playwright needs Node.js {NEEDS_NODE} or newer, and this machine has {have}"


def environment():
    """Return the environment a script runs in: this machine's, with a new enough node first and the kept Playwright findable."""
    paths = [str(HOME / "node_modules")] + ([os.environ["NODE_PATH"]] if os.environ.get("NODE_PATH") else [])
    env = dict(os.environ, NODE_PATH=os.pathsep.join(paths))
    node, _ = find_node()
    if node:
        env["PATH"] = str(pathlib.Path(node).parent) + os.pathsep + env.get("PATH", "")
    return env


def problem():
    """Return None when a script can open the browser, or what stands in the way."""
    if node_problem():
        return node_problem()
    try:
        done = subprocess.run(["node", "-e", PROBE], capture_output=True, text=True, timeout=90, env=environment(), stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        return "node is not installed"
    except subprocess.TimeoutExpired:
        return "the browser did not open within 90 seconds"
    return None if done.returncode == 0 and "ready" in done.stdout else ((done.stderr or done.stdout).strip()[:300] or "the browser did not open")


def install():
    """Install Playwright and its Chromium under the state folder. Return None when it worked, or what went wrong."""
    if node_problem():
        return node_problem()
    HOME.mkdir(parents=True, exist_ok=True)
    if not (HOME / "package.json").exists():
        (HOME / "package.json").write_text('{"name": "agent-hq-browser", "private": true}\n')
    for command in (["npm", "install", "--no-audit", "--no-fund", "playwright"], ["npx", "playwright", "install", "chromium"]):
        try:
            done = subprocess.run(command, cwd=HOME, capture_output=True, text=True, timeout=1200, stdin=subprocess.DEVNULL, env=environment())
        except (OSError, subprocess.TimeoutExpired) as error:
            return f"{' '.join(command)}: {error}"
        if done.returncode != 0:
            return f"{' '.join(command)}: {(done.stderr or done.stdout).strip()[-300:]}"
    return problem()


def install_node():
    """Install a newer Node.js with Homebrew, beside the machine's own and without replacing it. Return None when it worked."""
    if not shutil.which("brew"):
        return "Homebrew is not on this machine. Install Node.js 22 from https://nodejs.org and run this again"
    try:
        done = subprocess.run(["brew", "install", "node@22"], capture_output=True, text=True, timeout=1800, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"brew install node@22: {error}"
    return node_problem() if done.returncode == 0 else f"brew install node@22: {(done.stderr or done.stdout).strip()[-300:]}"


def main():
    arguments = sys.argv[1:]
    if arguments == ["--check"]:
        found = problem()
        print(f"not ready: {found}" if found else "ready")
        return 1 if found else 0
    if arguments == ["--install"]:
        found = install()
        print(f"could not install: {found}" if found else "installed")
        return 1 if found else 0
    if not arguments or arguments[0].startswith("-"):
        print(__doc__.strip(), file=sys.stderr)
        return 1
    if node_problem():
        print(f"refused: {node_problem()}. Run tools/setup.", file=sys.stderr)
        return 1
    return subprocess.run(["node", *arguments], env=environment()).returncode


if __name__ == "__main__":
    sys.exit(main())
