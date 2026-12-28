# Security policy

BurhanKit gives instructions to AI agents, runs commands you hand to it, and installs hooks in some
agent hosts. A change to any of these can affect everyone who installs the kit.

## Report privately

Open the repository's **Security** tab on GitHub and choose **Report a vulnerability**. If that
button is missing, open a public issue that only asks for a private contact, with no details.
Please do this for:

- text in a skill, agent prompt, template or rules file that would make an agent leak data, run
  unrelated commands or ignore the person it works for;
- a way to make `burhan` run something other than the command it was given, or read or write files
  outside the run folder;
- a build script, workflow or package that could run untrusted code, expose credentials or carry
  files it should not.

## Report publicly

A wrong check, a missed bypass of a rule, or a normal bug can go in a public issue. If you are not
sure, report it privately.

## What the kit does and does not protect

- The hooks and checks catch accidents. They are not a sandbox. An agent that can run shell
  commands can get around them and can rewrite the files of a run.
- Recorded hashes show that a file changed. They do not stop the change, and they do not say who
  made it.
- `burhan dry` and `burhan eval` run the command you give them with your own permissions. Read a
  run's scripts before you run them, above all in a run folder that came from someone else.
- The kit needs no account and no network, and it sends nothing anywhere.

## How packages are built

`scripts/build.py zip` packs a fixed list of files into one ZIP. The build stops if a packaged
folder holds a file that is not on the list or lacks one that is, if a packaged file is a symlink,
or if a manifest or copied file does not match its source. The ZIP holds no times or machine
details, so the same files give the same bytes. The checks build it twice and compare.

`SHA256SUMS` holds the hash of the ZIP. `provenance.json` holds the version, the source commit and
whether the checkout had uncommitted changes. A hash shows whether a file changed after the list
was made. It does not show who made the file.

Release v0.1.0 has no attached files. For later releases, the release workflow is set up to attach
these three files and to record a GitHub build attestation, which you can check with
`gh attestation verify burhan-plugin.zip --repo CodeWithJuber/burhankit`. This has not run for a
real release yet.

## Supported versions

Fixes go to the `main` branch and to the newest version only.
