#!/usr/bin/env python3
"""Unit tests for the Android authenticated-journey input recovery helpers."""
from __future__ import annotations

import importlib.util
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

# The production script intentionally uses hyphens in its filename; load that
# exact file path instead of importing a module name that does not exist.
journey_path = Path(__file__).with_name("verify-user-authenticated-journey.py")
spec = importlib.util.spec_from_file_location(
    "verify_user_authenticated_journey",
    journey_path,
)
if spec is None or spec.loader is None:
    raise RuntimeError(f"Could not load Android journey helpers from {journey_path}")
journey = importlib.util.module_from_spec(spec)
spec.loader.exec_module(journey)


def make_ui_tree(
    *,
    destination_bounds: str | None = None,
    destination_focused: bool = False,
) -> ET.Element:
    """Build the rider search hierarchy, including UIAutomator clipped bounds."""
    destination = ""
    if destination_bounds is not None:
        destination = (
            '<node class="android.widget.EditText" text="Where to?" '
            'content-desc="Destination" focused="'
            + ("true" if destination_focused else "false")
            + '" bounds="' + destination_bounds + '" />'
        )

    xml = (
        '<hierarchy>'
        '<node class="android.widget.ScrollView" scrollable="true" '
        'bounds="[0,0][1080,2300]">'
        '<node class="android.widget.ScrollView" scrollable="true" '
        'bounds="[100,300][980,780]">'
        '<node class="android.widget.EditText" text="AFCON360E2ENoSuchPickup" '
        'content-desc="Pickup" focused="false" bounds="[170,380][900,470]" />'
        + destination
        + '</node></node></hierarchy>'
    )
    return ET.fromstring(xml)


class RiderBottomActionTests(unittest.TestCase):
    def test_sticky_ride_action_can_be_tapped_above_system_navigation(self) -> None:
        # The live emulator rendered See Ride Options at y=2291 on a 2400px
        # screen. That is inside the app's bottom action area but above the
        # protected system-navigation boundary at y=2304.
        root = ET.fromstring(
            '<hierarchy><node class="android.widget.Button" '
            'content-desc="See Ride Options" clickable="true" enabled="true" '
            'bounds="[71,2227][1009,2355]">'
            '<node class="android.widget.TextView" text="See Ride Options" '
            'clickable="false" enabled="true" bounds="[377,2262][703,2319]" />'
            '</node></hierarchy>'
        )
        with (
            patch.object(
                journey,
                "run_adb",
                side_effect=lambda *args: (
                    "Physical size: 1080x2400" if args == ("shell", "wm", "size") else ""
                ),
            ) as adb,
            patch.object(journey, "dump_tree", return_value=root),
            patch.object(journey.time, "monotonic", side_effect=[0.0, 0.0]),
            patch.object(journey.time, "sleep"),
        ):
            journey.tap_text("See Ride Options", allow_bottom_action=True)

        self.assertEqual(
            adb.call_args_list[1].args,
            ("shell", "input", "tap", "540", "2291"),
        )

    def test_bottom_action_mode_never_taps_android_system_navigation(self) -> None:
        root = ET.fromstring(
            '<hierarchy><node class="android.widget.Button" '
            'content-desc="See Ride Options" clickable="true" enabled="true" '
            'bounds="[71,2308][1009,2390]" />'
            '</hierarchy>'
        )
        with (
            patch.object(
                journey,
                "run_adb",
                return_value="Physical size: 1080x2400",
            ) as adb,
            patch.object(journey, "dump_tree", return_value=root),
            patch.object(journey.time, "monotonic", side_effect=[0.0, 0.0, 13.0]),
            patch.object(journey.time, "sleep"),
        ):
            with self.assertRaisesRegex(
                AssertionError,
                "no enabled clickable ancestor with valid bounds outside navigation area",
            ):
                journey.tap_text(
                    "See Ride Options",
                    timeout=12,
                    allow_bottom_action=True,
                )

        adb.assert_called_once_with("shell", "wm", "size")

    def test_bottom_action_mode_rejects_unlisted_controls(self) -> None:
        with patch.object(journey, "run_adb") as adb:
            with self.assertRaisesRegex(ValueError, "not allowed"):
                journey.tap_text("Delete account", allow_bottom_action=True)
        adb.assert_not_called()


class RiderVerifiedTypingTests(unittest.TestCase):
    @staticmethod
    def _field_tree(value: str, *, focused: bool = True) -> ET.Element:
        root = ET.fromstring(
            '<hierarchy><node class="android.widget.EditText" '
            'content-desc="Pickup" focused="'
            + ("true" if focused else "false")
            + '" text="' + value + '" bounds="[173,390][884,492]" />'
            '</hierarchy>'
        )
        return root

    def test_truncated_adb_input_appends_only_the_missing_suffix(self) -> None:
        expected = "AFCON360E2EPickup"
        snapshots = [
            self._field_tree("Search pickup"),
            self._field_tree("AFCON360E2EPick"),
            self._field_tree(expected),
        ]
        with (
            patch.object(journey, "dump_tree", side_effect=snapshots),
            patch.object(journey, "type_text") as type_text,
            patch.object(journey.time, "sleep"),
        ):
            journey.type_text_verified("Pickup", expected)

        self.assertEqual(
            [entry.args[0] for entry in type_text.call_args_list],
            [expected, "up"],
        )

    def test_verified_typing_returns_without_duplicate_input_when_value_is_complete(self) -> None:
        expected = "AFCON360E2EPickup"
        with (
            patch.object(
                journey, "dump_tree",
                return_value=self._field_tree(expected),
            ),
            patch.object(journey, "type_text") as type_text,
            patch.object(journey.time, "sleep"),
        ):
            journey.type_text_verified("Pickup", expected)

        type_text.assert_not_called()

    def test_verified_typing_fails_closed_on_unexpected_text(self) -> None:
        with (
            patch.object(
                journey, "dump_tree",
                return_value=self._field_tree("AFCON360E2EDestination"),
            ),
            patch.object(journey, "type_text") as type_text,
            patch.object(journey.time, "sleep"),
        ):
            with self.assertRaisesRegex(
                AssertionError, "Refusing to overwrite unexpected"
            ):
                journey.type_text_verified("Pickup", "AFCON360E2EPickup")

        type_text.assert_not_called()

    def test_verified_typing_fails_closed_if_focus_is_lost(self) -> None:
        with (
            patch.object(
                journey, "dump_tree",
                return_value=self._field_tree("AFCON360E2EPick", focused=False),
            ),
            patch.object(journey, "type_text") as type_text,
            patch.object(journey.time, "sleep"),
        ):
            with self.assertRaisesRegex(
                AssertionError, "input is no longer focused"
            ):
                journey.type_text_verified("Pickup", "AFCON360E2EPickup")

        type_text.assert_not_called()


