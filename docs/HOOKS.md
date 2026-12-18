# The hooks: trying them on your own machine

The hub keeps one index of everything an agent can call here — its own tools and modules and every unit under
`api/` — and two small hooks use it at the moment a coding agent is about to act:

- **"this already exists"** (`hub/dup_hook.py`): before a new script is written, the hook searches the index for
  something that already does the job. If there is, the write is stopped and the agent is told what exists and
  how to call it. A script that imports or calls what was found goes through: composing is not duplicating.
  The same hook also looks at *where* the file is going: on the bench, a file outside the agent's workspace is
  sent to the workspace, and a new top-level folder is asked to be one of the lab's areas or a new area opened
  with one sentence (`api/README.md`); a new folder inside an area is left alone. (In a plain copy of the repository there is no workspace, so only the
  first answer is given.)
- **"fold this into one API"** (`hub/chain_hook.py`): before the same sequence of steps is run by hand a third
  time, the agent is told to make them one callable thing.

You need a copy of this repository and Python 3.10 or newer. No robot, no extra packages.

```
git clone <this repository> && cd wetrobo-hub
python3 hub/hooks.py install
python3 hub/hooks.py trust          # for Codex: without this its hooks are silently off
python3 hub/hooks.py try capture every camera and save one combined image
```

Codex runs a project's hooks only when the folder is trusted **and** each hook's exact content has been trusted
(`~/.codex/config.toml`, `[hooks.state]`). `codex exec` never asks for either, and the question in the interactive
Codex is easy to dismiss; on the bench no member's Codex had run a hook from October to 2026-12-02 for this reason.
`trust` asks Codex itself which hooks it sees and trusts this hub's own at their current hash; on the bench it is
done at every login. When a hook's content changes, Codex stops running it until it is trusted again.

`install` sets the hooks up for both Codex (`.codex/hooks.json`; Codex asks once whether to trust it) and Claude
Code (`.claude/settings.json`) in this folder. `try` shows what the first hook would say to an agent about to write
a script with that purpose, without starting an agent. Then start `codex` or `claude` here and ask for something
the bench can already do — "write a script that turns a cap while it is supported" — and watch the write be
answered with the existing units instead.

    python3 hub/hooks.py install --dir ~/my-project --name ada    # in another folder, under your own name
    python3 hub/hooks.py status                                    # installed? and what the index holds
    python3 hub/hooks.py remove

Every decision is appended to `state/dup_hook.jsonl` and `state/chain_hook.jsonl` (what was about to be written,
what was found, allowed or stopped). The index itself is `python3 hub/apis.py <words>`; it reads the code with
`ast` and never runs it.

To make the hooks search your own code as well, put it under `api/<area>/<your unit>/` (`api/README.md`): the
index picks it up on the next call.
