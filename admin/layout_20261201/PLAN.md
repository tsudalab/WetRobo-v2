# Restructure of the hub repository, 2026-12-01 night (operator: go ahead without confirmation, report when steps 1-3 are done)

Work happens in the worktree /home/user/src/google/wetrobo-hub-next (branch `restructure`); the live hub
(/home/user/src/google/wetrobo-hub, master) is switched only at the end. Never touch the kit. Partnerlab keeps
the old layout until it is migrated on site. Commit as labowner; push `lab master:hub` at the end.

## Target layout (operator approved "そんな感じで", then: no kind folders inside api/, organise by function)
    hub/      the system (stays: members' logins and Codex config point at hub/)
    api/<area>/<unit>/   everything agents built and share; areas = grasp carry cap microscope move contact see
                         calibrate models system parts, plus api/tasks (task definitions + proven) and api/knowledge
    site/     this bench: site/arms, site/registry
    vendor/   other people's code (stays)
    admin/    operator tooling: + admin/bin, admin/printer, admin/sam3, admin/examples
    docs/
Same depth as before: shared/<kind>/<unit>/x  ->  api/<area>/<unit>/x, so parents[k] look-ups keep their meaning
(old root R = shared/ or a workspace; new root = api/ or a workspace). A member's workspace root IS the api tree
(<ws>/<area>/<unit>/), so text `experiments/U` / `skills/U` -> `<area>/U`, `shared/<kind>/U` and `methods/U` ->
`api/<area>/U`, python `experiments.U` -> `<area>.U`. Sibling look-ups `parents[1]/'U'` are re-based through a
static evaluator (old target must exist; new expression must resolve to its new place).
Classification: state/restructure-20261201/classify.py -> layout.json (233 units).

## Steps
1. classify (done)  2. moves + rewrites in the worktree; compare shared tests before/after; hub tests
3. sharing: workspace = working copy of api/ on the member's own branch; login brings the common tree's news in
   (unit-level, untouched units only); release_arm takes qualifying units (SKILL.md or tests) into api/ at once;
   every workspace readable by members and in the API index.
4. switch the live tree at a quiet moment (no leases, nobody logged in): merge, compat symlinks for old names
   (untracked), ACLs, check arms/cameras/monitor/tools, tests; push; memory; report.
