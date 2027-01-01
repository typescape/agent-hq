"""Finds herdr-core on this machine, installs the Herdr app or the core alone, and keeps the core running.

The Herdr app is a window over herdr-core, whose command is `hc`. Everything
here talks to `hc`. The Herdr TUI is a different program and is not used.
"""
import json
import os
import pathlib
import platform
import shutil
import subprocess
import time

import provision

last_problem = None
APP_INSTALLER = "https://releases.herdr.dev/app/install.sh"
CORE_INSTALLER = "https://releases.herdr.dev/core/install.sh"


def program():
    """Return the path of hc, or None. The installers put it in ~/.local/bin, which may not be on PATH."""
    local = pathlib.Path.home() / ".local" / "bin" / "hc"
    return shutil.which("hc") or (str(local) if local.exists() else None)


def app_program():
    """Return the path of herdr-app, the command that drives the app's window, or None."""
    home = pathlib.Path.home()
    places = (home / ".local" / "bin" / "herdr-app", pathlib.Path("/opt/homebrew/bin/herdr-app"), pathlib.Path("/usr/local/bin/herdr-app"),
              home / "Applications" / "Herdr.app" / "Contents" / "MacOS" / "Herdr",
              pathlib.Path("/Applications/Herdr.app/Contents/MacOS/Herdr"))
    return shutil.which("herdr-app") or next((str(place) for place in places if place.exists()), None)


def app_do(path, command, arguments):
    """Run one action in the app's window. Return None when it worked, or what the app said when it did not."""
    try:
        done = subprocess.run([path, "do", command, json.dumps(arguments, ensure_ascii=False)], capture_output=True, text=True,
                              timeout=15, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        return str(error)
    said = (done.stdout or done.stderr).strip()
    return None if done.returncode == 0 and '"error"' not in said else (said[:200] or f"exit {done.returncode}")


def name_in_app(space, space_name, tab, tab_name, tries=1, pause=2.0):
    """Give a run's space and tab readable names in the app's window. Return None when both took, or what went wrong.

    The app takes a moment to pick up a terminal it did not start, and it can
    only name a space once it has. So each name is asked for again until it
    takes or the tries run out.
    """
    path = app_program()
    if not path:
        return "the Herdr app's command, herdr-app, is not on this machine"
    problems = []
    for command, target, name in (("space.rename", space, space_name), ("tab.rename", tab, tab_name)):
        problem = None
        for attempt in range(tries):
            problem = app_do(path, command, {"id": target, "name": name})
            if problem is None:
                break
            if attempt + 1 < tries:
                time.sleep(pause)
        if problem:
            problems.append(f"{command} said: {problem}")
    return "; ".join(problems) or None


def app_home():
    """Return the folder the Herdr app keeps its interface in."""
    return pathlib.Path(os.environ.get("HERDR_APP_HOME") or pathlib.Path.home() / ".config" / "herdr-app")


def panel_state(source):
    """Say how a mod in this repo compares with the copy in the Herdr app: "no app", "missing", "differs" or "same"."""
    source, placed = pathlib.Path(source), app_home() / "mods" / pathlib.Path(source).name
    if not app_home().exists():
        return "no app"
    if not placed.exists():
        return "missing"
    files = sorted(path.relative_to(source) for path in source.rglob("*") if path.is_file())
    same = all((placed / name).exists() and (placed / name).read_bytes() == (source / name).read_bytes() for name in files)
    return "same" if same else "differs"


def install_panel(source):
    """Copy a mod from this repo into the Herdr app, which picks it up at once. Return where it went."""
    source = pathlib.Path(source)
    placed = app_home() / "mods" / source.name
    shutil.copytree(source, placed, dirs_exist_ok=True)
    return placed


def layout_problem(name):
    """Return what the Herdr app wrote down about a layout it could not read, or None when it wrote nothing."""
    for path in (app_home() / "layouts" / f"{name}.error", app_home() / f"{name}.error", app_home() / "layout.error"):
        if path.exists() and path.read_text().strip():
            return path.read_text().strip()[:400]
    return None


def switch_layout(name):
    """Show a layout in the Herdr app's window. Return None when it worked, or what the app said."""
    path = app_program()
    return app_do(path, "layout.switch", {"name": name}) if path else "the Herdr app's command, herdr-app, is not on this machine"


def check_mod(folder):
    """Ask the Herdr app to load and draw a mod once. Return None when it passes, or what the app said."""
    path = app_program()
    if not path:
        return "the Herdr app's command, herdr-app, is not on this machine"
    try:
        done = subprocess.run([path, "check", str(folder)], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        return str(error)
    return None if done.returncode == 0 else ((done.stderr or done.stdout).strip()[:600] or f"exit {done.returncode}")


def server_is_up():
    path = program()
    if not path:
        return False
    done = subprocess.run([path, "server", "status", "--json"], capture_output=True, stdin=subprocess.DEVNULL)
    return done.returncode == 0


def start_server(env=None):
    """Start the core if it is stopped. Return True once it answers."""
    if server_is_up():
        return True
    path = program()
    if not path:
        return False
    subprocess.run([path, "server", "start"], capture_output=True, stdin=subprocess.DEVNULL, env=env)
    return server_is_up()


def has_a_desktop():
    """Say whether this machine can show the app's window. A Linux machine with no display gets the core alone."""
    return platform.system() != "Linux" or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def app_is_installed():
    """Say whether the Herdr app itself is on this machine, not only the core it runs on."""
    home = pathlib.Path.home()
    places = (home / "Applications" / "Herdr.app", pathlib.Path("/Applications/Herdr.app"), home / ".local" / "bin" / "herdr-app")
    return bool(shutil.which("herdr-app")) or any(place.exists() for place in places)


def is_installed():
    """Say whether this machine has what it should: the app where there is a desktop, the core alone otherwise."""
    return app_is_installed() if has_a_desktop() else bool(program())


def what_to_install():
    """Name what this machine should get and how: the app where there is a desktop, the core alone otherwise."""
    if not has_a_desktop():
        return "herdr-core", f"its installer from {CORE_INSTALLER}"
    if platform.system() == "Darwin" and shutil.which("brew"):
        return "the Herdr app", "brew install --cask herdr-app"
    return "the Herdr app", f"its installer from {APP_INSTALLER}"


def run_installer(url):
    """Download one of Herdr's installers and run it, showing its output. Return True if it ran cleanly.

    When it doesn't, last_problem says why.
    """
    global last_problem
    last_problem = provision.run_script(url)
    return last_problem is None


def install_core():
    """Install herdr-core with its own installer. Return True when hc is there afterwards."""
    global last_problem
    if run_installer(CORE_INSTALLER) and not program():
        last_problem = "the installer ran, but there is still no hc in ~/.local/bin or on the PATH"
    return bool(program())


def install():
    """Install the Herdr app, or the core alone on a machine with no desktop. Return True when it is there afterwards.

    If Homebrew doesn't deliver the app, the app's own installer is used. Homebrew's
    package brings the app without the core, so the core is installed after it when it is missing.
    """
    if not has_a_desktop():
        return install_core()
    if platform.system() == "Darwin" and shutil.which("brew"):
        subprocess.run(["brew", "install", "--cask", "herdr-app"], stdin=subprocess.DEVNULL)
    if not app_is_installed():
        run_installer(APP_INSTALLER)
    if not program():
        install_core()
    return is_installed()
