#!/bin/bash
# Give a lab member their own account on this machine. Run with sudo:
#
#     sudo admin/add_member.sh member_n
#
# What it does, and why:
#   * a Unix account of their own, so their workspace is private by permission and
#     not just by convention, and nothing they run can read the operator's keys;
#   * their SSH key moves from the shared account to theirs, still pinned to their
#     workspace by the forced command;
#   * read access to the hub (never the kit: members work from the hub's shared/),
#     read-write to the hub's shared
#     state (leases, notes, the queue), and nothing else in the operator's home;
#   * their home is readable by the operator's group only, so the scheduler can
#     replay their work and the archive can keep their sessions — other members
#     cannot read it;
#   * Codex installed system-wide for them, configured for the lab; they sign in
#     with their own account (`codex login --device-auth`; plain `codex login` cannot work over SSH).
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
member="${1:?usage: sudo admin/add_member.sh <member> [\"<their public key>\"]}"
given_key="${2:-}"     # optional: the member's public key, so no separate invite step is needed
[[ "$member" =~ ^[a-z][a-z0-9_-]{1,30}$ ]] || { echo "member names are plain lowercase words"; exit 1; }

OPERATOR=admin
OPHOME=/home/$OPERATOR
HUB=$OPHOME/src/google/wetrobo-hub
ENV=$OPHOME/miniforge3/envs/robot-test
PY=$ENV/bin/python3

echo "== groups"
groupadd -f wetrobo        # members
groupadd -f wetrobo-ops    # may read members' homes: the operator only
usermod -aG wetrobo,wetrobo-ops "$OPERATOR"

echo "== account"
id "$member" &>/dev/null || adduser --disabled-password --gecos "" "$member"
usermod -aG wetrobo "$member"
chgrp wetrobo-ops "/home/$member"
chmod 2750 "/home/$member"

# Their workspace exists from the start, group-readable, so nothing their agent writes
# there is hidden from the lab's review (join.py keeps it so on every login).
install -d -m 2750 -o "$member" -g wetrobo-ops "/home/$member/wetrobo"
setfacl -R -m g:wetrobo-ops:rX,m::rX -m d:g:wetrobo-ops:rX "/home/$member/wetrobo"
# The operator's offload deletes heavy files there once the archive holds them (hub/offload.py --all):
# that needs write on the directories, which new ones inherit (hub/members.share_own keeps it so).
find "/home/$member/wetrobo" -name .git -prune -o -type d -exec \
    setfacl -m g:wetrobo-ops:rwx,m::rwx,d:g:wetrobo-ops:rwx,d:m::rwx {} +

echo "== ssh key: shared account -> $member"
if [ -n "$given_key" ]; then
    key=$(echo "$given_key" | grep -oE "^(ssh-(ed25519|rsa)|ecdsa-sha2-nistp[0-9]+) [A-Za-z0-9+/=]+( [^ ]+)?$" || true)
    [ -n "$key" ] || { echo "that does not look like a public key (it should start with ssh-ed25519)"; exit 1; }
else
    key=$(grep -E " ${member}@" "$OPHOME/.ssh/authorized_keys" | grep -oE "ssh-(ed25519|rsa|ecdsa)[^ ]* [A-Za-z0-9+/=]+ [^ ]+$" || true)
fi
[ -n "$key" ] || { echo "no key for $member: pass it as the second argument, in quotes"; exit 1; }
install -d -m 700 -o "$member" -g "$member" "/home/$member/.ssh"
printf 'command="%s %s/hub/join.py enter --member %s",no-agent-forwarding,no-port-forwarding,no-X11-forwarding %s\n' \
    "$PY" "$HUB" "$member" "$key" > "/home/$member/.ssh/authorized_keys"
chown "$member:$member" "/home/$member/.ssh/authorized_keys"
chmod 600 "/home/$member/.ssh/authorized_keys"
sed -i "/ ${member}@/d" "$OPHOME/.ssh/authorized_keys"

