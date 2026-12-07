#!/usr/bin/env python3
"""Install or maintain the user-level skill."""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAME = "youtube-audience-intelligence"
PREFERENCE = "filtering-preference.json"
LEGACY_PROFILE = "audience-profile.json"
AGENT_ROOTS = {"codex": ".agents", "claude-code": ".claude"}
TEMPLATES = {"A": "SKILL.all-experience.md", "B": "SKILL.exclude-beginners.md"}
SETUP_QUESTION = """Before we set up your skill, let's establish whether you want to filter out comments from complete beginners.

For example, if your business targets business owners already generating $50,000 per month, you probably don't want insights from people who haven't started a business yet.

**Whose comments would you like to analyse?**

A. All experience levels (recommended default).

B. Exclude complete beginners.

Please select A or B."""
COLLECTOR = "collect_comments.py"
BATCHES = "research_batches.py"


class InstallError(Exception):
    pass


def destination_for(agent):
    return Path.home() / AGENT_ROOTS[agent] / "skills" / NAME


def python_in(skill):
    if sys.platform == "win32":
        return skill / ".venv" / "Scripts" / "python.exe"
    return skill / ".venv" / "bin" / "python"


def validate_skill(content, folder_name=NAME):
    lines = content.splitlines()
    if (
        len(lines) < 6
        or lines[:2] != ["---", f"name: {NAME}"]
        or folder_name != NAME
        or not lines[2].startswith("description: ")
        or lines[3:5] != ["license: MIT", "---"]
        or not any(line.strip() for line in lines[5:])
    ):
        raise InstallError("The skill frontmatter, folder name or Markdown body is invalid.")
    try:
        description = json.loads(lines[2].removeprefix("description: "))
    except ValueError as error:
        raise InstallError("The description must be a quoted string.") from error
    if (
        not isinstance(description, str)
        or not 1 <= len(description.strip()) <= 1024
        or not description.isprintable()
    ):
        raise InstallError("The skill has an invalid description.")


