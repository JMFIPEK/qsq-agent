"""`qsq-agent setup`: make the QSQ skills visible to agent harnesses in a project folder.

The skills are package data (or skills/ in a clone of the repository). Every skill folder is linked
into the folders the harnesses scan, one link per skill, so skills of the project that are already
there stay untouched. Links are junctions on Windows (no admin rights needed), symlinks elsewhere;
`--copy` copies instead (then run setup again after an update).

| Folder in the project             | Read by                                              |
|-----------------------------------|------------------------------------------------------|
| .agents/skills/<skill>            | harness-neutral location (e.g. opencode)             |
| .claude/skills/<skill>            | Claude Code                                          |
| .opencode/skills/<skill>          | opencode                                             |
| <git root>/.hermes/skills/<skill> | Hermes (run `hermes skills trust` once)              |

It also writes .opencode/commands/<skill>.md, so /qsq etc. work in opencode.
Start the harness in the project folder afterwards; runs/ and reports/ are written there.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .resources import SKILLS_DIR


def _skills() -> list[Path]:
    return sorted(p.parent for p in SKILLS_DIR.glob("*/SKILL.md"))


def _git_root(project: Path) -> Path | None:
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=project, capture_output=True, text=True)
    return Path(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None


def _install(src: Path, dst: Path, copy: bool) -> str:
    if dst.exists() or dst.is_symlink():
        if os.path.realpath(dst) == os.path.realpath(src):
            return "already linked"
        if copy and (dst / "SKILL.md").exists() and not dst.is_symlink():
            shutil.rmtree(dst)
        else:
            return "exists, left unchanged"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if copy:
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
        return "copied"
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(dst), str(src)], check=True, capture_output=True)
        return "junction created"
    os.symlink(src, dst, target_is_directory=True)
    return "symlink created"


def _skill_header(skill_md: Path) -> tuple[str, str] | None:
    text = skill_md.read_text(encoding="utf-8")
    name = re.search(r"^name:\s*(\S+)", text, re.M)
    desc = re.search(r"^description:\s*(.+)$", text, re.M)
    return (name.group(1), desc.group(1).split(". ")[0].rstrip(".")) if name and desc else None


def _opencode_commands(project: Path) -> list[str]:
    out = project / ".opencode" / "commands"
    out.mkdir(parents=True, exist_ok=True)
    names = []
    for skill in _skills():
        if not (h := _skill_header(skill / "SKILL.md")):
            continue
        name, desc = h
        (out / f"{name}.md").write_text(
            f"---\ndescription: {desc}\n---\n\n"
            f"Load the skill `{name}` with the skill tool and follow it step by step.\n\n"
            "Additional input from the user: $ARGUMENTS\n", encoding="utf-8")
        names.append(name)
    return names


def setup(project: str | Path = ".", copy: bool = False) -> int:
    project = Path(project).resolve()
    roots = [project / ".agents" / "skills", project / ".claude" / "skills", project / ".opencode" / "skills",
             (_git_root(project) or project) / ".hermes" / "skills"]
    print(f"Skills from {SKILLS_DIR}")
    for root in roots:
        for skill in _skills():
            dst = root / skill.name
            try:
                shown = dst.relative_to(project).as_posix()
            except ValueError:
                shown = dst.as_posix()
            print(f"  {shown}: {_install(skill, dst, copy)}")
    print(f".opencode/commands: /{', /'.join(_opencode_commands(project))}")
    print("Hermes: run `hermes skills trust` once in this project to load the project skills.")
    print("Start the agent harness in this folder and invoke the skill `qsq`.")
    return 0
