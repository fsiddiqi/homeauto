# Birthday calendar and Home Assistant

Use the Linux 07:00 daily trigger and scripts/birthday-morning.sh with config/birthdays.yaml. Match enabled MM-DD entries in server local time. Dry runs may override the date and must never contact hardware or HA. Keep real names, dates and optional YouTube URLs private.

On a match, coordinate the office video separately from daily rotation and call the birthday_morning HA webhook once for lights, TTS and optional extra TVs. The current wrapper opens YouTube. Personalized playback and the HA package still need verification. Confirm porch and deck lights, kitchen TTS target, volume, presence and quiet hours before enabling additional rooms. Verify Hisense integration separately. Optional audio remains opt-in.

[Plan](plan.md) · [Acceptance criteria](acceptance.md) · [Operating contract](../../../spec.md)
