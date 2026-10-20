"""Set up the QSQ agent: install the Python requirements and make the skills in skills/ visible
to agent harnesses, without copies.

Requirements go into the Python that runs this script (use the venv you will start the harness
with). skills/ is the single source of the skills: the script creates the folders each harness
scans and links their skills/ subfolder to it (a junction on Windows, needs no admin rights; a
symlink elsewhere). The links are local and not tracked by git. Run it once after cloning:

    python setup_agent.py                 # requirements + skill links
    python setup_agent.py --no-install    # skill links only

| Link                              | Read by                                              |
|-----------------------------------|------------------------------------------------------|
| .agents/skills                    | harness-neutral location (e.g. opencode)             |
| .claude/skills                    | Claude Code                                          |
| .opencode/skills                  | opencode                                             |
| <git root>/.hermes/skills         | Hermes (project root = git root; run `hermes skills trust` once) |

It also writes .opencode/commands/<skill>.md for every skill, so /qsq etc. work in opencode
(opencode loads skills through the agent, not as slash commands).

Start the harness in this folder (Development/qsq-agent), the qsq commands run from here.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "skills"


def git(*args: str) -> str | None:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def link(dst: Path) -> str:
    if dst.exists() or dst.is_symlink():
        if os.path.realpath(dst) == os.path.realpath(SOURCE):
            return "already linked"
        return "exists and is not a link to skills/, left unchanged"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(dst), str(SOURCE)], check=True, capture_output=True)
        return "junction created"
    os.symlink(os.path.relpath(SOURCE, dst.parent), dst, target_is_directory=True)
    return "symlink created"


def exclude_locally(pattern: str) -> None:
    """Keep a link outside this folder out of git without changing a tracked file."""
    path = git("rev-parse", "--git-path", "info/exclude")
    if not path:
        return
    p = (ROOT / path) if not Path(path).is_absolute() else Path(path)
    lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
    if pattern not in lines:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join([*lines, pattern]) + "\n", encoding="utf-8")


def skill_header(skill_md: Path) -> tuple[str, str] | None:
    text = skill_md.read_text(encoding="utf-8")
    name = re.search(r"^name:\s*(\S+)", text, re.M)
    desc = re.search(r"^description:\s*(.+)$", text, re.M)
    return (name.group(1), desc.group(1).split(". ")[0].rstrip(".")) if name and desc else None


def write_opencode_commands() -> list[str]:
    out = ROOT / ".opencode" / "commands"
    out.mkdir(parents=True, exist_ok=True)
    names = []
    for skill_md in sorted(SOURCE.glob("*/SKILL.md")):
        if not (h := skill_header(skill_md)):
            continue
        name, desc = h
        (out / f"{name}.md").write_text(
            f"---\ndescription: {desc}\n---\n\n"
            f"Load the skill `{name}` with the skill tool and follow it step by step.\n\n"
            "Additional input from the user: $ARGUMENTS\n", encoding="utf-8")
        names.append(name)
    return names


def install_requirements() -> None:
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    print(f"Installing requirements.txt into {sys.executable}" + ("" if in_venv else " (no venv active)"))
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", str(ROOT / "requirements.txt")], check=True)


def main() -> None:
    if "--no-install" not in sys.argv:
        install_requirements()
    links = [ROOT / ".agents" / "skills", ROOT / ".claude" / "skills", ROOT / ".opencode" / "skills"]
    top = git("rev-parse", "--show-toplevel")
    if top:
        links.append(Path(top) / ".hermes" / "skills")
        exclude_locally("/.hermes/")
    for dst in links:
        try:
            shown = dst.relative_to(ROOT).as_posix()
        except ValueError:
            shown = dst.as_posix()
        print(f"{shown} -> skills/: {link(dst)}")
    print(f".opencode/commands: /{', /'.join(write_opencode_commands())}")
    if top:
        print("Hermes: run `hermes skills trust` once in this repository to load the project skills.")


if __name__ == "__main__":
    main()
