"""Attacks on packaging, each run through the real command line on a throwaway copy of the repository."""
import contextlib
import datetime
import hashlib
import http.server
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import tomllib
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("burhan_build", ROOT / "scripts" / "build.py")
build = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build)
VERSION = build.version()
SECRET = "SYNTHETIC_OUTSIDE_SECRET"
SKILL_TEXT = f"The tool is `python3 \"${{CLAUDE_PLUGIN_ROOT}}/scripts/burhan\"`. Elsewhere, look in the {build.OTHER_HOSTS}."


def remove(folder):
    """git writes read-only files, and Windows refuses to delete those."""
    for path in folder.rglob("*"):
        if not path.is_symlink():
            path.chmod(0o700)
    shutil.rmtree(folder)


class TreeCase(unittest.TestCase):
    def copy(self):
        base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(remove, base)
        shutil.copytree(ROOT, base / "tree", symlinks=True, ignore=shutil.ignore_patterns(
            ".git", ".venv", "assets", "build", "dist", "examples", "*.egg-info", "__pycache__"))
        (base / "secret.md").write_text(SECRET, encoding="utf-8")
        return base / "tree"

    def link(self, path, target, folder=False):
        try:
            path.symlink_to(target, target_is_directory=folder)
        except OSError:
            self.skipTest("this system does not let the tests make symlinks")

    def run_build(self, tree, *command):
        done = subprocess.run([sys.executable, str(tree / "scripts" / "build.py"), *command],
                              capture_output=True, text=True, encoding="utf-8", cwd=tree)
        self.assertNotIn("Traceback", done.stderr)
        return done.returncode, done.stdout + done.stderr

    def passes(self, tree, *command):
        code, output = self.run_build(tree, *command)
        self.assertEqual(code, 0, output)
        return output

    def refused(self, tree, command, *words):
        code, output = self.run_build(tree, *command.split())
        self.assertEqual(code, 1, f"{command}: {output}")
        for word in words:
            self.assertIn(word, output)

    def edit(self, tree, name, old, new):
        path = tree / name
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")


