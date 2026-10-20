"""Make the skills in .agents/skills visible to harnesses that only read their own folder.

.agents/skills/ is the single source. This script links harness folders to it (a junction on
Windows, needs no admin rights; a symlink elsewhere), so nothing has to be copied or kept in sync.
The links are local and git-ignored; run this once after cloning.

    python link_skills.py
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / ".agents" / "skills"
LINKS = [
    ROOT / ".claude" / "skills",                # Claude Code
    ROOT / ".opencode" / "skills",              # opencode (also reads .agents/skills; listed once either way)
]


def link(dst: Path) -> str:
    if dst.exists() or dst.is_symlink():
        same = dst.resolve() == SOURCE.resolve()
        return "already linked" if same else "exists and is not a link to .agents/skills, left unchanged"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(dst), str(SOURCE)], check=True, capture_output=True)
        return "junction created"
    os.symlink(os.path.relpath(SOURCE, dst.parent), dst, target_is_directory=True)
    return "symlink created"


def main() -> None:
    for dst in LINKS:
        print(f"{dst.relative_to(ROOT).as_posix()} -> .agents/skills: {link(dst)}")


if __name__ == "__main__":
    main()
