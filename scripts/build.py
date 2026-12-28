#!/usr/bin/env python3
"""Generate and check the BurhanKit packages.

    python3 scripts/build.py generate            # write the version, manifests and mirrors from their sources
    python3 scripts/build.py check               # offline checks; run them before a commit
    python3 scripts/build.py zip                 # build the plugin ZIP, SHA256SUMS and provenance.json in dist/
    python3 scripts/build.py schema              # validate the manifests against their official schemas
    python3 scripts/build.py release-check TAG   # is this commit ready to be released as TAG?

The version is the one line in src/burhan/__init__.py. Edit it, then run generate.
Only the schema command needs the network and the jsonschema package.
"""

import datetime
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO_URL = "https://github.com/CodeWithJuber/burhankit"
PACKAGE = "burhan-plugin.zip"

# Every hand-written file of the plugin. A file these folders hold that is not listed stops the build.
FOLDERS = ("agents", "docs", "hooks", "skills", "src/burhan")
FILES = """
    agents/critic.md
    agents/generator.md
    agents/lens-reader.md
    agents/librarian.md
    agents/verifier.md
    docs/algorithm.md
    docs/cli.md
    docs/evidence-v1.md
    docs/failure-classes.md
    docs/integrations.md
    docs/lens.md
    docs/lessons.md
    docs/research-types.md
    docs/rules.md
    hooks/git/pre-commit
    hooks/hooks.json
    skills/claim/SKILL.md
    skills/gate/SKILL.md
    skills/research/SKILL.md
    skills/start/SKILL.md
    skills/status/SKILL.md
    skills/test/SKILL.md
    skills/verify/SKILL.md
    src/burhan/__init__.py
    src/burhan/__main__.py
    src/burhan/checkpoint.py
    src/burhan/cli.py
    src/burhan/contract.py
    src/burhan/core.py
    src/burhan/gates.py
    src/burhan/graph.py
    src/burhan/guard.py
    src/burhan/hooks.py
    src/burhan/integrity.py
    src/burhan/ledger.py
    src/burhan/lens.py
    src/burhan/quran.py
    src/burhan/recurse.py
    src/burhan/review.py
    src/burhan/sealed.py
    src/burhan/stats.py
    src/burhan/status.py
    src/burhan/templates/AGENTS.md
    src/burhan/templates/card.md
    src/burhan/templates/claim.md
    src/burhan/templates/lens_quranic.md
    src/burhan/templates/novelty.md
""".split()
ROOT_FILES = ("CHANGELOG.md", "LICENSE", "README.md", "SECURITY.md", "scripts/burhan")
MIRRORS = (".agents/skills", "com.github.copilot")

VERSION_FILE = "src/burhan/__init__.py"
CLAUDE = ".claude-plugin/plugin.json"       # the hand-written metadata; every other manifest repeats it
HOOKS = "hooks/hooks.json"
SKILLS = [name for name in FILES if name.startswith("skills/")]
AGENTS = [name for name in FILES if name.startswith("agents/")]

# The official schemas, pinned by commit and content.
AGENT_PLUGIN_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
SCHEMAS = {
    "plugin.json": ("https://raw.githubusercontent.com/agentplugins/agent-plugins-spec/"
                    "3d00b03add3144cf21697ece5b233cb2af41d886/schemas/1.0.0/plugin.schema.json",
                    "0a4aad95ce337878ad38802ebf0daa3fde76abe3f65400c86bcbb1ec0b3ab883"),
    ".cursor-plugin/plugin.json": ("https://raw.githubusercontent.com/cursor/plugins/"
                                   "3f7f415a493a0d5d42c8a178469f0146e8e7f6a1/schemas/plugin.schema.json",
                                   "31db124b1c7e43c22abb13ebf7e7c74556482e480fd492b80638d815c85b96b1"),
}
BADGE = re.compile(r"\[!\[Version [\d.]+\]\(https://img\.shields\.io/badge/version-[\d.]+-teal\.svg\)\]")
# Only Claude Code fills in ${CLAUDE_PLUGIN_ROOT} in a skill. This phrase tells every other host where to look.
OTHER_HOSTS = "nearest folder above this file that holds `scripts/burhan`"


