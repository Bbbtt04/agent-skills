"""Link selected repository skills without copying or replacing installed files."""
import argparse
import os
from pathlib import Path
import re
import subprocess

root = Path(__file__).resolve().parent / "skills"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("skills", nargs="+", help="Skill directory names under skills/")
args = parser.parse_args()
dest = Path.home() / ".agents" / "skills"
dest.mkdir(parents=True, exist_ok=True)
for name in args.skills:
    source = root / name
    target = dest / name
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name) or not (source / "SKILL.md").is_file():
        parser.error(f"Unknown skill: {name}")
    if target.resolve() == source.resolve():
        print(f"Already linked: {target}")
        continue
    if os.path.lexists(target):
        parser.error(f"Already exists: {target}")
    if os.name == "nt":
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                        "$ErrorActionPreference='Stop'; New-Item -ItemType Junction "
                        "-Path $env:SKILL_LINK -Target $env:SKILL_SOURCE | Out-Null"],
                       env={**os.environ, "SKILL_LINK": str(target), "SKILL_SOURCE": str(source)},
                       check=True)
    else:
        target.symlink_to(source, target_is_directory=True)
    if not target.samefile(source):
        parser.error(f"Link verification failed: {target}")
    print(f"Linked: {target}")
