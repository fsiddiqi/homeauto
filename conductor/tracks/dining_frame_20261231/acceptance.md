# Acceptance criteria — Dining frame session reliability

- [x] Offline tests reject unknown application ownership and stop after three consecutive stalls even when each launch succeeds.
- [ ] Disabled, dry-run, duplicate and occupied runs produce no playback or shutdown commands. Failed Jellyfin queries have a distinct nonzero outcome.
- [ ] Simulated user exit, app switch, power off and pause over 20 seconds prevent further launches and power commands. A server failure cannot be reported as a confirmed human action.
- [ ] Seven scheduled runs report intended minutes, confirmed minutes, interruptions and shutdown result. Target 98% coverage excluding confirmed takeovers, with zero unexplained early exits.
