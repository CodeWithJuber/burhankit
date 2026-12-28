"""Runs pinned to one schema, so a test keeps its meaning whatever `burhan init` writes by default."""
import json

from helpers import RunCase


class NewRun(RunCase):
    """A schema 2 run: sealed data goes to the vault and the stricter checks are errors."""
    schema = 2

    def b(self, *args, **kw):
        r = super().b(*args, **kw)
        if args[0] == "init" and r.returncode == 0:
            self.edit_state(schema=self.schema)
        return r

    def edit_state(self, **changes):
        p = self.dir / ".burhan" / "state.json"
        state = json.loads(p.read_text())
        state.update(changes)
        p.write_text(json.dumps(state))

    def run_object(self):
        from burhan.core import Run
        return Run(self.dir)


class OldRun(NewRun):
    """A run started before schema 2: sealed data stays in place."""
    schema = 1
