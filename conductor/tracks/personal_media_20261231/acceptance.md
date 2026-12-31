# Acceptance criteria — On-demand Jellyfin playback

- [ ] A dry run resolves one allowed item and target with no device traffic. Negative tests reject unauthorized requests before wake.
- [ ] A supervised trigger starts the requested item on the selected screen and verifies advancing playback. Stop leaves unrelated sessions untouched.
- [ ] An offline device or failed Jellyfin request produces a bounded error without cross-room fallback. The scheduled frame relinquishes control during manual viewing.
