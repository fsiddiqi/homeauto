# Implementation plan — Dining frame session reliability

- [x] Guard unknown app state and release the lock on session exit. Bound consecutive failed starts and stalls. Return nonzero on exhausted retries.
- [ ] Replay dated timeout, paused and early-close traces with a fake clock. Separate server errors from empty results and log item-level reasons.
- [ ] Verify current item and session before claiming playback or shutdown. Track repeated failures across runs with a revalidation path.
- [ ] Validate wake, mute, manual takeover and 18:00 cutoff on the dining TV and collect seven scheduled runs.
