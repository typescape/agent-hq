"""Finds the programs the company needs on a machine, and installs the ones it lacks.

A program is installed with Homebrew where the machine has it, with the
program's own installer where it has one, or with apt on a Linux machine.
Nothing here asks a question: tools/setup asks, and then calls install.
"""
import os
import pathlib
import platform
import shutil
import subprocess
import tempfile
import urllib.request

from linear import certificates

HOMEBREW_INSTALLER = "https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh"
KEPT = ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin", "/home/linuxbrew/.linuxbrew/bin")


def widen_path():
    """Add the folders installers put programs in to this process's search path. Return the ones that were not on it."""
    have = os.environ.get("PATH", "").split(os.pathsep)
    added = [str(pathlib.Path(place).expanduser()) for place in KEPT]
    added = [place for place in added if os.path.isdir(place) and place not in have]
    if added:
        os.environ["PATH"] = os.pathsep.join(have + added)
    return added


def download(url, path):
    """Download one file. Return None when it is there, or what went wrong.

    curl does the download where the machine has it, because Python on a Mac
    can lack the certificates to check a site.
    """
    if shutil.which("curl"):
        got = subprocess.run(["curl", "-fsSL", "--retry", "2", "-o", str(path), url], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        return None if got.returncode == 0 else f"could not download {url}: {got.stderr.strip()[:200] or 'curl failed'}"
    try:
        with urllib.request.urlopen(url, timeout=60, context=certificates()) as reply:
            pathlib.Path(path).write_bytes(reply.read())
    except OSError as error:
        return f"could not download {url}: {error}"
    return None


def run_script(url, shell="sh", answers=False):
    """Download an installer and run it, showing its output. Return None when it ran cleanly, or what went wrong.

    `answers` lets the installer read what a person types, such as the machine's password.
    """
    with tempfile.TemporaryDirectory() as folder:
        script = pathlib.Path(folder) / "install.sh"
        problem = download(url, script)
        if problem:
            return problem
        ran = subprocess.run([shell, str(script)], stdin=None if answers else subprocess.DEVNULL, env=dict(os.environ))
        if ran.returncode != 0:
            return f"the installer from {url} ended with exit {ran.returncode}; its own messages are above"
    return None


def needs_homebrew():
    """Say whether this is a Mac without Homebrew, which is how a Mac gets most of what the company needs."""
    return platform.system() == "Darwin" and not shutil.which("brew")


def install_homebrew():
    """Install Homebrew with its own installer, which asks for the Mac's password. Return None when brew is there afterwards."""
    problem = run_script(HOMEBREW_INSTALLER, shell="bash", answers=True)
    widen_path()
    if problem:
        return problem
    return None if shutil.which("brew") else "Homebrew's installer ran, but there is still no brew on this machine"


def way(need):
    """Say how a program would be installed here, as (words, command or address), or None when this machine has no way."""
    if need.get("brew") and shutil.which("brew"):
        return "Homebrew", ["brew", "install", *need["brew"]]
    if need.get("script"):
        return "its own installer", need["script"]
    if need.get("apt") and shutil.which("apt-get"):
        root = hasattr(os, "geteuid") and os.geteuid() == 0
        return "apt", ([] if root or not shutil.which("sudo") else ["sudo"]) + ["apt-get", "install", "-y", *need["apt"]]
    return None


def install(need, found):
    """Install one program the way this machine can, showing the installer's output. Return None when it is there afterwards.

    `found` says whether the program is on the machine, and is asked again once the installer has run.
    """
    how = way(need)
    if not how:
        return f"this machine has no way to install it. Get it from {need['from']}"
    words, step = how
    if isinstance(step, str):
        problem = run_script(step, shell="bash")
    else:
        try:
            ran = subprocess.run(step)
            problem = None if ran.returncode == 0 else f"{' '.join(step)} ended with exit {ran.returncode}; its own messages are above"
        except OSError as error:
            problem = f"{' '.join(step)}: {error}"
    widen_path()
    if problem:
        return problem
    return None if found() else f"{words} ran, but there is still no {need['program']} on this machine"
