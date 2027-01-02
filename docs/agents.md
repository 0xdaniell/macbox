# How agents use the Mac

[AGENTS.md](../AGENTS.md) sets the Mac up. Setup also installs the `macbox27` command and
the [Mac skill](../src/desktop/skills/macbox27/SKILL.md) for Claude Code, Codex and other
agents that read `~/.agents/skills`.

1. `macbox27 take` reserves the Mac, and `macbox27 on` starts it if it's off.
2. `macbox27 screenshot -o FILE` shows the screen. Clicks use its pixels. Add
   `--area X,Y,W,H` for one window.
3. `click`, `type`, `key`, `scroll` and `drag` work the Mac. `send` and `receive` move files.
4. `macbox27 stop` shuts it down if nobody else needs it. `macbox27 yield` ends the reservation.

There is one screen and one keyboard, so one agent works at a time. A reservation
ends after 90 seconds without a command. Everyone with this access can see and use the
accounts signed in on the Mac, so give it only to agents you trust with them.

For longer commands, send a reviewed script, check the line before Return and check the exit
status. Under heavy disk load we saw missing and repeated characters in Terminal.
Use a dedicated [CI worker](ci.md) for unattended builds.
