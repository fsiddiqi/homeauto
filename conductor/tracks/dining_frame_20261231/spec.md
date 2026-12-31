# Dining frame session reliability

Run scripts/dining-frame-now.sh --loop on weekdays at 16:00 through 18:00. Cron currently owns the weekday restriction because config/dining-frame.yaml permits weekends. Check the installed schedule before release. Keep manual --dry-run, single-item and --until modes. Never target the office TV.

Use Roku ECP on 8060 with permissive access and Fast TV Start. Ready means standby. Prefer discrete wake and shutdown, use Wake-on-WLAN when unreachable and allow at most one fallback toggle after reconfirming ownership and power. Serialize runs. Skip active or uncertain use. Mute and play random eligible clips, avoiding the last ten when possible. The [catalogue track](../jellyfin_library_20261231/spec.md) owns media quality and exclusions.

Correlate Roku state with Jellyfin item and session data. Respect app changes, manual stop, power off and sustained pause. Preserve uncertain pauses as a reason to back off. Record technical failures separately. Only shut down an owned screen at the deadline, even mid-video.

[Plan](plan.md) · [Acceptance criteria](acceptance.md) · [Operating contract](../../../spec.md)
