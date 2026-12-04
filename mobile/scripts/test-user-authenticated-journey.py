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


class PageScrollBandTests(unittest.TestCase):
    """Reveal gestures must be measured from the live hierarchy.

    The fixtures below are the UIAutomator bounds recorded by the
    version-compatibility matrix. Screens that reserve a taller bottom inset
    (android-17, android-14) end their scrollable body above 0.82 of the display,
    which is where the fixed-fraction swipe started: the gesture landed on dead
    chrome, the page never moved, and a control that genuinely existed below the
    fold was reported as unreachable.
    """

    # android-17 06-explore.xml / failure-ui-hierarchy.xml (1080x2400).
    ANDROID_17_EXPLORE = (
        '<hierarchy>'
        '<node class="android.widget.ScrollView" scrollable="false" bounds="[0,0][1080,2400]">'
        '<node class="android.widget.ScrollView" scrollable="true" bounds="[0,136][1080,1949]">'
        '<node class="android.widget.Button" content-desc="Discover events and tickets" '
        'clickable="true" enabled="true" bounds="[100,2400][980,2531]" />'
        '</node>'
        '<node class="android.view.View" content-desc="Home" clickable="true" '
        'bounds="[95,2117][231,2232]" />'
        '<node class="android.view.View" resource-id="android:id/navigationBarBackground" '
        'bounds="[0,2274][1080,2400]" />'
        '</node></hierarchy>'
    )
    # android-14 06-explore.xml / failure-ui-hierarchy.xml (1080x1920).
    ANDROID_14_EXPLORE = (
        '<hierarchy>'
        '<node class="android.widget.ScrollView" scrollable="true" bounds="[0,63][1080,1469]">'
        '<node class="android.widget.Button" content-desc="Find and book a stay" '
        'clickable="true" enabled="true" bounds="[100,1616][980,1747]" />'
        '</node>'
        '<node class="android.view.View" content-desc="Home" clickable="true" '
        'bounds="[95,1637][231,1752]" />'
        '<node class="android.view.View" resource-id="android:id/navigationBarBackground" '
        'bounds="[0,1794][1080,1920]" />'
        '</hierarchy>'
    )
    # android-8.0 failure-ui-hierarchy.xml (1080x2400): the rider search card is
    # inset, and the Leaflet map is a WebView that owns its own pan gestures.
    ANDROID_8_RIDE = (
        '<hierarchy>'
        '<node class="android.widget.ScrollView" scrollable="false" bounds="[0,0][1080,2274]">'
        '<node class="android.widget.ScrollView" scrollable="true" bounds="[61,197][1021,2243]" />'
        '<node class="android.webkit.WebView" scrollable="true" bounds="[35,405][1048,2141]" />'
        '</node></hierarchy>'
    )

    def _band(self, xml: str) -> tuple[int, int, int]:
        root = ET.fromstring(xml)
        with (
            patch.object(journey, "run_adb", return_value="Physical size: 1080x2400"),
            patch.object(journey, "dump_tree", return_value=root),
        ):
            return journey.page_scroll_band()

    def test_android_17_band_is_measured_from_the_body(self) -> None:
        # The retired gesture began at 0.82 * 2400 = 1968, below the body.
        self.assertEqual(self._band(self.ANDROID_17_EXPLORE), (540, 136, 1949))

    def test_android_14_band_is_measured_from_the_body(self) -> None:
        # The retired gesture began at 0.82 * 1920 = 1574, below the body.
        self.assertEqual(self._band(self.ANDROID_14_EXPLORE), (540, 63, 1469))

    def test_inset_rails_and_map_webview_are_not_the_page(self) -> None:
        # The 960px rider card and the Leaflet WebView own their own gestures; the
        # full-bleed document is the page scroller.
        self.assertEqual(self._band(self.ANDROID_8_RIDE), (540, 0, 2274))

    def test_band_falls_back_to_display_fractions_without_a_scroller(self) -> None:
        root = ET.fromstring(
            '<hierarchy><node class="android.view.View" bounds="[0,0][1080,2400]" />'
            '</hierarchy>'
        )
        with (
            patch.object(journey, "run_adb", return_value="Physical size: 1080x2400"),
            patch.object(journey, "dump_tree", return_value=root),
        ):
            self.assertEqual(journey.page_scroll_band(), (540, 360, 1920))

    def test_down_gesture_stays_inside_the_measured_band(self) -> None:
        root = ET.fromstring(self.ANDROID_17_EXPLORE)
        with (
            patch.object(journey, "run_adb", return_value="Physical size: 1080x2400") as adb,
            patch.object(journey, "dump_tree", return_value=root),
        ):
            journey.swipe_page_body("down")

        gesture = adb.call_args_list[-1].args
        self.assertEqual(gesture, ("shell", "input", "swipe", "540", "1677", "540", "589", "450"))
        self.assertNotIn("1968", gesture)

    def test_reverse_gesture_mirrors_the_forward_one(self) -> None:
        root = ET.fromstring(self.ANDROID_14_EXPLORE)
        gestures = []
        for direction in ("down", "up"):
            with (
                patch.object(journey, "run_adb", return_value="Physical size: 1080x1920") as adb,
                patch.object(journey, "dump_tree", return_value=root),
            ):
                journey.swipe_page_body(direction)
            gestures.append(adb.call_args_list[-1].args)

        self.assertEqual(gestures[0], ("shell", "input", "swipe", "540", "1258", "540", "414", "450"))
        self.assertEqual(gestures[1], ("shell", "input", "swipe", "540", "414", "540", "1258", "450"))

    def test_unknown_direction_is_rejected(self) -> None:
        root = ET.fromstring(self.ANDROID_14_EXPLORE)
        with (
            patch.object(journey, "run_adb", return_value="Physical size: 1080x1920"),
            patch.object(journey, "dump_tree", return_value=root),
        ):
            with self.assertRaisesRegex(ValueError, "Unknown page swipe direction"):
                journey.swipe_page_body("sideways")


class ExploreNormalizationTests(unittest.TestCase):
    def test_return_to_explore_asserts_only_the_page_header(self) -> None:
        # On shorter viewports the Stays card starts below the fold even at page
        # top, so requiring the header and the Stays CTA in one hierarchy asked
        # for a screen Explore never renders. The scroll-aware tapper reaches the
        # CTA instead.
        with (
            patch.object(journey, "run_adb"),
            patch.object(
                journey, "wait_for_text_scrolling_to_top", return_value=""
            ) as restore,
            patch.object(journey.time, "sleep"),
        ):
            journey.return_to_explore()

        self.assertEqual(restore.call_args.args, ("Make more of the journey.",))


if __name__ == "__main__":
    unittest.main(verbosity=2)