def run_python(python, args, label, timeout=90):
    try:
        subprocess.run([str(python), "-X", "utf8", *args], check=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as error:
        raise InstallError(f"{label} failed. {error}") from error


def verify(skill, name=NAME):
    validate_skill((skill / "SKILL.md").read_text(encoding="utf-8"), name)
    if existing_preference(skill) not in TEMPLATES:
        raise InstallError("Migrate the previous installation by selecting template A or B.")
    if not (skill / "requirements.txt").is_file():
        raise InstallError("The installed dependency specification is missing.")
    python = python_in(skill)
    run_python(python, ["-m", "pip", "check"], "Dependency verification")
    scripts = skill / "scripts"
    run_python(python, [str(scripts / COLLECTOR), "--self-check"], "Collector verification")
    run_python(python, [str(scripts / BATCHES), "--help"], "Batch script verification")


def existing_preference(destination):
    if destination.is_symlink() or destination.exists() and not destination.is_dir():
        raise InstallError(f"The destination is not a regular skill directory: {destination}.")
    if not destination.exists():
        return None
    preference = destination / PREFERENCE
    legacy = destination / LEGACY_PROFILE
    for marker in (preference, legacy):
        if marker.is_symlink() or marker.exists() and not marker.is_file():
            raise InstallError(f"The installation marker is not a regular file: {marker}.")
    if preference.is_file():
        try:
            selected = json.loads(preference.read_text(encoding="utf-8"))
        except ValueError as error:
            raise InstallError(f"The saved filtering preference is invalid: {preference}.") from error
        if not isinstance(selected, str) or selected not in TEMPLATES:
            raise InstallError(f"The saved filtering preference must be A or B: {preference}.")
        return selected
    if legacy.is_file() and (destination / "SKILL.md").is_file():
        return "legacy"
    raise InstallError(f"An unmanaged skill directory already exists at {destination}. Review or move it first.")


def check_prerequisites():
    if sys.version_info < (3, 11):
        raise InstallError("Python 3.11 or newer is required. See the README for OS-specific setup.")
    try:
        import ensurepip
        import venv
    except ImportError as error:
        raise InstallError("Python needs venv and ensurepip. See the README for OS-specific setup.") from error
    if not ensurepip.version():
        raise InstallError("Python's bundled pip is unavailable. See the README for OS-specific setup.")
    return venv.EnvBuilder


def install(destination, selected=None):
    environment_builder = check_prerequisites()
    previous = existing_preference(destination)
    selected = previous if selected is None else selected
    if selected not in TEMPLATES:
        raise InstallError("Select template A or B before installing or migrating. See the README.")
    template = ROOT / "templates" / TEMPLATES[selected]
    destination.parent.mkdir(parents=True, exist_ok=True)
    lock = destination.parent / f".{NAME}-install"
    try:
        lock.mkdir(mode=0o700)
    except FileExistsError as error:
        raise InstallError(f"An installation is active or interrupted. Inspect {lock} before retrying.") from error

    staged = lock / "staged"
    backup = lock / "previous"
    try:
        if existing_preference(destination) != previous:
            raise InstallError("The installed filtering preference changed. Check its status before retrying.")
        staged.mkdir(mode=0o700)
        shutil.copyfile(template, staged / "SKILL.md")
        (staged / PREFERENCE).write_text(json.dumps(selected) + "\n", encoding="utf-8")
        validate_skill((staged / "SKILL.md").read_text(encoding="utf-8"))
        for filename in ("requirements.txt", "LICENSE"):
            shutil.copyfile(ROOT / filename, staged / filename)
        (staged / "scripts").mkdir()
        for filename in (COLLECTOR, BATCHES):
            shutil.copyfile(ROOT / "scripts" / filename, staged / "scripts" / filename)

        try:
            environment_builder(with_pip=True).create(staged / ".venv")
        except (OSError, subprocess.SubprocessError) as error:
            raise InstallError(f"Could not create the virtual environment. Check Python venv, ensurepip and write permissions. {error}") from error
        run_python(
            python_in(staged),
            ["-m", "pip", "--disable-pip-version-check", "install", "--no-input", "--no-cache-dir",
             "--retries", "2", "--timeout", "25", "-r", str(staged / "requirements.txt")],
            "Installation from PyPI and GitHub. Check package access, network connectivity and proxy settings if pip reports a connection error",
            timeout=900,
        )
        verify(staged)
        if destination.exists():
            destination.rename(backup)
        try:
            staged.rename(destination)
            # Launch Python directly. pip and other generated launchers can embed the staging path.
            verify(destination, destination.name)
        except BaseException:
            if destination.exists() and not staged.exists():
                destination.rename(staged)
            if backup.exists():
                backup.rename(destination)
            raise
        if backup.exists():
            shutil.rmtree(backup)
    finally:
        if not backup.exists():
            shutil.rmtree(lock)
    return destination


def uninstall(destination):
    if not destination.exists() and not destination.is_symlink():
        return
    lock = destination.parent / f".{NAME}-install"
    lock.mkdir(mode=0o700)
    try:
        existing_preference(destination)
        shutil.rmtree(destination)
    finally:
        lock.rmdir()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "install", "verify", "uninstall"])
    parser.add_argument("--agent", required=True, choices=AGENT_ROOTS)
    parser.add_argument("--template", choices=TEMPLATES)
    args = parser.parse_args()
    if args.action != "install" and args.template:
        parser.error("--template applies only to install")
    try:
        destination = destination_for(args.agent)
        if args.action == "status":
            selected = existing_preference(destination)
            status = {"installed": selected is not None, "migration_required": selected == "legacy",
                      "template": selected if selected in TEMPLATES else None, "destination": str(destination)}
            if selected not in TEMPLATES:
                status["setup_question"] = SETUP_QUESTION
            print(json.dumps(status, ensure_ascii=False))
        elif args.action == "install":
            print(f"Installed and verified {install(destination, args.template)}")
        elif args.action == "verify":
            verify(destination, destination.name)
            print(f"Verified {destination}")
        else:
            uninstall(destination)
            print(f"Uninstalled {NAME} for {args.agent}.")
    except PermissionError as error:
        print(f"Permission denied: {error}. Request access to the relevant user skills folder through your agent.", file=sys.stderr)
        return 2
    except (InstallError, OSError, UnicodeError) as error:
        print(f"Installation error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
