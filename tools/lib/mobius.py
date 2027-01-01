"""Installs Mobius, the chat view the company uses in the Herdr app, and fits the company panel into its layout.

Mobius (https://github.com/typescape/mobius) shows each agent's tab as a
conversation with a reply box. It is the company's own flavour of Flockbook
(https://github.com/minchenlee/flockbook, MIT), someone else's program, and
it comes in two parts, both named in herdr-panel/mobius.json.

The base release is the release of that program Mobius is built on. It gives
the helper program, the layout, the themes and the keys, under the names
that program gave them. One exact release is installed, named with the
checksums of its installer and of its list of files. Every file is
downloaded and checked against those before anything runs.

Mobius's own mod is then fetched at one named commit and put over the base
release's.

The base release's layout is left as its installer wrote it. The company's
layout is made from it: the same layout with the company panel as a column on
the right, under the company's own name.
"""
import copy
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import tempfile

import herdr
import provision

HERE = pathlib.Path(__file__).resolve().parent
PINS = json.loads((HERE.parent / "herdr-panel" / "mobius.json").read_text())
COLUMN = json.loads((HERE.parent / "herdr-panel" / "layouts" / "company-column.json").read_text())


def home():
    return herdr.app_home() / "flockbook"


def helper():
    return home() / "bin" / "flockbook-modfeed"


def base_state():
    """Say how the base release on this machine compares with the one this repo names: "missing", "differs" or "same".

    The helper on the machine is compared, byte for byte, with the helpers of
    the named release. Its own version command is no use for this: it gives
    the helper's internal number, which is the same across releases.
    """
    if not helper().exists() or not (herdr.app_home() / "layouts" / f"{PINS['base_layout']}.json").exists():
        return "missing"
    return "same" if sha256(helper()) in PINS["base"]["helpers"].values() else "differs"


