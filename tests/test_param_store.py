"""Parameter snapshot and JSON preset persistence tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from single_star_id.server.param_store import (
    default_parameter_snapshot,
    load_preset,
    save_preset,
    snapshot_from_json,
    snapshot_to_json,
)


class TestParamStore(unittest.TestCase):
    def test_snapshot_json_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test_preset.json"
            snap = default_parameter_snapshot("r10_night")
            save_preset(snap, path)
            loaded = load_preset(path)
            self.assertEqual(loaded, snap)
            self.assertEqual(snapshot_from_json(snapshot_to_json(snap)), snap)


if __name__ == "__main__":
    unittest.main()
