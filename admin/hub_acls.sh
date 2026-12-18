#!/bin/bash
# What the members' group (wetrobo) may do in the hub's tree. Run as the operator, who owns the files; no root
# needed. admin/add_member.sh calls it, and it is run again after the tree is re-laid-out or re-checked-out
# (git writes new files, which carry no ACL of their own).
#
#   read      hub/ (the tools they call), api/ (the common tree), site/ (arms, cameras, calibration), admin/bin
#             (the agent's sandbox wrappers), vendor/, docs/
#   write     what their agents' tools write in place: a new record's folder in an area (record_method),
#             an existing record's own files (method.json, METHOD.md, code/), printed parts (api/parts)
#   not here  state/ (add_member.sh: read-write, with the private parts taken out), the workspaces
set -u
HUB=${1:-$(cd "$(dirname "$0")/.." && pwd)}
setfacl -m g:wetrobo:rX "$HUB"
for d in hub api site admin/bin vendor docs README.md ROBOT.md; do
    [ -e "$HUB/$d" ] && setfacl -R -m g:wetrobo:rX "$HUB/$d"
done
for area in "$HUB"/api/*/; do
    case "$(basename "$area")" in tasks|knowledge) continue ;; esac
    setfacl -m g:wetrobo:rwx -m d:g:wetrobo:rwX "$area"
done
find "$HUB/api" -mindepth 3 -maxdepth 3 -name method.json | while read -r record; do
    unit=$(dirname "$record")
    setfacl -m g:wetrobo:rwx -m d:g:wetrobo:rwX "$unit"
    for f in "$unit/method.json" "$unit/METHOD.md"; do [ -e "$f" ] && setfacl -m g:wetrobo:rw "$f"; done
    [ -d "$unit/code" ] && setfacl -R -m g:wetrobo:rwX -m d:g:wetrobo:rwX "$unit/code"
done
[ -d "$HUB/api/parts" ] && setfacl -R -m g:wetrobo:rwX -m d:g:wetrobo:rwX "$HUB/api/parts"
[ -d "$HUB/api/tasks/proven" ] && setfacl -R -m d:g:wetrobo:rX "$HUB/api/tasks/proven"
echo "hub ACLs set under $HUB"
