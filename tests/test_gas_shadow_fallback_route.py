"""Offline contract for the existing GAS hourly fallback; no API calls or real orders."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
PRIVATE_WAVE = ROOT / ".github/workflows/avrora-private-wave.yml"
PUBLIC_LAUNCHER = ROOT / ".github/workflows/colab-launcher.yml"
SWEEP = ROOT / ".github/workflows/multifamily-sweep-smoke.yml"


class GasFallbackRoutingTests(unittest.TestCase):
    def test_existing_clock_retains_sources_without_grid(self):
        clock = PUBLIC_LAUNCHER.read_text()
        gas = PRIVATE_WAVE.read_text()
        self.assertEqual(clock.count('cron: "7 * * * *"'), 1)
        self.assertNotIn("  schedule:", gas)
        for route in (clock, gas):
            self.assertNotIn("uses: ./.github/workflows/multifamily-sweep-smoke.yml", route)
        for name in ("working-sim-loss-review", "raw-desktop-ack", "capture-official-six-archive", "full13-scheduled"):
            self.assertIn("  "+name+":", clock)
        self.assertIn("  official-archive-gas-fallback:", gas)
        self.assertIn("  workflow_dispatch:", SWEEP.read_text())

    def test_sweep_stays_read_only_shadow_and_sha_pinned(self):
        sweep = SWEEP.read_text(encoding="utf-8")
        self.assertIn("  workflow_call:", sweep)
        self.assertIn('REAL: "OFF"', sweep)
        self.assertIn('HOLDOUT: "SEALED"', sweep)
        self.assertIn("ref: 90c3d85a8234d2b640f772be25dd88fd0f547acc", sweep)
        self.assertIn("ref: 3352275492bf192dd4c6d7abfcf9bbaae19ac983", sweep)
        self.assertIn("NOT_INDEPENDENTLY_RECONSTRUCTED", sweep)
        self.assertIn("id: recovery", sweep)
        self.assertIn("steps.recovery.outputs.status == 'RUN'", sweep)
        self.assertIn("python -m tools.shadow_hour_recovery", sweep)


if __name__ == "__main__":
    unittest.main()
