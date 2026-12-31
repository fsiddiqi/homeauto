# Implementation plan — On-demand Jellyfin playback

- [ ] Confirm HA integration, permitted library, item ID, target and guest restrictions. Record a device capability matrix.
- [ ] Implement a dry-run resolver and tests for denied targets, unknown items and unavailable services.
- [ ] Wire one manual action to wake, launch, verify the selected item and stop only that session. Coordinate ownership with the frame loop.
- [ ] Document the exact invocation, cancellation and recovery steps after a supervised test.