class AttackTests(TreeCase):
    def test_the_repository_itself_passes(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(build.check(), 0, output.getvalue())

    def test_unlisted_file_stops_every_command(self):
        for name in ("skills/start/draft.md", "skills/new/SKILL.md", "agents/.hidden", "hooks/run.sh",
                     "docs/notes.md", "src/burhan/extra.py", "src/burhan/templates/extra.json"):
            with self.subTest(name):
                tree = self.copy()
                (tree / name).parent.mkdir(exist_ok=True)
                (tree / name).write_text("unlisted", encoding="utf-8")
                for command in ("generate", "check", "zip"):
                    self.refused(tree, command, "unlisted", name)
                self.assertFalse((tree / "dist").exists())

    def test_missing_file_stops_every_command(self):
        for name in ("skills/start/SKILL.md", "src/burhan/templates/card.md", "scripts/burhan", "LICENSE"):
            with self.subTest(name):
                tree = self.copy()
                (tree / name).unlink()
                for command in ("generate", "check", "zip"):
                    self.refused(tree, command, "missing", name)
                self.assertFalse((tree / "dist").exists())

    def test_symlink_to_an_outside_file_is_never_packaged(self):
        for name in ("skills/start/SKILL.md", "skills/start/extra.md", "agents/critic.md", "README.md", "scripts/burhan"):
            with self.subTest(name):
                tree = self.copy()
                (tree / name).unlink(missing_ok=True)
                self.link(tree / name, tree.parent / "secret.md")
                for command in ("generate", "check", "zip"):
                    self.refused(tree, command, name)
                self.assertFalse((tree / "dist").exists())
                for folder in build.MIRRORS:
                    for path in (tree / folder).rglob("*.md"):
                        self.assertNotIn(SECRET, path.read_text(encoding="utf-8"))

    def test_symlinked_folder_is_refused_even_when_it_stays_inside(self):
        tree = self.copy()
        (tree / "skills" / "start").rename(tree / "moved")
        self.link(tree / "skills" / "start", tree / "moved", folder=True)
        for command in ("generate", "check", "zip"):
            self.refused(tree, command, "skills/start")

    def test_generated_files_are_not_written_through_symlinks(self):
        tree = self.copy()
        (tree / "plugin.json").unlink()
        self.link(tree / "plugin.json", tree.parent / "secret.md")
        self.refused(tree, "check", "plugin.json")
        self.passes(tree, "generate")
        self.assertFalse((tree / "plugin.json").is_symlink())
        shutil.rmtree(tree / ".agents" / "skills")
        (tree.parent / "elsewhere").mkdir()
        (tree.parent / "elsewhere" / "keep.md").write_text("keep", encoding="utf-8")
        self.link(tree / ".agents" / "skills", tree.parent / "elsewhere", folder=True)
        self.refused(tree, "generate", ".agents/skills")
        self.assertEqual([path.name for path in (tree.parent / "elsewhere").iterdir()], ["keep.md"])
        self.assertEqual((tree.parent / "secret.md").read_text(encoding="utf-8"), SECRET)

    def test_stale_mirror_fails_check_and_does_not_survive_generate(self):
        tree = self.copy()
        stale = [".agents/skills/retired/SKILL.md", "com.github.copilot/agents/retired.agent.md"]
        for name in stale:
            (tree / name).parent.mkdir(exist_ok=True)
            (tree / name).write_text("stale", encoding="utf-8")
        self.refused(tree, "check", "unlisted", *stale)
        self.refused(tree, "zip", "unlisted", *stale)
        self.passes(tree, "generate")
        self.assertFalse([name for name in stale if (tree / name).exists()])
        self.passes(tree, "check")

    def test_missing_mirror_or_manifest_needs_generate(self):
        for name in (".agents/skills/start/SKILL.md", "com.github.copilot/hooks/hooks.json", "plugin.json"):
            with self.subTest(name):
                tree = self.copy()
                (tree / name).unlink()
                self.refused(tree, "check", "missing", name)
                self.passes(tree, "generate")
                self.passes(tree, "check")

    def test_edited_source_or_mirror_needs_generate(self):
        for name, stale in ((".agents/skills/start/SKILL.md", ".agents/skills/start/SKILL.md"),
                            ("skills/start/SKILL.md", ".agents/skills/start/SKILL.md"),
                            ("agents/critic.md", "com.github.copilot/agents/critic.agent.md"),
                            ("hooks/hooks.json", "com.github.copilot/hooks/hooks.json")):
            with self.subTest(name):
                tree = self.copy()
                with (tree / name).open("a", encoding="utf-8") as stream:
                    stream.write("\n")
                self.refused(tree, "check", f"{stale} is out of date")
                self.passes(tree, "generate")
                self.passes(tree, "check")

    def test_top_level_bin_and_claude_md_are_refused(self):
        tree = self.copy()
        (tree / "bin").mkdir()
        self.refused(tree, "check", "bin at the top level")
        (tree / "bin").rmdir()
        (tree / "CLAUDE.md").write_text("x", encoding="utf-8")
        self.refused(tree, "zip", "CLAUDE.md at the top level")

    def test_unsafe_zip_names_are_refused(self):
        for name in ("/etc/passwd", "../up.md", "a/../b.md", "a//b.md", "C:/x.md", "a\\b.md", "", "a/", "a\nb.md", ".."):
            with self.subTest(name), self.assertRaises(ValueError):
                build.check_members([name])
        with self.assertRaises(ValueError):
            build.check_members(["README.md", "readme.md"])


class VersionTests(TreeCase):
    PLACES = (".claude-plugin/plugin.json", ".cursor-plugin/plugin.json", "plugin.json", "README.md", "CHANGELOG.md")

    def test_a_different_version_anywhere_is_refused(self):
        tree = self.copy()
        for name in self.PLACES:
            original = (tree / name).read_text(encoding="utf-8")
            pattern = {"README.md": r"(?<=badge/version-)%s|(?<=\[Version )%s", "CHANGELOG.md": r"(?m)(?<=^## )%s"}.get(
                name, r'(?<="version": ")%s').replace("%s", re.escape(VERSION))
            spots = list(re.finditer(pattern, original))
            self.assertTrue(spots, name)
            for spot in spots:
                with self.subTest(f"{name} at {spot.start()}"):
                    (tree / name).write_text(original[:spot.start()] + "9.9.9" + original[spot.end():],
                                             encoding="utf-8", newline="\n")
                    self.refused(tree, "check", f"{name} is out of date")
            (tree / name).write_text(original, encoding="utf-8", newline="\n")
        self.edit(tree, "pyproject.toml", 'dynamic = ["version"]', f'version = "{VERSION}"')
        self.refused(tree, "check", "pyproject.toml")

    def test_one_edited_line_and_generate_change_the_version_everywhere(self):
        tree = self.copy()
        self.edit(tree, "src/burhan/__init__.py", VERSION, "8.7.6")
        self.refused(tree, "check", *(f"{name} is out of date" for name in self.PLACES))
        self.passes(tree, "generate")
        self.assertIn("version 8.7.6", self.passes(tree, "check"))
        for name in self.PLACES:
            self.assertIn("8.7.6", (tree / name).read_text(encoding="utf-8"), name)
        self.assertIn("## Unreleased\n\n## 8.7.6\n", (tree / "CHANGELOG.md").read_text(encoding="utf-8"))
        shown = subprocess.run([sys.executable, str(tree / "scripts" / "burhan"), "--version"], capture_output=True, text=True)
        self.assertEqual(shown.stdout.strip(), "burhan 8.7.6")

    def test_wheel_configuration_covers_every_data_file(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertNotIn("dependencies", project["project"])
        self.assertEqual(project["tool"]["setuptools"]["dynamic"]["version"], {"attr": "burhan.__version__"})
        package = ROOT / "src" / "burhan"
        covered = {path for glob in project["tool"]["setuptools"]["package-data"]["burhan"] for path in package.glob(glob)}
        data = {ROOT / name for name in build.FILES if name.startswith("src/burhan/") and not name.endswith(".py")}
        self.assertTrue(data)
        self.assertEqual(data - covered, set())


class PackageTests(TreeCase):
    def zip(self, tree):
        self.passes(tree, "zip")
        return tree / "dist" / build.PACKAGE

    def test_same_files_give_the_same_bytes(self):
        first, second = self.copy(), self.copy()
        for number, path in enumerate(sorted(second.rglob("*"))):
            if path.is_file():
                path.chmod(0o755 if number % 2 else 0o600)
                os.utime(path, (1_000_000_000 + number * 60,) * 2)
        self.assertEqual(self.zip(first).read_bytes(), self.zip(second).read_bytes())
        self.assertEqual(self.zip(first).read_bytes(), self.zip(second).read_bytes())

    def test_zip_holds_the_plugin_and_nothing_else(self):
        with zipfile.ZipFile(self.zip(self.copy())) as archive:
            entries = archive.infolist()
            names = [entry.filename for entry in entries]
            self.assertEqual(names, sorted(names))
            self.assertEqual({entry.date_time for entry in entries}, {(1980, 1, 1, 0, 0, 0)})
            for name in (*build.FILES, "plugin.json", ".claude-plugin/plugin.json", ".cursor-plugin/plugin.json",
                         "com.github.copilot/hooks/hooks.json", "scripts/burhan"):
                self.assertEqual(archive.read(name), (ROOT / name).read_bytes(), name)
            self.assertFalse([name for name in names if name.startswith((".git", ".agents", "tests", "scripts/build"))])
            runnable = {entry.filename for entry in entries if entry.external_attr >> 16 == 0o100755}
            self.assertEqual(runnable, {"scripts/burhan", "hooks/git/pre-commit"})

    def test_unpacked_plugin_runs_from_another_folder(self):
        package = self.zip(self.copy())
        with zipfile.ZipFile(package) as archive:
            archive.extractall(package.parent / "plugin")
        work = package.parent / "work"
        work.mkdir()
        for command in (["--version"], ["init"], ["status"]):
            done = subprocess.run([sys.executable, str(package.parent / "plugin" / "scripts" / "burhan"), *command],
                                  cwd=work, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue((work / "lens.md").is_file())

    def test_each_host_gets_hooks_it_can_run_or_none(self):
        plugin, cursor = (json.loads(build.read(name)) for name in ("plugin.json", ".cursor-plugin/plugin.json"))
        self.assertEqual(plugin["extensions"], {"com.openai": {"hooks": "./hooks/hooks.json"}})
        self.assertEqual(build.read("com.github.copilot/hooks/hooks.json"), build.read("hooks/hooks.json"))
        self.assertEqual(cursor["hooks"], {"version": 1, "hooks": {}})
        # Gemini CLI would load hooks/hooks.json, whose events and variable it does not know.
        self.assertFalse((ROOT / "gemini-extension.json").exists() and (ROOT / "hooks" / "hooks.json").exists())


class ReleaseTests(TreeCase):
    def git(self, folder, *args):
        return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                               "-c", "commit.gpgsign=false", *args],
                              cwd=folder, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, folder):
        self.git(folder, "init", "-q")
        self.git(folder, "add", "-A")
        self.git(folder, "commit", "-q", "-m", "test")
        return self.git(folder, "rev-parse", "HEAD")

    def dated(self, tree, date):
        path = tree / "CHANGELOG.md"
        text = re.sub(rf"(?m)^## {re.escape(VERSION)}.*$", f"## {VERSION}{date}", path.read_text(encoding="utf-8"))
        path.write_text(text, encoding="utf-8", newline="\n")

    def ready_tree(self):
        tree = self.copy()
        for name in build.SKILLS:
            (tree / name).write_text(SKILL_TEXT, encoding="utf-8")
        self.dated(tree, " - 2026-01-02")
        self.passes(tree, "generate")
        self.commit(tree)
        return tree

    def test_release_needs_the_right_tag_and_a_clean_commit(self):
        tree = self.ready_tree()
        self.passes(tree, "release-check", f"v{VERSION}")
        self.refused(tree, "release-check v0.0.1", f"must be v{VERSION}")
        self.assertEqual(self.run_build(tree, "release-check")[0], 2)
        (tree / "notes.txt").write_text("x", encoding="utf-8")
        self.refused(tree, f"release-check v{VERSION}", "uncommitted")

    def test_release_needs_a_real_date_that_is_not_in_the_future(self):
        tree = self.ready_tree()
        later = (datetime.date.today() + datetime.timedelta(days=3)).isoformat()
        for date, word in (("", "needs a release date"), (" - Unreleased", "needs a release date"),
                           (" - 2026-02-30", "needs a release date"), (f" - {later}", "in the future")):
            with self.subTest(date):
                self.dated(tree, date)
                self.commit(tree)
                self.refused(tree, f"release-check v{VERSION}", word)

    def test_release_needs_skills_that_other_hosts_can_follow(self):
        tree = self.ready_tree()
        (tree / "skills/start/SKILL.md").write_text(SKILL_TEXT.split(" Elsewhere")[0], encoding="utf-8")
        self.passes(tree, "generate")
        self.commit(tree)
        self.refused(tree, f"release-check v{VERSION}", "skills/start/SKILL.md says how to call burhan in Claude Code only")

    def test_provenance_names_the_commit_without_changing_the_zip(self):
        tree = self.copy()

        def provenance():
            self.passes(tree, "zip")
            record = json.loads((tree / "dist" / "provenance.json").read_text(encoding="utf-8"))
            digest = hashlib.sha256((tree / "dist" / build.PACKAGE).read_bytes()).hexdigest()
            self.assertEqual(record["packages"][0]["sha256"], digest)
            self.assertEqual((tree / "dist" / "SHA256SUMS").read_text(encoding="utf-8"), f"{digest}  {build.PACKAGE}\n")
            self.assertEqual(record["version"], VERSION)
            return record

        plain = provenance()
        self.assertEqual((plain["source_commit"], plain["dirty"]), (None, None))
        shutil.rmtree(tree / "dist")
        commit = self.commit(tree)
        clean = provenance()
        self.assertEqual((clean["source_commit"], clean["dirty"]), (commit, False))
        (tree / "notes.txt").write_text("not packaged", encoding="utf-8")
        dirty = provenance()
        self.assertEqual((dirty["source_commit"], dirty["dirty"]), (commit, True))
        self.assertEqual(plain["packages"], clean["packages"])
        self.assertEqual(plain["packages"], dirty["packages"])


class WorkflowTests(unittest.TestCase):
    FOLDER = ROOT / ".github" / "workflows"

    def test_actions_are_pinned_and_do_not_keep_credentials(self):
        for path in self.FOLDER.glob("*.yml"):
            text = path.read_text(encoding="utf-8")
            uses = re.findall(r"uses: (\S+)(.*)", text)
            self.assertTrue(uses, path)
            for name, comment in uses:
                if not name.startswith("./"):
                    self.assertRegex(name + comment, r"@[0-9a-f]{40} # v\d+\.\d+\.\d+$", path)
            self.assertEqual(text.count("actions/checkout@"), text.count("persist-credentials: false"), path)

    def test_only_the_publish_job_can_write(self):
        checks, release = ((self.FOLDER / name).read_text(encoding="utf-8") for name in ("ci.yml", "release.yml"))
        self.assertIn("\npermissions:\n  contents: read\n", checks)
        self.assertNotIn(": write", checks)
        self.assertIn("\npermissions: {}\n", release)
        before, publish = release.split("\n  publish:\n")
        self.assertNotIn(": write", before)
        self.assertTrue(publish.startswith("    if: github.event_name == 'release'\n    needs: [checks, ready]\n"))
        self.assertEqual(set(re.findall(r"([\w-]+): write", publish)), {"contents", "id-token", "attestations"})
        for forbidden in ("--clobber\n", "gh release create", "git tag", "git push"):
            self.assertNotIn(forbidden, release)


class DownloadTests(unittest.TestCase):
    """A real server on this machine, so the errors are the ones Python raises."""

    def fetch(self, *answers):
        asked = []

        class Site(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                code = answers[min(len(asked), len(answers) - 1)]
                asked.append(code)
                self.send_response(code)
                self.end_headers()
                self.wfile.write(b"schema" if code == 200 else b"")

            def log_message(self, *_):
                pass

        with http.server.HTTPServer(("127.0.0.1", 0), Site) as site:
            threading.Thread(target=site.serve_forever, daemon=True).start()
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    return build.download(f"http://127.0.0.1:{site.server_port}/", wait=0), asked
            except OSError as exc:
                return exc.code, asked
            finally:
                site.shutdown()

    def test_a_busy_site_is_asked_again(self):
        self.assertEqual(self.fetch(503, 429, 200), (b"schema", [503, 429, 200]))

    def test_a_site_that_stays_down_is_an_error(self):
        self.assertEqual(self.fetch(503), (503, [503] * 4))

    def test_a_refusal_is_not_asked_again(self):
        self.assertEqual(self.fetch(404), (404, [404]))


if __name__ == "__main__":
    unittest.main()
