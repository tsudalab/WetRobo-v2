# The re-layout of 2026-12-01

How the repository went from shared/skills, shared/experiments, methods, designs, tasks, proven, arms, registry,
bin, printer, sam3 and examples to hub/, api/<area>/<unit>/, site/, vendor/, admin/ and docs/ (operator, firstbench).
Kept so that another bench can make the same moves on its own tree, and so that the choice of area for each of
the 233 units can be read (classify.py, layout.json).

    python classify.py <repo>            # layout.json: old place -> api/<area>/<unit>
    python move.py                       # in the repo: git mv, merging a record into the unit of its name
    python rewrite.py <new> <old copy>   # references between units; parents[k] look-ups are re-based and checked
    python rewrite2.py <new>             # the few places that build paths from a list of unit names
    python rewrite_hub.py <new>          # hub/, admin/, docs: site/, admin/, api/tasks, api/parts, api/knowledge

Checked by running the units' own tests before and after (1098 tests: the same results) and the hub's tests.
A method record's code/ snapshot and data files were left as written. `hub/apitree.BEFORE_LAYOUT` names the last
commit of the old layout.