def plain_file(name):
    """ROOT is resolved, so any difference means a symlink or an escape on the way."""
    path = ROOT / name
    if os.path.realpath(path) != str(path):
        raise ValueError(f"symlink or path outside the repository refused: {name}")
    if not path.is_file():
        raise ValueError(f"missing or not a regular file: {name}")
    return path


def read(name):
    return plain_file(name).read_text(encoding="utf-8")


def exact_folder(folder, expected):
    """Refuse a folder that lacks a listed file or holds anything else."""
    found = {path.relative_to(ROOT) for path in (ROOT / folder).rglob("*") if path.is_symlink() or not path.is_dir()}
    found = {path.as_posix() for path in found if "__pycache__" not in path.parts}
    expected = {name for name in expected if name.startswith(folder + "/")}
    problems = [f"{label} {', '.join(sorted(names))}" for label, names in
                (("unlisted", found - expected), ("missing", expected - found)) if names]
    if problems:
        raise ValueError(f"{folder} does not match its file list in scripts/build.py: {'; '.join(problems)}")


def check_sources():
    for folder in FOLDERS:
        exact_folder(folder, FILES)
    for name in (*FILES, *ROOT_FILES):
        plain_file(name)


def version():
    found = re.findall(r'^__version__ = "(\d+\.\d+\.\d+)"$', read(VERSION_FILE), flags=re.M)
    if len(found) != 1:
        raise ValueError(f'{VERSION_FILE} needs one line like __version__ = "1.2.3"')
    return found[0]


def manifests():
    claude = {**json.loads(read(CLAUDE)), "version": version()}
    shared = {key: claude[key] for key in ("name", "version", "description", "author", "homepage",
                                           "repository", "license", "keywords")}
    author = {"name": claude["author"]["name"]}
    return {
        CLAUDE: claude,
        # Copilot CLI and Codex read this marketplace file too.
        ".claude-plugin/marketplace.json": {
            "name": "burhankit",
            "description": claude["description"],
            "owner": claude["author"],
            "plugins": [{"name": claude["name"], "source": "./", "description": claude["description"]}],
        },
        # With this file present, Codex loads the hooks only if they are named here, and Copilot CLI
        # takes hooks and agents only from com.github.copilot/.
        "plugin.json": {"$schema": AGENT_PLUGIN_SCHEMA, **shared,
                        "extensions": {"com.openai": {"hooks": f"./{HOOKS}"}}},
        # The empty hooks keep Cursor from loading Claude Code's hook file, whose commands
        # need a variable that Cursor does not document for hooks.
        ".cursor-plugin/plugin.json": {**shared, "displayName": claude["displayName"], "author": author,
                                       "hooks": {"version": 1, "hooks": {}}},
    }


def mirrors():
    """Copies for hosts that look in one fixed place."""
    copies = {f".agents/{name}": name for name in SKILLS}
    copies["com.github.copilot/hooks/hooks.json"] = HOOKS
    copies |= {f"com.github.copilot/{name.removesuffix('.md')}.agent.md": name for name in AGENTS}
    return {copy: read(source) for copy, source in copies.items()}


def readme(text):
    now = version()
    text, count = BADGE.subn(f"[![Version {now}](https://img.shields.io/badge/version-{now}-teal.svg)]", text)
    if count != 1:
        raise ValueError("README.md needs exactly one version badge")
    return text


def changelog_heading(text):
    return re.search(rf"^## {re.escape(version())}(?: - (\S+))?$", text, flags=re.M)


def changelog(text):
    """What stood under Unreleased belongs to the new version."""
    if changelog_heading(text):
        return text
    text, count = re.subn(r"^## Unreleased$", f"## Unreleased\n\n## {version()}", text, count=1, flags=re.M)
    if not count:
        raise ValueError(f"CHANGELOG.md needs a heading '## Unreleased' or '## {version()}'")
    return text


