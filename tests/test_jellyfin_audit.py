import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "maintenance" / "jellyfin"))
import jellyfin_audit as audit


def page(count, *ids):
    return {"TotalRecordCount": count, "Items": [{"Id": key} for key in ids]}


class Audit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_more_than_one_page(self):
        fetch = Mock(side_effect=[page(3, "a", "b"), page(3, "c")])
        self.assertEqual(len(audit.pages(fetch)), 3)
        self.assertEqual([call.args[0] for call in fetch.call_args_list], [0, 2])
        self.assertEqual(audit.pages(lambda _: page(0)), [])

    def test_incomplete_scans_fail_closed(self):
        for last in [page(2), page(2, "a"), page(3, "b"), page(2, "b", "c")]:
            with self.subTest(last=last), self.assertRaises(ValueError):
                audit.pages(Mock(side_effect=[page(2, "a"), last]))

    def test_duplicates_and_unavailable(self):
        items = []
        for name, mid in [("a", b"a"), ("b", b"b"), ("c", b"a"), ("empty", None),
                          ("missing", None), ("../outside", None)]:
            if mid:
                (self.root / name).write_bytes(b"x"*65536 + mid + b"y"*65536)
            items.append(dict(Id=name, Name="same title", Path="/media/" + name))
        (self.root / "empty").touch()
        prints = {i["Id"]: audit.fingerprint(self.root, i) for i in items}
        audit.duplicates(items, self.root, prints)
        rows = audit.inventory(items, {"a"}, prints, {}, {}, {}, {})
        self.assertEqual(rows[0]["identical_ids"], ["c"])
        self.assertEqual(rows[1]["identical_ids"], [])
        self.assertEqual(rows[3]["reason"], "zero-byte file")
        self.assertEqual(rows[4]["reason"], "source unavailable")
        self.assertEqual(rows[5]["reason"], "source unavailable")
        audit.report(self.root, rows)
        actions = json.loads((self.root / "actions.json").read_text())
        self.assertEqual([r["id"] for r in rows], [r["id"] for r in actions])
        (self.root / "a").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            audit.check_sources(items, self.root, prints)

    def test_launch_is_not_playback(self):
        history = audit.playback_history([
            "selected: video (0.2 min, id=abc)", "launch status=200",
            "video did not start (timeout)", "playback ended: finished",
            "selected: other (0.2 min, id=def)", "launch status=200"])
        self.assertEqual(history["abc"], {"timeout": 1})
        self.assertNotIn("def", history)
        item = {"fingerprint": {"size": 5}, "probe": "no_external_warning",
                "decode": "complete", "player": history["abc"], "identical_ids": []}
        self.assertEqual(audit.decision(item)[0], "pending review")
        item.update(player={"finished": 1}, probe="external_reference")
        self.assertEqual(audit.decision(item)[0], "broken or dependent")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
    def test_real_decoder(self):
        clip = self.root / "fixture.mp4"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                        "color=size=64x64:duration=1", "-c:v", "mpeg4", str(clip)], check=True)
        self.assertEqual(audit.probe(clip), "no_external_warning")
        self.assertEqual(audit.decode(clip), "complete")
        clip.write_bytes(clip.read_bytes()[:80])
        self.assertEqual(audit.decode(clip), "decode_error")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
    def test_full_manual_command(self):
        clip = self.root / "media" / "example.mp4"
        clip.parent.mkdir()
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                        "color=size=64x64:duration=1", "-c:v", "mpeg4", str(clip)], check=True)
        out = self.root / "report"
        item = dict(Id="abc", Path="/media/example.mp4", RunTimeTicks=100000000)
        args = ["audit", "--media-root", str(clip.parent), "--output", str(out),
                "--frame-log", str(self.root / "unavailable.log"),
                "--server-logs", str(self.root / "logs")]
        from unittest.mock import patch
        with patch.object(sys, "argv", args), patch.object(audit, "snapshot", return_value=[item]), \
                patch("builtins.print"):
            audit.main()
            with self.assertRaises(SystemExit), patch("sys.stderr"):
                audit.main()
        self.assertTrue(json.loads((out / "run.json").read_text())["complete"])
        self.assertEqual(json.loads((out / "inventory.json").read_text())[0]["decode"], "complete")
        self.assertEqual((out / "actions.json").stat().st_mode & 0o777, 0o600)


