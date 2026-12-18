# Writing a paper with the bench

These are options, not rules: write the way that suits you and your co-authors. Two things are fixed, because
other people depend on them:

- **api/ holds what the robot can do, not papers.** A paper's text, figures, figure scripts and extracted
  numbers live in your `~/papers/<name>/`. The hub never takes paper material from a workspace into api/ (folders
  named paper, manuscript, thesis ...; LaTeX, BibTeX, Word and slide files), and no area can be named for a paper.
- **The hub's own posts to the lab's Slack channel leave out lines about papers** (what you post yourself is
  up to you).

## Start

Tell your agent you are writing a paper (or a thesis, or a talk). It proposes a name and makes the folder for you
(the hub tool `start_paper`), then asks where you want to write the text. To do it by hand:

```
python3 /home/user/src/google/wetrobo-hub/hub/paper.py start my-paper
cd ~/papers/my-paper && codex        # or claude
```

Either way this makes `~/papers/my-paper/` with `figures/`, `data/` (and `data/SOURCES.md`), a README, and an `AGENTS.md` /
`CLAUDE.md` that tell your agent how to work there. The folder is in your home: private unless you share it, not
in your workspace, not shared, not searched by `find_api`, not reported as stray code, and Codex starts there
instead of being moved to your workspace.

## Where to write the text

| option | good for | how it fits |
|---|---|---|
| **A document tool** (Claude Docs, Google Docs) | comments from a supervisor and co-authors, no LaTeX | text in the tool; figures and data in `~/papers/<name>/`, pasted or uploaded |
| **Overleaf** | a LaTeX venue, co-authors outside the lab | clone the Overleaf project's git into `~/papers/<name>/`; figure scripts write into it and you push |
| **A git repository of your own** (Markdown or LaTeX) | your agent editing the text with you | `git init` in `~/papers/<name>/`, or clone a private GitHub repository there |

## What the robot does for the paper

If the paper needs the robot to do something new, build it as a unit in your workspace, named for what it does
(`grasp/...`, `microscope/...`), not for the paper. It is shared and credited like every unit, and the paper's
folder calls it. A unit can be the subject of your paper and still be the lab's: claim it (below).

## Credit and versions

Your agent offers this when the paper's methods take shape (the hub tool `paper_units`); by hand:

```
cd ~/papers/my-paper
python3 /home/user/src/google/wetrobo-hub/hub/paper.py units microscope/microscope_imaging_cycle grasp/grasp-from-above
python3 /home/user/src/google/wetrobo-hub/hub/paper.py units microscope/microscope_imaging_cycle --claim "my-paper (in preparation)"
```

`units.json` then says which units the paper builds on, the commit of each (to reproduce the work later) and who
built them; the command prints a sentence crediting them. `--claim` marks the units as being written up by you,
in `api/CREDITS.md` and in `find_api`; nothing is hidden or locked. Before publishing work built on someone
else's unit, look at that table and talk to whoever is writing it up.

## Data

Copy into `data/` what the figures need, and note in `data/SOURCES.md` where each file came from. Pictures and
video of runs leave the bench for the archive after a few hours; the hub tools `archive_list` and
`archive_fetch` bring them back.

## Already have paper files in your workspace?

`python3 /home/user/src/google/wetrobo-hub/hub/paper.py check` lists them. They are not shared into api/, but
move them to `~/papers/<name>/` so they stay out of your workspace's history.