def sha256(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def mod():
    return herdr.app_home() / "mods" / "flockbook"


def checkout():
    """Where Mobius's own code is kept on this machine."""
    return pathlib.Path(os.environ.get("AGENT_HQ_STATE", pathlib.Path.home() / ".agent-hq")) / "mobius"


def git(*words):
    """Run git in the Mobius checkout. Return (whether it worked, what it printed)."""
    try:
        done = subprocess.run(["git", "-C", str(checkout()), *words], capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, str(error)
    return done.returncode == 0, (done.stdout if done.returncode == 0 else done.stderr or done.stdout).strip()


def fetched():
    """Say whether the checkout holds exactly the commit this repo names, with no file changed."""
    if not (checkout() / ".git").exists():
        return False
    at, changed = git("rev-parse", "HEAD"), git("status", "--porcelain")
    return at == (True, PINS["commit"]) and changed == (True, "")


def fetch():
    """Bring the Mobius checkout to the commit this repo names. Return None when it is there, or the problem.

    Git names a commit by a hash of everything in it, so the commit asked for
    by its full name can only be the one this repo was written against.
    """
    if fetched():
        return None
    checkout().mkdir(parents=True, exist_ok=True)
    want = PINS["commit"]
    for words in (("init", "-q"), ("fetch", "-q", "--depth", "1", PINS["repository"], want),
                  ("checkout", "-q", "-f", "--detach", "FETCH_HEAD"), ("clean", "-q", "-f", "-d", "-x")):
        worked, said = git(*words)
        if not worked:
            return f"git {words[0]} failed: {said[:300] or 'it said nothing'}"
    return None if fetched() else f"the checkout at {checkout()} is not at commit {want[:7]}"


def files():
    """Return the files of the mod in the Mobius checkout, by their path inside the mod."""
    root = checkout() / PINS["mod"]
    return {path.relative_to(root).as_posix(): path for path in sorted(root.rglob("*")) if path.is_file()}


def mod_state():
    """Say how the mod in the Herdr app compares with Mobius: "no mobius", "differs" or "same"."""
    if not fetched():
        return "no mobius"
    for name, path in files().items():
        placed = mod() / name
        if not placed.exists() or placed.read_bytes() != path.read_bytes():
            return "differs"
    return "same"


def install_mod():
    """Put Mobius's mod over the base release's in the Herdr app. Return (how many files changed, a problem or None).

    The files as they were are put back if the Herdr app finds a problem with the result.
    """
    before = {}
    for name, path in files().items():
        placed = mod() / name
        if placed.exists() and placed.read_bytes() == path.read_bytes():
            continue
        before[name] = placed.read_bytes() if placed.exists() else None
        placed.parent.mkdir(parents=True, exist_ok=True)
        placed.write_bytes(path.read_bytes())
    problem = herdr.check_mod(mod()) if before else None
    if problem:
        for name, was in before.items():
            (mod() / name).unlink() if was is None else (mod() / name).write_bytes(was)
        return 0, problem
    shutil.rmtree(home() / "as-installed", ignore_errors=True)
    return len(before), None


def install_base():
    """Download the base release, check every file, and run its own installer on it. Return None when it worked.

    The installer is given the checked files on this machine, so it downloads nothing itself.
    It leaves a file of the mod that Mobius changed as it is; install_mod then writes Mobius's.
    """
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        for name in ("SHA256SUMS", "install.sh", *PINS["base"]["helpers"]):
            problem = provision.download(f"{PINS['base']['release']}/{name}", folder / name)
            if problem:
                return problem
        for name, want in PINS["base"]["sha256"].items():
            if sha256(folder / name) != want:
                return f"{name} from {PINS['base']['release']} is not the file this repo names. Nothing was installed"
        for name, want in PINS["base"]["helpers"].items():
            if sha256(folder / name) != want:
                return f"{name} from {PINS['base']['release']} is not the file this repo names. Nothing was installed"
        try:
            ran = subprocess.run(["sh", str(folder / "install.sh"), "--home", str(herdr.app_home())], stdin=subprocess.DEVNULL,
                                 env=dict(os.environ, FLOCKBOOK_RELEASE_URL=folder.as_uri()))
        except OSError as error:
            return f"the base release's installer could not be run: {error}"
        if ran.returncode != 0:
            return f"the base release's installer ended with exit {ran.returncode}; its own messages are above"
    return None if base_state() == "same" else f"the base release's installer ran, but the helper on this machine is not the one from release {PINS['base']['version']}"


def settle_settings():
    """Set the settings the company wants for Mobius, where the file doesn't already say. Return the names it set."""
    path = home() / "config.json"
    try:
        have = json.loads(path.read_text()) if path.exists() else {}
    except ValueError:
        return []
    new = {name: value for name, value in PINS["settings"].items() if name not in have}
    if new:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(dict(have, **new), indent=2) + "\n")
    return sorted(new)


def company_layout(theirs):
    """Return the base release's layout with the company panel as the last column. That layout is not changed."""
    ours = copy.deepcopy(theirs)
    ours["children"] = [child for child in ours.get("children", []) if child.get("id") != COLUMN["id"]] + [copy.deepcopy(COLUMN)]
    return ours


def layout_state():
    """Say how the company's layout in the Herdr app compares with what it should be: "no base", "missing", "differs" or "same"."""
    base, placed = (herdr.app_home() / "layouts" / f"{PINS[name]}.json" for name in ("base_layout", "our_layout"))
    if not base.exists():
        return "no base"
    if not placed.exists():
        return "missing"
    try:
        return "same" if json.loads(placed.read_text()) == company_layout(json.loads(base.read_text())) else "differs"
    except ValueError:
        return "differs"


def install_layout():
    """Write the company's layout into the Herdr app, made from the base release's as it is installed. Return where it went."""
    base, placed = (herdr.app_home() / "layouts" / f"{PINS[name]}.json" for name in ("base_layout", "our_layout"))
    placed.write_text(json.dumps(company_layout(json.loads(base.read_text())), indent=2) + "\n")
    return placed


def settle_keys():
    """Give the company's layout the same keys the base release's has. Return True when the keys file was changed."""
    path = herdr.app_home() / "keys.json"
    try:
        keys = json.loads(path.read_text()) if path.exists() else {}
    except ValueError:
        return False
    theirs = keys.get(f"layout:{PINS['base_layout']}")
    if not isinstance(theirs, dict) or keys.get(f"layout:{PINS['our_layout']}") == theirs:
        return False
    keys[f"layout:{PINS['our_layout']}"] = dict(theirs)
    path.write_text(json.dumps(keys, indent=2) + "\n")
    return True
