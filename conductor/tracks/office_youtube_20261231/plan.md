# Implementation plan — Office YouTube startup and playback

- [x] Gate scheduled wake and play on enabled. Refuse unverified shutdown. Require target Playing before seek and advancing position before writing history.
- [ ] Test active, stopped, stale autoplay and cold-start paths. Compare session reuse with forced reset and capture the screen state on failure.
- [ ] Limit recovery to one reconnect and one reset. Permit one profile selection only with reliable picker evidence. Fail visibly otherwise.
- [ ] Verify marker ownership before evening shutdown and test morning starts for 14 days.
