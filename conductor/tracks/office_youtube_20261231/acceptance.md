# Acceptance criteria — Office YouTube startup and playback

- [x] Offline playback traces reject Starting, Buffering, Advertisement, stale IDs, frozen time, wrong offsets and failed seeks. A progressing trace at 116 seconds succeeds.
- [ ] Disabled jobs emit no device commands. Missing identity or manual use prevents toggles. Birthday runs leave rotation history unchanged.
- [ ] Confirm five seconds of advancing requested content after seek. Test zero and nonzero offsets, ads and an already-running session. Failed attempts leave history unchanged.
- [ ] Document the picker signal or unresolved limitation. Observe 14 consecutive verified morning starts with no manual intervention, duplicate ENTER or persistent player.
