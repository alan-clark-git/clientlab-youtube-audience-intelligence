#!/usr/bin/env python3
"""Install or maintain the personalised user-level skill."""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAME = "youtube-audience-intelligence"
PROFILE = "audience-profile.json"
AGENT_ROOTS = {"codex": ".agents", "claude-code": ".claude"}
TOKEN = re.compile(r"\{\{\s*([A-Z][A-Z_]+)\s*\}\}")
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


def read_profile(path):
    try:
        profile = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise InstallError(f"Could not read the audience profile at {path}: {error}") from error
    if not isinstance(profile, dict) or any(
        not isinstance(value, str) or not value.strip() for value in profile.values()
    ):
        raise InstallError("The audience profile must be a JSON object with nonempty text values.")
    return {key: value.strip() for key, value in profile.items()}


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
        or TOKEN.search(content)
    ):
        raise InstallError("The skill has an invalid description or unresolved template fields.")


def render_skill(template, profile):
    fields = set(TOKEN.findall(template))
    missing, extra = fields - profile.keys(), profile.keys() - fields
    if missing or extra:
        raise InstallError(
            f"Audience profile fields do not match the template. Missing: {sorted(missing)}. "
            f"Unexpected: {sorted(extra)}."
        )
    for field in ("DESCRIPTION", "SIGNAL_LABEL", "EXCLUSION_LABEL"):
        if not profile[field].isprintable() or "<" in profile[field] or ">" in profile[field]:
            raise InstallError(f"{field} must be a single line of plain text.")
    # JSON's double-quoted string is valid YAML for the printable characters accepted above.
    content = TOKEN.sub(
        lambda token: json.dumps(profile["DESCRIPTION"], ensure_ascii=False)
        if token[1] == "DESCRIPTION" else profile[token[1]],
        template,
    )
    validate_skill(content)
    return content


def run_python(python, args, label, timeout=90):
    try:
        subprocess.run([str(python), "-X", "utf8", *args], check=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as error:
        raise InstallError(f"{label} failed. {error}") from error


def verify(skill, name=NAME):
    validate_skill((skill / "SKILL.md").read_text(encoding="utf-8"), name)
    read_profile(skill / PROFILE)
    if not (skill / "requirements.txt").is_file():
        raise InstallError("The installed dependency specification is missing.")
    python = python_in(skill)
    run_python(python, ["-m", "pip", "check"], "Dependency verification")
    scripts = skill / "scripts"
    run_python(python, [str(scripts / COLLECTOR), "--self-check"], "Collector verification")
    run_python(python, [str(scripts / BATCHES), "--help"], "Batch script verification")


def existing_profile(destination):
    if destination.is_symlink() or destination.exists() and not destination.is_dir():
        raise InstallError(f"The destination is not a regular skill directory: {destination}.")
    if not destination.exists():
        return None
    if not (destination / PROFILE).is_file():
        raise InstallError(
            f"A skill already exists at {destination} without a managed audience profile. "
            "Review or move that installation before continuing."
        )
    if (destination / PROFILE).is_symlink():
        raise InstallError(f"The installed audience profile is a symbolic link: {destination / PROFILE}.")
    return read_profile(destination / PROFILE)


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


def install(destination, profile_path=None, replace=False):
    environment_builder = check_prerequisites()
    if replace and not profile_path:
        raise InstallError("--replace-audience requires a new --profile.")
    previous = existing_profile(destination)
    if previous is None and profile_path is None:
        raise InstallError("Generate the audience profile with your agent before installing.")
    if previous is not None and profile_path and not replace:
        raise InstallError("An audience is already configured. Omit --profile to keep it, or use --replace-audience after the user requests a change.")
    profile = read_profile(profile_path) if profile_path else previous
    template = (ROOT / "templates" / "SKILL.template.md").read_text(encoding="utf-8")
    content = render_skill(template, profile)
    destination.parent.mkdir(parents=True, exist_ok=True)
    lock = destination.parent / f".{NAME}-install"
    try:
        lock.mkdir(mode=0o700)
    except FileExistsError as error:
        raise InstallError(f"An installation is active or interrupted. Inspect {lock} before retrying.") from error

    staged = lock / "staged"
    backup = lock / "previous"
    try:
        if existing_profile(destination) != previous:
            raise InstallError("The installed audience changed. Check its current status before retrying.")
        staged.mkdir(mode=0o700)
        (staged / "SKILL.md").write_text(content, encoding="utf-8")
        (staged / PROFILE).write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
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
        existing_profile(destination)
        shutil.rmtree(destination)
    finally:
        lock.rmdir()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "install", "verify", "uninstall"])
    parser.add_argument("--agent", required=True, choices=AGENT_ROOTS)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--replace-audience", action="store_true")
    args = parser.parse_args()
    if args.action != "install" and (args.profile or args.replace_audience):
        parser.error("--profile and --replace-audience apply only to install")
    try:
        destination = destination_for(args.agent)
        if args.action == "status":
            print(json.dumps({"installed": existing_profile(destination) is not None,
                              "destination": str(destination)}, ensure_ascii=False))
        elif args.action == "install":
            print(f"Installed and verified {install(destination, args.profile, args.replace_audience)}")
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