echo "== access to the hub and the runtime (read-only), the hub's state (read-write)"
setfacl -m g:wetrobo:x "$OPHOME" "$OPHOME/src" "$OPHOME/src/google" "$OPHOME/miniforge3" "$OPHOME/miniforge3/envs"
setfacl -R -m g:wetrobo:rX "$ENV"
"$HUB/admin/hub_acls.sh" "$HUB"                     # the hub's tree: read for members, records and parts writable
chgrp -R wetrobo "$HUB/state"
find "$HUB/state" -type d -exec chmod g+s {} +
setfacl -R -m g:wetrobo:rwX -m d:g:wetrobo:rwX -m g:wetrobo-ops:rwX -m d:g:wetrobo-ops:rwX "$HUB/state"
# What stays the operator's alone, whatever the ACLs above say.
for private in "$HUB/state/outbox" "$HUB/state/pids"; do
    [ -e "$private" ] && setfacl -R -x g:wetrobo -x d:g:wetrobo "$private" 2>/dev/null || true
done
# Keys (the Slack webhook, the light's key, a camera's login) are the operator's alone: not the members'
# group as owner, no ACL, no access for anyone else. hub/slackpost queues a member's post for the operator's side.
if [ -e "$HUB/state/secrets" ]; then
    chgrp -R "$(stat -c %G "$HUB")" "$HUB/state/secrets"
    setfacl -R -b "$HUB/state/secrets" 2>/dev/null || true
    chmod -R go-rwx "$HUB/state/secrets"
fi

echo "== codex for $member"
release=$(ls -d "$OPHOME"/.codex/packages/standalone/releases/*/ | sort -V | tail -1)
version=$(basename "$release")
if [ ! -x "/opt/codex/$version/bin/codex" ]; then
    mkdir -p /opt/codex
    cp -a "$release" "/opt/codex/$version"
    chown -R root:root "/opt/codex/$version"
fi
ln -sfn "/opt/codex/$version/bin/codex" /usr/local/bin/codex
install -d -m 700 -o "$member" -g "$member" "/home/$member/.codex"
cat > "/home/$member/.codex/config.toml" <<EOF
model = "gpt-6-astra"
approval_policy = "on-request"
sandbox_mode = "workspace-write"

[sandbox_workspace_write]
network_access = true                       # the arm is reached over localhost
writable_roots = ["$HUB/state"]             # motion logs, the learned reach table

[projects."/home/$member/wetrobo"]
trust_level = "trusted"

[mcp_servers.wetrobo]
default_tools_approval_mode = "approve"   # the hub enforces its own permissions
command = "$PY"
args = ["$HUB/hub/mcp_server.py"]
EOF
chown "$member:$member" "/home/$member/.codex/config.toml"
# The archive keeps every session, the operator's and the members'. Their sign-in
# (auth.json) stays theirs: only the sessions directory is shared with the operator.
install -d -m 2750 -o "$member" -g wetrobo-ops "/home/$member/.codex/sessions"
setfacl -m g:wetrobo-ops:x "/home/$member/.codex"
setfacl -R -m g:wetrobo-ops:rX,m::rX -m d:g:wetrobo-ops:rX "/home/$member/.codex/sessions"

echo
echo "done. $member logs in as:   ssh $member@firstbench"
echo "then, once:                 codex login --device-auth   (plain 'codex login' cannot work over SSH)"
echo "the operator must log out and in again (or run: newgrp wetrobo-ops) to read members' homes."

echo "== restart the hub under the new group membership (the arm server is kept)"
# Group membership is fixed when a process starts. sudo -u gives the operator's
# current groups, so the new supervisor — and the services it restarts — can read
# members' session directories. Running services are adopted, not restarted, except
# the shipper, which is the one that needs the new group.
pkill -TERM -f "hub/supervisor.py --with-monitor" || true
shipper_pid=$(python3 -c "import json;print(json.load(open('$HUB/state/pids/shipper.json'))['pid'])" 2>/dev/null || true)
[ -n "$shipper_pid" ] && kill -TERM -- -"$(ps -o pgid= -p "$shipper_pid" | tr -d ' ')" 2>/dev/null || true
sudo -u "$OPERATOR" -H sg wetrobo-ops -c "cd $HUB && setsid nohup $PY hub/supervisor.py --with-monitor --interval-s 10 >> state/supervisor.log 2>&1 < /dev/null &"
echo "hub supervisor restarted"
echo "== check: can the hub read $member's work?"
sudo -u "$OPERATOR" -H sg wetrobo-ops -c "cd $HUB && $PY -c 'import sys; sys.path.insert(0,\".\"); from hub import members; print(members.check())'"
