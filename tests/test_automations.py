import asyncio
import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from birthday_check import matches
from office_playback import verify_progress


class Selection(unittest.TestCase):
    def test_project_artifacts(self):
        frame = runpy.run_path(str(ROOT / "scripts/dining-frame-daily.py"))
        cfg = frame["load_config"](ROOT / "config/dining-frame.yaml")
        paths = ["a.iMovieProject/Cache/movie.mov",
                 "a.iMovieProject/Shared Movies/iDVD/movie.mov",
                 "a.IMOVIEPROJECT/Shared Movies/GarageBand/movie.mov",
                 "SafaSaeed/movie.mp4", "Restored/MP4/event.mp4", "camera.mov"]
        items = [dict(Id=path, Path=path, RunTimeTicks=100_000_000) for path in paths]
        pick = frame["pick_item"]
        with patch.dict(pick.__globals__, http_json=lambda *a: {"Items": items},
                        load_state=lambda: {}, log=lambda *a: None):
            for path in paths:
                candidate = pick(cfg, "fake", set(paths) - {path})
                self.assertEqual(candidate is not None, path in paths[-2:], path)

    def test_calendar(self):
        fixture = yaml.safe_load('entries:\n  # date: "01-01"\n  - date: "02-29"')
        self.assertFalse(matches(fixture, "01-01"))
        self.assertTrue(matches(fixture, "02-29"))
        self.assertFalse(matches(dict(fixture, enabled=False), "02-29"))
        fixture["entries"][0]["enabled"] = False
        self.assertFalse(matches(fixture, "02-29"))
        self.assertFalse(matches({"entries": None}, "01-01"))


class Playback(unittest.IsolatedAsyncioTestCase):
    async def replay(self, samples, seek=True):
        updates = asyncio.Queue()
        now = 0
        samples = iter(samples)

        async def poll():
            nonlocal now
            now += 2
            state, video, pos = next(samples, ("Stopped", "", None))
            updates.put_nowait(SimpleNamespace(state=SimpleNamespace(name=state),
                                               video_id=video, current_time=pos))

        api = SimpleNamespace(seek_to=AsyncMock(return_value=seek), get_now_playing=poll)
        with patch("office_playback.asyncio.sleep", new_callable=AsyncMock):
            return await verify_progress(api, updates, "target", 116, timeout=16,
                                         clock=lambda: now)

    async def test_progress_after_seek(self):
        self.assertEqual(await self.replay([("Playing", "target", t)
                                           for t in range(116, 124, 2)]), 122)

    async def test_false_starts(self):
        for state, video, start, step in [
            ("Starting", "target", 0, 0), ("Advertisement", "target", 116, 2),
            ("Buffering", "target", 116, 2), ("Playing", "old", 116, 2),
            ("Playing", "target", 116, 0), ("Playing", "target", 900, 2)]:
            with self.subTest(state=state, video=video, start=start, step=step):
                with self.assertRaises(RuntimeError):
                    await self.replay([(state, video, start + step*i) for i in range(8)])
        with self.assertRaisesRegex(RuntimeError, "rejected"):
            await self.replay([], seek=False)


class DiningSession(unittest.TestCase):
    def setUp(self):
        self.main = runpy.run_path(str(ROOT / "scripts/dining-frame-daily.py"))["main"]

    def test_unknown_app(self):
        g = self.main.__globals__
        with patch.dict(g, power_mode=lambda: "PowerOn", media_state=lambda: None,
                        active_app=lambda: None):
            self.assertTrue(g["tv_in_use"]()[0])
            self.assertFalse(g["still_ours"]())

    def test_stalls_stop_after_three_starts(self):
        from unittest.mock import Mock
        pick = Mock(side_effect=[dict(Id=str(i)) for i in range(3)])
        with patch.dict(self.main.__globals__, load_config=lambda _: {}, log=lambda _: None,
                        read_api_key=lambda _: "test", wake_tv=lambda _: True,
                        ensure_muted=lambda _: None, pick_item=pick, launch_item=lambda _: 200,
                        wait_for_start=lambda _: ("playing", {}), record_play=lambda _: None,
                        monitor=lambda _: ("buffer_stall", {}), LOCK_PATH="/dev/null"), \
                patch("time.sleep"):
            self.assertEqual(self.main(["--force"]), 1)
            self.assertEqual(pick.call_count, 3)


class OfficeSchedule(unittest.TestCase):
    def test_disabled_schedule(self):
        import os
        import subprocess
        import tempfile
        with tempfile.NamedTemporaryFile(mode="w") as cfg:
            cfg.write("enabled: false\n")
            cfg.flush()
            for cmd in ("scheduled-wake", "play"):
                # Substitute harmless dispatch functions even if the guard regresses.
                script = (ROOT / "scripts/tv.sh").read_text()
                script = script.replace("# Scheduled wake", "cmd_on() { exit 99; }\n"
                                        "cmd_play() { exit 99; }\n# Scheduled wake")
                result = subprocess.run(["bash", "-c", script, "tv.sh", cmd],
                                        env=dict(os.environ, OFFICE_TV_DAILY_CONFIG=cfg.name),
                                        text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("disabled", result.stderr)
