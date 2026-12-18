# api/ — everything the lab's agents built and share

One folder per **function** of the bench, and inside it one folder per **capability** (a *unit*). A unit holds
whatever it has: `SKILL.md` (how an agent uses it), scripts and their tests, `METHOD.md` / `method.json` (what was
tried, with the verdict) and `code/` (a record's snapshot of the code as it was). What a folder is, is told by
the files in it. Until 2026-12-01 these were spread over `shared/skills`, `shared/experiments`, `methods`,
`designs`, `tasks` and `proven`.

| area | what belongs there | units |
|---|---|---|
| [`grasp/`](grasp) | grasping, and the checks before closing: finger contact, direction, alignment, closing | 27 |
| [`carry/`](carry) | carrying, placing and releasing: transfers, re-placing, righting a fallen bottle | 30 |
| [`cap/`](cap) | turning and removing caps: supported turns, turn cycles | 23 |
| [`microscope/`](microscope) | the microscope: loading and unloading the stage, stage support, the imaging cycle | 32 |
| [`move/`](move) | moving the arm: pointing down, wrist angle, paths, vertical moves, entering and leaving fixtures, retreats | 36 |
| [`contact/`](contact) | finding contact and stopping on it | 12 |
| [`see/`](see) | seeing and measuring: capture, triangulation, depth, 3D reconstruction, telling parts apart | 24 |
| [`calibrate/`](calibrate) | calibration: camera to arm, image motion, mount angle | 13 |
| [`models/`](models) | outside AI models and their evaluation | 11 |
| [`system/`](system) | running and diagnosing the hub: connections, stop, recording | 13 |
| [`parts/`](parts) | designs of printed parts | 5 |
| [`other/`](other) | what fits none of the above yet | 0 |

Besides the areas: [`tasks/`](tasks) (task definitions and, under `proven/`, the certified ones) and
[`knowledge/`](knowledge) (the lab's rules and findings).

## How it is shared

A member's workspace is a working copy of this tree on a branch of their own (`hub/commontree.py`):

- at login, what changed here comes into the workspace (never over the member's own changes);
- at `release_arm`, every unit of the workspace that has a `SKILL.md` or tests and differs from this tree is
  taken in here at once (`hub/promote.py`); if this tree changed meanwhile, nothing is overwritten and both are told;
- what travels in both directions is a unit's working material — its top-level files, the folders that hold
  code, and data folders its code names; a run's folder of results stays where it was written (the ones in this
  tree are read here, a member's stay in their workspace and the archive);
- everything else in a workspace stays there — readable by everyone and in the API index (`find_api`,
  `hub/apis.py`), which lists the hub's tools and modules, every unit here and everyone's work in progress.

A new unit goes in the area it belongs to; `hub/apitree.py` places a record whose author named none.

## New folders

The top level is the areas. An agent whose work is of a kind none of them covers opens a new one itself with
the hub's `new_area(name, what_belongs)` — one sentence, nobody to ask (`hub/areas.py`); if an existing area
seems to cover it, it is told which, once, and may go ahead. (For a day the list was fixed, with `other/` for
the rest; the operator called that a bad move: it pushes work into the wrong area or a drawer of leftovers.)
Inside an area a new unit needs no permission — the hook only speaks when a unit that does the same job is
already there, and names it. The daily digest lists the areas and folders that were started, with who and why,
so two areas that turn out to be one can be merged later.

## Whose work it is

Everything here is shared, and everything has authors: [`CREDITS.md`](CREDITS.md) lists who first built each
unit and who changed it since, read from this repository's history (`python3 hub/credits.py`). A member who is
writing a unit up — a paper, a thesis — says so with the hub's `claim_unit` tool; the claim is shown in that
table and in `find_api`, and it hides and locks nothing. Please cite the people in the table when you publish
work built on a unit, and talk first to whoever is writing it up. Code kept outside a workspace is neither
shared nor credited; `python3 hub/strays.py` lists it, and its owner is told at login where it goes.

A paper itself is not kept here: its text, figures and the scripts that draw them live in its author's
`~/papers/<name>/` (`python3 hub/paper.py start <name>`), and paper material in a workspace (a folder named
paper, manuscript, thesis ...; LaTeX, BibTeX, Word, slides) is never taken into this tree. What the robot does
for a paper is a unit like any other. Ways of writing that work well here: `docs/PAPERS.md`.
