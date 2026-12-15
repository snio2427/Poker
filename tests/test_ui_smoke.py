"""Smoke tests for the Tkinter desktop UI and scenario switching."""

import time
import tkinter as tk
import unittest

from poker_engine.models import Street
from ui.main_window import SCENARIOS, PokerAssistantApp


class TestUISmoke(unittest.TestCase):
    def test_app_loads_and_analyzes_scenarios(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable: {exc}")
            return

        root.withdraw()
        try:
            app = PokerAssistantApp(root)
            # Pump event loop up to 5 seconds for initial background analysis
            deadline = time.time() + 5.0
            while app._last_report is None and time.time() < deadline:
                root.update()
                time.sleep(0.02)

            self.assertIsNotNone(app._last_report)
            self.assertGreater(len(app._last_report.actions), 0)
            self.assertGreater(len(app._last_report.outcome_tree.children), 0)

            # Test switching to another scenario and verifying report updates
            second_name = list(SCENARIOS.keys())[2]
            app._last_report = None
            app._load_scenario(second_name)
            deadline = time.time() + 5.0
            while app._last_report is None and time.time() < deadline:
                root.update()
                time.sleep(0.02)

            self.assertIsNotNone(app._last_report)
            self.assertEqual(app.state.street, Street.PREFLOP)

            # Test toggling decision tree mode & redrawing
            app.tree_canvas.set_mode("decision")
            root.update()
            app.tree_canvas.set_mode("outcome")
            root.update()
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
