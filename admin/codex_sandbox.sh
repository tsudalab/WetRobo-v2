#!/bin/bash
# Let Codex's sandbox start on this machine. Run once, with sudo.
#
# Ubuntu 24.04 stops unprivileged programs from creating user namespaces unless an
# AppArmor profile allows it. Codex sandboxes every command it runs with its own
# bundled bubblewrap, which needs one, so without this every sandboxed command fails
# before it starts ("bwrap: setting up uid map: Permission denied").
#
# This allows exactly that bubblewrap — Codex's own copies — and nothing else. It
# does not lift the restriction for the rest of the system.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }

cat > /etc/apparmor.d/codex-bwrap <<'EOF'
abi <abi/4.0>,
include <tunables/global>

# Codex's bundled bubblewrap, wherever a user's or the system's Codex lives.
profile codex-bwrap-user /home/*/.codex/packages/standalone/releases/*/codex-resources/bwrap flags=(unconfined) {
  userns,
  include if exists <local/codex-bwrap-user>
}

profile codex-bwrap-system /opt/codex/*/codex-resources/bwrap flags=(unconfined) {
  userns,
  include if exists <local/codex-bwrap-system>
}
EOF
apparmor_parser -r /etc/apparmor.d/codex-bwrap
echo "loaded: $(aa-status 2>/dev/null | grep -c codex-bwrap) codex-bwrap profile(s)"
