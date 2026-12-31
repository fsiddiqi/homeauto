"""Optional two-checkout test. No connection to the real Jellyfin server."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Thread
import unittest

import yaml


@unittest.skipUnless(os.getenv("HVID_REPO"), "set HVID_REPO to the companion checkout")
class Integration(unittest.TestCase):
    def test_private_join(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            checkout = home / "homeauto"
            repo = Path(__file__).resolve().parents[1]
            shutil.copytree(repo / "scripts", checkout / "scripts",
                            ignore=shutil.ignore_patterns("__pycache__"))
            (checkout / "config").mkdir()
            media = home / "media"
            media.mkdir()
            clip = media / "sample.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=size=64x64:rate=2:duration=120", "-c:v", "mpeg4",
                            str(clip)], check=True)
            before = clip.stat()
            fake = {"Items": [{"Id": "fixture-private-ID", "Path": "/media/sample.mp4",
                               "RunTimeTicks": 1200000000}], "TotalRecordCount": 1}

            class Handler(BaseHTTPRequestHandler):
                def do_GET(self):
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps(fake).encode())

                def log_message(self, *args):
                    pass

            with HTTPServer(("127.0.0.1", 0), Handler) as server:
                cfg = dict(jellyfin_url=f"http://127.0.0.1:{server.server_port}",
                           parent_id="example", jellyfin_api_key_file=str(home / "key"))
                (checkout / "config/dining-frame.yaml").write_text(yaml.safe_dump(cfg))
                (home / "key").write_text("synthetic-secret")
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    subprocess.run([checkout / "scripts/maintenance/jellyfin/run_with_hvid.sh",
                                    os.environ["HVID_REPO"]], check=True, timeout=60,
                                   stdout=subprocess.PIPE,
                                   env=dict(os.environ, HOME=tmp, MEDIA_ROOT=str(media)))
                finally:
                    server.shutdown()
                    thread.join()
            work, = (home / "homeauto-reports").glob("joined-*")
            self.assertNotIn("fixture-private-ID", (work / "request.json").read_text())
            for path in work.rglob("*.json"):
                self.assertNotIn("synthetic-secret", path.read_text())
            row, = json.loads((work / "joined/inventory.json").read_text())
            self.assertEqual(row["id"], "fixture-private-ID")
            self.assertEqual(row["decode"], "complete")
            self.assertEqual(row["status"], "pending review")
            self.assertEqual(clip.stat().st_mtime_ns, before.st_mtime_ns)