class Bridge(unittest.TestCase):
    def setUp(self):
        from archive_bridge import request_for
        self.items = [dict(Id="private-id", Path="/media/movie.mp4")]
        self.request = request_for(self.items, {"private-id"},
                                   {"private-id": dict(size=128, mtime_ns=456)})
        self.row = dict(path="movie.mp4", size=128, mtime_ns=456, probe="no_external_warning",
                        sample_sha256="c"*64, decode="complete")

    def read(self, rows, mode="full"):
        from archive_bridge import import_evidence
        return import_evidence(self.items, self.request,
                               dict(schema="media-evidence/v1", files=rows, mode=mode))

    def test_private_roundtrip(self):
        self.assertNotIn("private-id", json.dumps(self.request))
        self.assertNotIn("/media/", json.dumps(self.request))
        _, _, outcomes = self.read([self.row])
        self.assertEqual(outcomes, {"private-id": "complete"})
        _, _, outcomes = self.read([dict(self.row, decode="not_tested")], "inspect")
        self.assertEqual(outcomes, {"private-id": "not_tested"})

    def test_reject_mismatched_report(self):
        for rows in ([], [self.row, self.row], [dict(self.row, mtime_ns=457)],
                     [dict(self.row, path="../movie.mp4")], [dict(self.row, probe="not_tested")],
                     [dict(self.row, sample_sha256="bad")], [dict(self.row, decode="not_tested")],
                     [dict(self.row, sha256="a"*64)]):
            with self.assertRaises(ValueError):
                self.read(rows)
        with self.assertRaises(ValueError):
            self.read([self.row], "inspect")


class ReportComparison(unittest.TestCase):
    def test_comparison_scope(self):
        from compare_reports import compare
        row = dict(path="a", fingerprint={}, probe="no_external_warning", eligible=True,
                   player={}, transcode_logs={}, identical_ids=["b", "c"], decode="complete",
                   status="pending review", reason="local decode only")
        a = {"a": row}
        b = {"a": dict(row, identical_ids=["c", "b"], decode="not_tested")}
        self.assertEqual(compare(a, b)["decode"], 1)
        self.assertFalse(any(compare(a, b, inspect_only=True).values()))
        self.assertEqual(compare(a, {})["missing"], 1)
        self.assertEqual(compare({}, b)["added"], 1)


class Catalogue(unittest.TestCase):
    def test_distinct_events_and_preferred_copy(self):
        from build_catalogue import build
        from copy import deepcopy

        def row(key, path, **values):
            return dict(id=key, path=path, eligible=True, decode="complete",
                        runtime_ticks=60000000, probe="no_external_warning",
                        player={"finished": 1}, status="verified playable", identical_ids=[],
                        fingerprint=dict(size=4, mtime_ns=1, sample_sha256="a"*64)) | values

        source = row("source", "/media/Example.mp4", identical_ids=["restored"])
        source["fingerprint"]["sha256"] = "b"*64
        restored = deepcopy(source) | dict(id="restored", path="/media/Restored/MP4/Example.mp4",
                                           identical_ids=["source"])
        other = row("other", "/media/Another Event/Example.mp4")
        unseen = row("unseen", "/media/Unseen.mp4", player={})
        self.assertEqual(set(build([source, restored, other, unseen])["entries"]),
                         {"restored", "other"})

    def test_stale_and_missing_entries(self):
        from unittest.mock import patch
        frame = audit.FRAME
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            media = folder / "media"
            media.mkdir()
            path = media / "example.mp4"
            path.write_bytes(b"test")
            item = dict(Id="a", Path="/media/example.mp4", RunTimeTicks=120000000)
            fp = audit.fingerprint(media, item)
            catalogue = folder / "catalogue.json"
            catalogue.write_text(json.dumps(dict(schema="dining-frame-catalogue/v1", entries={
                "a": dict(path=item["Path"], runtime_ticks=item["RunTimeTicks"], **fp)})))
            cfg = dict(jellyfin_url="test", catalogue_file=str(catalogue),
                       catalogue_media_root=str(media))
            pick = frame["pick_item"]
            with patch.dict(pick.__globals__, http_json=lambda *_: {"Items": [item]},
                            load_state=lambda: {}, log=lambda _: None):
                self.assertEqual(pick(cfg, "fake", set()), item)
                stat = path.stat()
                path.write_bytes(b"edit")
                import os
                os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                self.assertIsNone(pick(cfg, "fake", set()))
                catalogue.unlink()
                self.assertIsNone(pick(cfg, "fake", set()))

    def test_empty_catalogue_prevents_wake(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        run = audit.FRAME["run_session"]
        wake = Mock()
        with patch.dict(run.__globals__, pick_item=lambda *_: None, wake_tv=wake):
            self.assertEqual(run({"catalogue_file": "empty"}, SimpleNamespace(), "fake",
                                 False, None, None), 1)
        wake.assert_not_called()
