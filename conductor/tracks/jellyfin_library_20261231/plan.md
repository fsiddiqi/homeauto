# Implementation plan

## Phase 1 — Immediate exclusion
- [x] Capture the current selection set and add regression fixtures for the three project paths, standalone MOVs and restored MP4.
- [x] Append the exclusion and compare before and after sets offline. Verify AC1.

## Phase 2 — Read-only inventory
- [ ] Test pagination, missing metadata, inaccessible media and duplicate IDs.
- [ ] Inventory the full parent and validate current candidates first. Inspect remaining items and report unresolved evidence. Verify AC2 and AC3.

## Phase 3 — Viewing catalogue
- [ ] Review duplicate groups and preferred copies. Generate a private catalogue and proposed actions without changing source files.
- [ ] Test selection against that catalogue in dry run, including missing, stale and empty inputs. Verify AC4.
- [ ] Enable the validated selector after review, document rollback and compare seven scheduled runs with baseline. Verify AC5.