class RiderSearchSuggestionTests(unittest.TestCase):
    def test_clipped_suggestion_scrolls_inner_panel_then_retries(self) -> None:
        # The live emulator exposed the destination result text but clipped
        # its Pressable bounds. Selection must scroll the nested search panel,
        # then re-resolve the exact target from a fresh accessibility tree.
        root = make_ui_tree(destination_bounds="[173,690][994,682]")
        label = "AFCON360 E2E Destination, Kampala, Uganda"
        with (
            patch.object(
                journey, "tap_text",
                side_effect=[AssertionError("suggestion is clipped"), None],
            ) as tap,
            patch.object(journey, "dump_tree", return_value=root),
            patch.object(journey, "run_adb") as adb,
            patch.object(journey.time, "sleep"),
        ):
            journey.tap_search_result(label, max_swipes=2)

        self.assertEqual(tap.call_count, 2)
        self.assertEqual(tap.call_args_list[0].args, (label,))
        self.assertEqual(tap.call_args_list[1].args, (label,))
        self.assertEqual(tap.call_args_list[0].kwargs, {"timeout": 2})
        self.assertEqual(tap.call_args_list[1].kwargs, {"timeout": 2})
        # [100,300][980,780] is the smallest ScrollView containing Pickup.
        # Do not use a full-screen swipe or coordinates from clipped bounds.
        adb.assert_called_once_with(
            "shell", "input", "swipe", "540", "693", "540", "405", "420"
        )

    def test_search_suggestion_fails_closed_without_inner_scroll_container(self) -> None:
        root = ET.fromstring(
            '<hierarchy><node class="android.widget.EditText" '
            'content-desc="Pickup" focused="false" bounds="[10,10][300,80]" />'
            '</hierarchy>'
        )
        label = "AFCON360 E2E Destination, Kampala, Uganda"
        with (
            patch.object(
                journey, "tap_text",
                side_effect=AssertionError("suggestion is clipped"),
            ) as tap,
            patch.object(journey, "dump_tree", return_value=root),
            patch.object(journey, "run_adb") as adb,
            patch.object(journey.time, "sleep"),
        ):
            with self.assertRaisesRegex(
                AssertionError, "no visible scroll container"
            ):
                journey.tap_search_result(label, max_swipes=2)

        tap.assert_called_once_with(label, timeout=2)
        adb.assert_not_called()


class RiderInputScrollTests(unittest.TestCase):
    def test_scroll_targets_inner_search_panel_not_outer_page(self) -> None:
        root = make_ui_tree(destination_bounds="[173,690][994,682]")
        with (
            patch.object(journey, "run_adb") as adb,
            patch.object(journey.time, "sleep"),
        ):
            self.assertTrue(
                journey.scroll_input_container_into_view("Destination", root)
            )

        adb.assert_called_once_with(
            "shell", "input", "swipe", "540", "693", "540", "405", "420"
        )

    def test_clipped_destination_is_revealed_before_it_is_tapped(self) -> None:
        # The failed emulator's actual UIAutomator tree contained Destination,
        # but clipping produced bottom < top so the field had no valid center.
        before_scroll = make_ui_tree(destination_bounds="[173,690][994,682]")
        after_scroll = make_ui_tree(destination_bounds="[173,510][994,590]")
        focused = make_ui_tree(
            destination_bounds="[173,510][994,590]",
            destination_focused=True,
        )
        tree_sequence = [before_scroll, after_scroll, focused]

        with (
            patch.object(journey, "dump_tree", side_effect=tree_sequence),
            patch.object(journey, "run_adb") as adb,
            patch.object(journey.time, "sleep"),
        ):
            journey.tap_edit_field("Destination", attempts=2)

        commands = [entry.args for entry in adb.call_args_list]
        self.assertIn(
            ("shell", "input", "swipe", "540", "693", "540", "405", "420"),
            commands,
        )
        # Center is derived from the visible bounds [173,510][994,590].
        self.assertIn(("shell", "input", "tap", "583", "550"), commands)

    def test_does_not_swipe_when_no_scrollable_parent_contains_pickup(self) -> None:
        root = ET.fromstring(
            '<hierarchy><node class="android.widget.EditText" '
            'content-desc="Pickup" focused="false" bounds="[10,10][300,80]" />'
            '</hierarchy>'
        )
        with (
            patch.object(journey, "run_adb") as adb,
            patch.object(journey.time, "sleep"),
        ):
            self.assertFalse(
                journey.scroll_input_container_into_view("Destination", root)
            )
        adb.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
