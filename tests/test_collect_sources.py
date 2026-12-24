import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("jq"), "jq is required to exercise the jq config path")
class SourceCollectionTests(unittest.TestCase):
    def test_numeric_window_settings_do_not_break_rss_source_enumeration(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            scripts = root / "scripts"
            config = root / "config"
            fake_bin = root / "bin"
            scripts.mkdir()
            config.mkdir()
            fake_bin.mkdir()
            shutil.copy(ROOT / "scripts" / "collect_sources.sh", scripts)
            shutil.copy(ROOT / "scripts" / "fetch.sh", scripts)
            (config / "sources.json").write_text(json.dumps({
                "window_hours": 24,
                "dashboard_window_hours": 24,
                "rss": [{
                    "enabled": True,
                    "name": "AI News",
                    "type": "rss",
                    "url": "https://example.test/feed.xml",
                    "timeout": 1,
                    "retries": 1,
                }],
            }), encoding="utf-8")
            fake_curl = fake_bin / "curl"
            fake_curl.write_text(
                "#!/usr/bin/env bash\n"
                "output=''\n"
                "while (($#)); do\n"
                "  if [[ \"$1\" == '--output' ]]; then output=\"$2\"; shift 2; else shift; fi\n"
                "done\n"
                "mkdir -p \"$(dirname -- \"$output\")\"\n"
                ": > \"$output\"\n"
                "printf '200'\n",
                encoding="utf-8",
            )
            fake_curl.chmod(0o755)
            environment = os.environ.copy()
            environment["PATH"] = str(fake_bin) + os.pathsep + environment["PATH"]

            result = subprocess.run(
                ["bash", str(scripts / "collect_sources.sh")],
                cwd=root,
                env=environment,
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn("OK   AI News", result.stdout)


if __name__ == "__main__":
    unittest.main()
