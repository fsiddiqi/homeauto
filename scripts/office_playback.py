"""Verify post-seek playback using fresh, video-specific Lounge updates."""
import asyncio
import math
import time


async def verify_progress(api, updates, video_id, start, *, timeout=40,
                          interval=2, clock=time.monotonic):
    """Ignore queued pre-seek events. A command acknowledgement is insufficient."""
    if not await api.seek_to(float(start)):
        raise RuntimeError("YouTube rejected seek")
    deadline = clock() + timeout
    baseline = None
    while clock() < deadline:
        while not updates.empty():
            updates.get_nowait()
        await api.get_now_playing()
        try:
            event = await asyncio.wait_for(updates.get(), timeout=interval)
        except asyncio.TimeoutError:
            continue
        now = clock()
        pos = event.current_time
        if (event.video_id != video_id or event.state.name != "Playing"
                or pos is None or not math.isfinite(pos)):
            baseline = None
        elif baseline is None or pos < baseline[1]:
            if start - 3 <= pos <= start + 15:
                baseline = now, pos
            else:
                baseline = None
        else:
            elapsed = now - baseline[0]
            delta = pos - baseline[1]
            if elapsed >= 5 and 5 <= delta <= elapsed * 2 + 2:
                return pos
        await asyncio.sleep(interval)
    raise RuntimeError("no verified post-seek playback progress")


async def wait_for_playing(api, seen, interval=2):
    while not seen.is_set():
        await api.get_now_playing()
        try:
            await asyncio.wait_for(seen.wait(), timeout=interval)
        except asyncio.TimeoutError:
            pass