def generated():
    outputs = {name: json.dumps(data, indent=2, ensure_ascii=False) + "\n" for name, data in manifests().items()}
    outputs["README.md"] = readme(read("README.md"))
    outputs["CHANGELOG.md"] = changelog(read("CHANGELOG.md"))
    return outputs | mirrors()


def write(path, data):
    """Swap in the whole file. An existing symlink is replaced, never followed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.path.realpath(path.parent) != str(path.parent):
        raise ValueError(f"symlink refused: {path.parent.relative_to(ROOT)}")
    staged = path.with_name(path.name + ".tmp")
    staged.unlink(missing_ok=True)
    with staged.open("xb") as stream:
        stream.write(data)
    os.replace(staged, path)


def generate():
    """The mirror folders are rebuilt from nothing, so no old file is left over."""
    check_sources()
    outputs = generated()
    for folder in MIRRORS:
        if os.path.realpath(ROOT / folder) != str(ROOT / folder):
            raise ValueError(f"symlink refused: {folder}")
        shutil.rmtree(ROOT / folder, ignore_errors=True)
    for name, text in outputs.items():
        write(ROOT / name, text.encode())
    print(f"Wrote version {version()} to {len(outputs)} generated files")
    return 0


def check():
    errors = []

    def attempt(step, *args):
        try:
            return step(*args)
        except (OSError, ValueError, KeyError) as exc:
            errors.append(f"{exc}")

    attempt(check_sources)
    outputs = attempt(generated) or {}
    for name, text in outputs.items():
        if os.path.lexists(ROOT / name) and attempt(read, name) not in (text, None):
            errors.append(f"{name} is out of date: run python3 scripts/build.py generate")
    if outputs:
        for folder in MIRRORS:
            attempt(exact_folder, folder, outputs)
        attempt(package_files)
    for name in ("bin", "CLAUDE.md"):
        if os.path.lexists(ROOT / name):
            errors.append(f"{name} at the top level breaks plugin loading in some hosts: remove it")
    project = tomllib.loads(read("pyproject.toml"))["project"]
    if "version" not in project.get("dynamic", []):
        errors.append(f"pyproject.toml must take its version from {VERSION_FILE}")
    if errors:
        print("Checks failed:")
        for error in errors:
            print(f"  - {error}")
        return 1
    print(f"All offline checks passed: version {version()}, {len(FILES)} listed files, {len(outputs)} generated files")
    return 0


def package_files():
    copilot = [name for name in mirrors() if name.startswith("com.github.copilot/")]
    names = sorted({*FILES, *ROOT_FILES, *manifests(), *copilot})
    return {name: plain_file(name).read_bytes() for name in names}


def check_members(names):
    for name in names:
        if not re.fullmatch(r"[\w.-]+(/[\w.-]+)*", name, flags=re.A) or {".", ".."} & set(name.split("/")):
            raise ValueError(f"unsafe ZIP member: {name!r}")
    if len({name.casefold() for name in names}) != len(names):
        raise ValueError("ZIP members collide")


def zip_bytes(members):
    """Pack {name: content} so the bytes depend on nothing else.

    Entries are stored because deflate output differs between zlib builds. A script is known by its
    first line, because file modes differ between checkouts.
    """
    check_members(members)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for name in sorted(members):
            entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | (0o755 if members[name].startswith(b"#!") else 0o644)) << 16
            archive.writestr(entry, members[name])
    return buffer.getvalue()


def git_state():
    """Commit and dirty flag of this checkout. Unknown outside a git checkout of this folder."""
    def git(*args):
        return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True, text=True).stdout.strip()
    try:
        if Path(git("rev-parse", "--show-toplevel")).resolve() != ROOT:
            return None, None
        return git("rev-parse", "HEAD"), bool(git("status", "--porcelain", "--untracked-files=normal"))
    except (OSError, subprocess.CalledProcessError):
        return None, None


def build_zip():
    if check():
        return 1
    data = zip_bytes(package_files())
    digest = hashlib.sha256(data).hexdigest()
    commit, dirty = git_state()
    # Kept beside the ZIP: inside it, the commit would make the bytes depend on the checkout.
    provenance = {
        "name": "burhankit",
        "version": version(),
        "source_repository": REPO_URL,
        "source_commit": commit,
        "dirty": dirty,
        "manifest_schema": AGENT_PLUGIN_SCHEMA,
        "packages": [{"file": PACKAGE, "sha256": digest, "size": len(data)}],
    }
    write(ROOT / "dist" / PACKAGE, data)
    write(ROOT / "dist" / "SHA256SUMS", f"{digest}  {PACKAGE}\n".encode())
    write(ROOT / "dist" / "provenance.json", (json.dumps(provenance, indent=2) + "\n").encode())
    print(f"Wrote dist/{PACKAGE} ({len(data)} bytes), dist/SHA256SUMS and dist/provenance.json")
    return 0


def date_problem():
    heading = changelog_heading(read("CHANGELOG.md"))
    date = heading[1] if heading else None
    try:
        # One day of slack, because the date may be written in a time zone ahead of this machine.
        if datetime.date.fromisoformat(date or "") <= datetime.date.today() + datetime.timedelta(days=1):
            return []
        return [f"CHANGELOG.md dates {version()} in the future: {date}"]
    except ValueError:
        return [f"CHANGELOG.md needs a release date: ## {version()} - YYYY-MM-DD"]


def release_check(tag):
    if check():
        return 1
    commit, dirty = git_state()
    problems = date_problem()
    if tag != f"v{version()}":
        problems.append(f"the tag must be v{version()}, not {tag}")
    if commit is None or dirty:
        problems.append("the source is not a git checkout, or it has uncommitted changes")
    for name in SKILLS:
        if "${CLAUDE_PLUGIN_ROOT}" in read(name) and OTHER_HOSTS not in " ".join(read(name).split()):
            problems.append(f"{name} says how to call burhan in Claude Code only; name the {OTHER_HOSTS}")
    if problems:
        print(f"Not ready to release {tag}:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print(f"Ready to release {tag} from {commit}")
    return 0


def download(url, tries=4, wait=5):
    """The bytes at a web address. A site that is busy or down for a moment gets more tries; a refusal does not."""
    import time
    from urllib.error import HTTPError
    from urllib.request import urlopen
    for left in reversed(range(tries)):
        try:
            with urlopen(url, timeout=30) as response:
                return response.read()
        except OSError as exc:      # HTTPError and a lost connection are both of this kind
            refused = isinstance(exc, HTTPError) and exc.code not in (429, 500, 502, 503, 504)
            if refused or not left:
                raise
            print(f"{url} did not answer ({exc}). Trying again in {wait} seconds.")
            time.sleep(wait)
            wait *= 3


def schema():
    try:
        import jsonschema
    except ImportError:
        print("The schema command requires jsonschema; offline checks do not.")
        return 2
    for name, (source, digest) in SCHEMAS.items():
        try:
            content = download(source)
            if hashlib.sha256(content).hexdigest() != digest:
                raise ValueError("the downloaded schema does not match its recorded hash")
            specification = json.loads(content)
            validator_class = jsonschema.validators.validator_for(specification)
            validator_class.check_schema(specification)
            validator_class(specification).validate(json.loads(read(name)))
        except Exception as exc:
            print(f"{name}: official schema validation failed: {exc}")
            return 1
        print(f"{name}: official schema validation passed")
    return 0


def main():
    commands = {"check": check, "generate": generate, "zip": build_zip, "schema": schema}
    release = len(sys.argv) == 3 and sys.argv[1] == "release-check"
    if not release and (len(sys.argv) != 2 or sys.argv[1] not in commands):
        print(__doc__)
        return 2
    try:
        return release_check(sys.argv[2]) if release else commands[sys.argv[1]]()
    except (OSError, ValueError) as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
