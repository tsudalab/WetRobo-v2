# Setting up the printer side (a Mac with Blender and a Bambu Lab printer)

Once, on that machine:

1. An SSH key for it: `ssh-keygen -t ed25519 -C printer@homelab`. Send the public
   key to the hub's operator, who runs on firstbench:
   `sudo admin/add_member.sh printer "<the public key>"`
   (a member account: it can read the hub and write its state, nothing else).
2. `rsync`, `claude` (signed in), Blender, Bambu Studio installed. Bambu Studio's CLI
   slices (`/Applications/BambuStudio.app/Contents/MacOS/BambuStudio --slice`); sending
   to the printer is through Bambu Studio or the printer's LAN mode (IP, access code,
   serial). Configure whichever the session will use and describe it in a `CLAUDE.md`
   in `~/wetrobo-printer`, so the session knows how to print here.
3. Copy `printer_loop.sh` and `PRINTER_SESSION.md` there and run once by hand:
   `HUB=printer@100.64.0.1 ./printer_loop.sh`.
4. For "it just prints": a launchd job every 10 minutes running the same command
   (`~/Library/LaunchAgents/lab.wetrobo.printer.plist`, StartInterval 600). The hub
   decides what is approved; the loop only ever prints what is in the requests folder.

The flow: hub approves → request appears → loop pulls it → a Claude session models,
slices and prints → files come back to `api/parts/<slug>/parts/` → status `printed` →
the first bench trial records `tested` with the result.
