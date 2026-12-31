# Acceptance criteria — Birthday calendar and Home Assistant

- [x] Unit tests cover comments, empty entries, leap day and both disable switches.
- [ ] Mock the shell entrypoint. Dry runs and nonmatches create no marker, network call or TV action. A matching day invokes a single routine even with multiple names.
- [ ] Failed TV launch still allows the HA greeting. Webhook HTTP errors are visible. Confirm lights, capped TTS and opted-in screens only, with no change to wall-art history.
