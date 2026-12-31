# Implementation plan — Birthday calendar and Home Assistant

- [x] Replace text matching with PyYAML, support disabled entries and gate the webhook on a real match.
- [ ] Validate dates, define same-day deduplication and supply private calendar overrides. Test DRY_RUN=1 BIRTHDAY_TODAY=02-29 scripts/birthday-morning.sh with synthetic data.
- [ ] Pass the selected video to the verified office player without changing wall-art history. Report webhook and TV errors independently.
- [ ] Inspect packages/birthday.yaml on the HA host. Validate and reload after confirming targets. Check the scheduled routine end to end.
