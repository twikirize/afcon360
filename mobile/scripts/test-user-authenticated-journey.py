#!/usr/bin/env python3
"""Unit tests for the Android authenticated-journey input recovery helpers."""
from __future__ import annotations

import importlib.util
import itertools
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


class UiTreeDumpTimeoutTests(unittest.TestCase):
    def test_reads_fresh_tree_when_adb_times_out_after_dump_completed(self) -> None:
        xml = (
            "<?xml version='1.0' encoding='UTF-8'?>"
            '<hierarchy><node text="Sign out" /></hierarchy>'
        )

        def fake_adb(*args: str, **kwargs: object) -> str:
            if args == ("shell", "rm", "-f", journey.UI_XML):
                return ""
            if args == ("shell", "uiautomator", "dump", journey.UI_XML):
                raise RuntimeError(
                    "adb shell uiautomator dump timed out after 2s: "
                    f"UI hierchary dumped to: {journey.UI_XML}"
                )
            if args == ("shell", "cat", journey.UI_XML):
                return xml
            raise AssertionError(f"Unexpected ADB command: {args!r}")

        with (
            patch.object(journey, "run_adb", side_effect=fake_adb) as adb,
            patch.object(journey.time, "sleep"),
        ):
            root = journey.dump_tree(retries=1, command_timeout=2)

        self.assertEqual(journey.tree_text(root), "Sign out")
        self.assertEqual(adb.call_count, 3)
        self.assertEqual(adb.call_args_list[-1].args, ("shell", "cat", journey.UI_XML))

    def test_does_not_read_stale_tree_when_timeout_does_not_confirm_dump(self) -> None:
        def fake_adb(*args: str, **kwargs: object) -> str:
            if args == ("shell", "rm", "-f", journey.UI_XML):
                return ""
            if args == ("shell", "uiautomator", "dump", journey.UI_XML):
                raise RuntimeError(
                    "adb shell uiautomator dump timed out after 2s: no output"
                )
            raise AssertionError(f"Unexpected ADB command after unconfirmed timeout: {args!r}")

        with (
            patch.object(journey, "run_adb", side_effect=fake_adb) as adb,
            patch.object(journey.time, "sleep"),
        ):
            with self.assertRaisesRegex(RuntimeError, "timed out after 2s"):
                journey.dump_tree(retries=1, command_timeout=2)

        self.assertEqual(adb.call_count, 2)


class AndroidOtaDnsReadinessTests(unittest.TestCase):
    def test_waits_for_two_dns_resolutions_before_app_launch(self) -> None:
        output = "PING u.expo.dev (203.0.113.10) 56(84) bytes of data."
        with (
            patch.object(journey, "run_adb", side_effect=[output, output]) as adb,
            patch.object(journey.time, "monotonic", side_effect=[0.0, 0.0, 2.0]),
            patch.object(journey.time, "sleep"),
        ):
            address = journey.wait_for_android_hostname_resolution(
                "u.expo.dev",
                timeout=10,
                stable_checks=2,
            )

        self.assertEqual(address, "203.0.113.10")
        self.assertEqual(adb.call_count, 2)
        self.assertEqual(
            adb.call_args_list[0].args,
            ("shell", "ping", "-c", "1", "-W", "2", "u.expo.dev"),
        )
        self.assertEqual(adb.call_args_list[0].kwargs, {"check": False, "timeout": 8})

    def test_transient_dns_failure_retries_until_hostname_resolves(self) -> None:
        output = "PING u.expo.dev (203.0.113.10) 56(84) bytes of data."
        with (
            patch.object(
                journey,
                "run_adb",
                side_effect=["ping: bad address 'u.expo.dev'", output, output],
            ) as adb,
            patch.object(journey.time, "monotonic", side_effect=[0.0, 0.0, 2.0, 4.0]),
            patch.object(journey.time, "sleep"),
        ):
            address = journey.wait_for_android_hostname_resolution(
                "u.expo.dev",
                timeout=10,
                stable_checks=2,
            )

        self.assertEqual(address, "203.0.113.10")
        self.assertEqual(adb.call_count, 3)

    def test_dns_never_ready_fails_as_infrastructure_not_app_success(self) -> None:
        from tempfile import TemporaryDirectory

        with (
            TemporaryDirectory() as temp_dir,
            patch.object(journey, "EVIDENCE", Path(temp_dir)),
            patch.object(journey, "run_adb", return_value="ping: bad address 'u.expo.dev'"),
            patch.object(journey.time, "monotonic", side_effect=[0.0, 0.0, 2.0]),
            patch.object(journey.time, "sleep"),
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "ANDROID_TEST_INFRA_FAILURE.*could not resolve.*u\\.expo\\.dev",
            ):
                journey.wait_for_android_hostname_resolution(
                    "u.expo.dev",
                    timeout=1,
                    stable_checks=2,
                )
            self.assertTrue((Path(temp_dir) / "ota-dns-readiness.txt").is_file())


class DashboardBundleGateTests(unittest.TestCase):
    def test_current_pr_bundle_must_expose_dashboard_tab(self) -> None:
        journey.require_current_dashboard_tab(
            "THE WORLD, OPEN TO YOU\nDashboard\nExplore\nWallet\nAccount"
        )

    def test_stale_embedded_activity_bundle_is_rejected(self) -> None:
        with self.assertRaisesRegex(
            AssertionError,
            "Stale embedded JavaScript bundle detected.*Activity",
        ):
            journey.require_current_dashboard_tab(
                "THE WORLD, OPEN TO YOU\nHome\nActivity\nExplore\nWallet\nAccount"
            )

    def test_missing_dashboard_never_uses_old_activity_tab_position(self) -> None:
        root = ET.fromstring(
            '<hierarchy>'
            '<node class="android.view.View" content-desc="Home" clickable="true" '
            'enabled="true" bounds="[95,2180][231,2295]" />'
            '<node class="android.view.View" content-desc="Activity" clickable="true" '
            'enabled="true" bounds="[294,2180][446,2295]" />'
            '</hierarchy>'
        )
        with (
            patch.object(journey, "run_adb", return_value="Physical size: 1080x2400") as adb,
            patch.object(journey, "dump_tree", return_value=root),
            patch.object(journey.time, "monotonic", side_effect=[0.0, 0.0, 0.0, 2.0]),
            patch.object(journey.time, "sleep"),
        ):
            with self.assertRaisesRegex(
                AssertionError,
                "Dashboard tab label is absent; refusing positional fallback",
            ):
                journey.tap_text("Dashboard", timeout=1, allow_tab_bar=True)

        self.assertFalse(
            any(call.args[1:3] == ("input", "tap") for call in adb.call_args_list),
            "A missing Dashboard label must never tap the legacy Activity slot by coordinates.",
        )


class LauncherAnrRecoveryTests(unittest.TestCase):
    def test_resumed_activity_parser_supports_current_android_format(self) -> None:
        dump = (
            "topResumedActivity=ActivityRecord{abc u0 "
            "space.pamoja.afcon360.user.preview/.MainActivity t8}\\n"
        )
        self.assertIn(journey.PACKAGE, journey.resumed_activity_from_dump(dump))

    def test_resumed_activity_parser_supports_legacy_android_format(self) -> None:
        dump = (
            "mResumedActivity: ActivityRecord{abc u0 "
            "space.pamoja.afcon360.user.preview/.MainActivity t8}\\n"
        )
        self.assertIn(journey.PACKAGE, journey.resumed_activity_from_dump(dump))

    def test_resumed_activity_parser_does_not_claim_launcher_is_pamoja(self) -> None:
        dump = (
            "topResumedActivity=ActivityRecord{abc u0 "
            "com.google.android.apps.nexuslauncher/.NexusLauncherActivity t7}\\n"
        )
        self.assertNotIn(journey.PACKAGE, journey.resumed_activity_from_dump(dump))

    def test_focused_window_parser_extracts_pamoja_package(self) -> None:
        dump = (
            "  mCurrentFocus=Window{cd9c157 u0 "
            "space.pamoja.afcon360.user.preview/"
            "space.pamoja.afcon360.user.preview.MainActivity}\n"
        )
        self.assertEqual(
            journey.focused_window_package_from_dump(dump),
            journey.PACKAGE,
        )

    def test_focused_window_parser_supports_modern_android_ime_input_target(self) -> None:
        dump = (
            "  imeInputTarget in display# 0 Window{98fc2fd u0 "
            "com.google.android.apps.nexuslauncher/"
            "com.google.android.apps.nexuslauncher.NexusLauncherActivity}\n"
        )
        self.assertIn("imeInputTarget", journey.focused_window_line(dump))
        self.assertEqual(
            journey.focused_window_package_from_dump(dump),
            "com.google.android.apps.nexuslauncher",
        )

    def test_focused_input_window_parser_supports_input_manager_focus_list(self) -> None:
        dump = (
            "FocusedWindows:\n"
            "  displayId=0, name='Window{abc u0 "
            "com.android.launcher3/com.android.launcher3.Launcher}', "
            "displayId=0\n"
        )
        line = journey.focused_input_window_line(dump)
        self.assertIn("Window{abc", line)
        self.assertEqual(
            journey._focused_package_from_line(line),
            "com.android.launcher3",
        )

    def test_focused_input_window_parser_supports_component_only_name(self) -> None:
        dump = (
            "FocusedWindows:\n"
            "  displayId=0, name='com.android.launcher3/"
            "com.android.launcher3.Launcher'\n"
        )
        line = journey.focused_input_window_line(dump)
        self.assertIn("name=", line)
        self.assertEqual(
            journey._focused_package_from_line(line),
            "com.android.launcher3",
        )

    def test_focused_window_parser_extracts_system_dialog_package(self) -> None:
        dump = "  mCurrentFocus=Window{abc u0 android/android.app.Dialog}\n"
        self.assertEqual(journey.focused_window_package_from_dump(dump), "android")
        self.assertTrue(journey.android_error_dialog_has_focus(dump))

    def test_resolves_home_package_without_assuming_pixel_launcher(self) -> None:
        output = (
            "priority=0 preferredOrder=0 match=0x108000 specificIndex=-1 "
            "isDefault=true\n"
            "com.android.launcher3/.Launcher\n"
        )
        with patch.object(journey, "run_adb", return_value=output) as adb:
            package = journey.resolve_android_home_package()

        self.assertEqual(package, "com.android.launcher3")
        adb.assert_called_once_with(
            "shell", "pm", "resolve-activity", "--brief",
            "-a", "android.intent.action.MAIN",
            "-c", "android.intent.category.HOME",
            check=False,
            timeout=20,
        )

    def test_resolves_legacy_android_home_from_the_resumed_home_task(self) -> None:
        launcher = "com.google.android.apps.nexuslauncher"
        package_manager_help = (
            "Package Manager shell help\n"
            "pm clear: deletes all data associated with a package.\n"
            "Options:\n"
        )
        activity_dump = (
            "ACTIVITY MANAGER ACTIVITIES (dumpsys activity activities)\n"
            "  Stack #0:\n"
            "    * TaskRecord{f68db4c #5 "
            "I=com.google.android.apps.nexuslauncher/.NexusLauncherActivity U=0 StackId=0 sz=1}\n"
            "      intent={act=android.intent.action.MAIN "
            "cat=[android.intent.category.HOME] flg=0x10000100 "
            "cmp=com.google.android.apps.nexuslauncher/.NexusLauncherActivity}\n"
            "      realActivity=com.google.android.apps.nexuslauncher/.NexusLauncherActivity\n"
            "      * Hist #0: ActivityRecord{f19113b u0 "
            "com.google.android.apps.nexuslauncher/.NexusLauncherActivity t5}\n"
            "          state=RESUMED stopped=false\n"
            "          mActivityType=HOME_ACTIVITY_TYPE\n"
            "  mResumedActivity: ActivityRecord{f19113b u0 "
            "com.google.android.apps.nexuslauncher/.NexusLauncherActivity t5}\n"
        )
        with patch.object(
            journey,
            "run_adb",
            side_effect=[package_manager_help, activity_dump],
        ) as adb:
            package = journey.resolve_android_home_package()

        self.assertEqual(package, launcher)
        self.assertEqual(adb.call_count, 2)
        self.assertEqual(
            adb.call_args_list[1].args,
            ("shell", "dumpsys", "activity", "activities"),
        )

    def test_resolves_modern_android_home_from_the_resumed_home_task(self) -> None:
        launcher = "com.google.android.apps.nexuslauncher"
        package_manager_help = "Package Manager shell help\nOptions:\n"
        activity_dump = (
            "ACTIVITY MANAGER ACTIVITIES (dumpsys activity activities)\n"
            "Display #0 (activities from top to bottom):\n"
            "  * Task{ab4f15b #9 type=home A=10153:com.google.android.apps.nexuslauncher U=0 visible=true}\n"
            "    topResumedActivity=ActivityRecord{2d9d2d1 u0 "
            "com.google.android.apps.nexuslauncher/.NexusLauncherActivity t9}\n"
            "    * Hist #0: ActivityRecord{2d9d2d1 u0 "
            "com.google.android.apps.nexuslauncher/.NexusLauncherActivity t9}\n"
            "      Intent { act=android.intent.action.MAIN "
            "cat=[android.intent.category.HOME] "
            "cmp=com.google.android.apps.nexuslauncher/.NexusLauncherActivity }\n"
            "      mActivityType=home\n"
            "  mResumedActivity: ActivityRecord{2d9d2d1 u0 "
            "com.google.android.apps.nexuslauncher/.NexusLauncherActivity t9}\n"
        )
        with patch.object(
            journey,
            "run_adb",
            side_effect=[package_manager_help, activity_dump],
        ) as adb:
            package = journey.resolve_android_home_package()

        self.assertEqual(package, launcher)
        self.assertEqual(adb.call_count, 2)

    def test_does_not_resolve_a_modern_standard_task_as_android_home(self) -> None:
        package_manager_help = "Package Manager shell help\nOptions:\n"
        activity_dump = (
            "ACTIVITY MANAGER ACTIVITIES (dumpsys activity activities)\n"
            "  * Task{ab4f15b #9 type=standard A=10174:space.pamoja.afcon360.user.preview U=0 visible=true}\n"
            "    topResumedActivity=ActivityRecord{2d9d2d1 u0 "
            "space.pamoja.afcon360.user.preview/.MainActivity t9}\n"
            "    * Hist #0: ActivityRecord{2d9d2d1 u0 "
            "space.pamoja.afcon360.user.preview/.MainActivity t9}\n"
            "      Intent { act=android.intent.action.MAIN "
            "cat=[android.intent.category.LAUNCHER] "
            "cmp=space.pamoja.afcon360.user.preview/.MainActivity }\n"
            "      mActivityType=standard\n"
            "  mResumedActivity: ActivityRecord{2d9d2d1 u0 "
            "space.pamoja.afcon360.user.preview/.MainActivity t9}\n"
        )
        with patch.object(
            journey,
            "run_adb",
            side_effect=[package_manager_help, activity_dump],
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "no resumed task explicitly identified as HOME",
            ):
                journey.resolve_android_home_package()

    def test_does_not_resolve_an_arbitrary_resumed_app_as_android_home(self) -> None:
        package_manager_help = "Package Manager shell help\nOptions:\n"
        activity_dump = (
            "ACTIVITY MANAGER ACTIVITIES (dumpsys activity activities)\n"
            "    * TaskRecord{abc #7 I=space.pamoja.afcon360.user.preview/.MainActivity}\n"
            "      intent={act=android.intent.action.MAIN "
            "cat=[android.intent.category.LAUNCHER] "
            "cmp=space.pamoja.afcon360.user.preview/.MainActivity}\n"
            "      realActivity=space.pamoja.afcon360.user.preview/.MainActivity\n"
            "      * Hist #0: ActivityRecord{def u0 "
            "space.pamoja.afcon360.user.preview/.MainActivity t7}\n"
            "          state=RESUMED stopped=false\n"
            "          mActivityType=STANDARD\n"
            "  mResumedActivity: ActivityRecord{def u0 "
            "space.pamoja.afcon360.user.preview/.MainActivity t7}\n"
        )
        with patch.object(
            journey,
            "run_adb",
            side_effect=[package_manager_help, activity_dump],
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "no resumed task explicitly identified as HOME",
            ):
                journey.resolve_android_home_package()

    def test_home_readiness_requires_resumed_activity_and_focused_window(self) -> None:
        launcher = "com.android.launcher3"
        activity = (
            "topResumedActivity=ActivityRecord{abc u0 "
            "com.android.launcher3/.Launcher t7}\n"
        )
        window = (
            "  mCurrentFocus=Window{abc u0 "
            "com.android.launcher3/com.android.launcher3.Launcher}\n"
        )
        with (
            patch.object(journey, "run_adb", side_effect=[activity, window, activity, window]),
            patch.object(journey.time, "monotonic", return_value=0.0),
            patch.object(journey.time, "sleep"),
        ):
            ready, resumed, focused = journey.wait_for_android_home_stability(
                launcher,
                timeout=10,
                stable_checks=2,
            )

        self.assertTrue(ready)
        self.assertIn(launcher, resumed)
        self.assertIn(launcher, focused)

    def test_launcher_readiness_restarts_only_the_resolved_home_package(self) -> None:
        launcher = "com.android.launcher3"
        initial = (
            False,
            "topResumedActivity=ActivityRecord{abc u0 "
            "com.android.launcher3/.Launcher t7}",
            "mCurrentFocus=Window{abc u0 android/android.app.Dialog}",
        )
        recovered = (
            True,
            "topResumedActivity=ActivityRecord{def u0 "
            "com.android.launcher3/.Launcher t7}",
            "mCurrentFocus=Window{def u0 "
            "com.android.launcher3/com.android.launcher3.Launcher}",
        )
        with (
            patch.object(journey, "HOME_LAUNCHER_PACKAGE", ""),
            patch.object(journey, "resolve_android_home_package", return_value=launcher),
            patch.object(
                journey, "wait_for_android_home_stability",
                side_effect=[initial, recovered],
            ) as stable,
            patch.object(journey, "run_adb") as adb,
            patch.object(journey.time, "sleep"),
        ):
            result = journey.wait_for_android_launcher_ready(
                initial_timeout=1,
                recovery_timeout=2,
                stable_checks=2,
            )
            # Assert before patch.object restores the original module global.
            self.assertEqual(journey.HOME_LAUNCHER_PACKAGE, launcher)

        self.assertEqual(result, launcher)
        self.assertEqual(
            stable.call_args_list,
            [
                unittest.mock.call(launcher, timeout=1, stable_checks=2),
                unittest.mock.call(launcher, timeout=2, stable_checks=2),
            ],
        )
        self.assertEqual(
            adb.call_args_list,
            [
                unittest.mock.call(
                    "shell", "am", "force-stop", launcher,
                    check=False,
                    timeout=20,
                ),
                unittest.mock.call(
                    "shell", "am", "start", "-W",
                    "-a", "android.intent.action.MAIN",
                    "-c", "android.intent.category.HOME",
                    check=False,
                    timeout=45,
                ),
            ],
        )

    def test_home_readiness_uses_input_manager_when_window_dump_omits_focus(self) -> None:
        launcher = "com.android.launcher3"
        activity = (
            "topResumedActivity=ActivityRecord{abc u0 "
            "com.android.launcher3/.Launcher t7}\n"
        )
        no_window_focus = "WINDOW MANAGER WINDOWS (dumpsys window windows)\n"
        focused_input = (
            "FocusedWindows:\n"
            "  displayId=0, name='Window{abc u0 "
            "com.android.launcher3/com.android.launcher3.Launcher}', "
            "displayId=0\n"
        )
        with (
            patch.object(
                journey,
                "run_adb",
                side_effect=[
                    activity, no_window_focus, focused_input,
                    activity, no_window_focus, focused_input,
                ],
            ) as adb,
            patch.object(journey.time, "monotonic", side_effect=[0.0, 0.0, 0.0]),
            patch.object(journey.time, "sleep"),
        ):
            ready, resumed, focused = journey.wait_for_android_home_stability(
                launcher,
                timeout=10,
                stable_checks=2,
            )

        self.assertTrue(ready)
        self.assertIn(launcher, resumed)
        self.assertIn(launcher, focused)
        self.assertEqual(
            [call.args[:3] for call in adb.call_args_list],
            [
                ("shell", "dumpsys", "activity"),
                ("shell", "dumpsys", "window"),
                ("shell", "dumpsys", "input"),
                ("shell", "dumpsys", "activity"),
                ("shell", "dumpsys", "window"),
                ("shell", "dumpsys", "input"),
            ],
        )

    def test_home_readiness_rejects_resumed_launcher_without_focused_window(self) -> None:
        launcher = "com.android.launcher3"
        activity = (
            "topResumedActivity=ActivityRecord{abc u0 "
            "com.android.launcher3/.Launcher t7}\n"
        )
        window = (
            "  mCurrentFocus=Window{abc u0 "
            "space.pamoja.afcon360.user.preview/"
            "space.pamoja.afcon360.user.preview.MainActivity}\n"
        )
        with (
            patch.object(journey, "run_adb", side_effect=[activity, window]),
            patch.object(journey.time, "monotonic", side_effect=[0.0, 0.0, 2.0]),
            patch.object(journey.time, "sleep"),
        ):
            ready, _, focused = journey.wait_for_android_home_stability(
                launcher,
                timeout=1,
                stable_checks=2,
            )

        self.assertFalse(ready)
        self.assertIn(journey.PACKAGE, focused)

    def test_native_android_anr_dialog_requires_platform_title_and_wait_action(self) -> None:
        dialog = ET.fromstring(
            '<hierarchy><node package="android" class="android.widget.TextView" '
            'resource-id="android:id/alertTitle" '
            'text="Launcher isn&#39;t responding" />'
            '<node package="android" class="android.widget.Button" '
            'resource-id="android:id/aerr_wait" text="Wait" '
            'clickable="true" enabled="true" /></hierarchy>'
        )
        self.assertTrue(journey.is_android_anr_dialog(dialog))

        incomplete = ET.fromstring(
            '<hierarchy><node package="android" class="android.widget.TextView" '
            'text="Launcher isn&#39;t responding" /></hierarchy>'
        )
        self.assertFalse(journey.is_android_anr_dialog(incomplete))

    def test_last_anr_must_match_the_resolved_home_package(self) -> None:
        with (
            patch.object(journey, "HOME_LAUNCHER_PACKAGE", "com.android.launcher3"),
            patch.object(
                journey, "run_adb",
                return_value="packageName=com.android.launcher3 processName=com.android.launcher3",
            ) as adb,
        ):
            self.assertTrue(journey.last_anr_belongs_to_home_package())

        adb.assert_called_once_with(
            "shell", "dumpsys", "activity", "lastanr",
            check=False,
            timeout=20,
        )

    def test_anr_for_an_unrelated_app_is_not_treated_as_home_launcher_anr(self) -> None:
        with (
            patch.object(journey, "HOME_LAUNCHER_PACKAGE", "com.android.launcher3"),
            patch.object(
                journey, "run_adb",
                return_value="packageName=com.example.other processName=com.example.other",
            ),
        ):
            self.assertFalse(journey.last_anr_belongs_to_home_package())

    def test_wait_ignores_stale_launcher_anr_hierarchy_when_pamoja_has_focus(self) -> None:
        stale_dialog = ET.fromstring(
            '<hierarchy><node package="android" class="android.widget.TextView" '
            'resource-id="android:id/alertTitle" '
            'text="Pixel Launcher isn&#39;t responding" />'
            '<node package="android" class="android.widget.Button" '
            'resource-id="android:id/aerr_wait" text="Wait" '
            'clickable="true" enabled="true" /></hierarchy>'
        )
        wallet = ET.fromstring(
            '<hierarchy><node package="space.pamoja.afcon360.user.preview" '
            'class="android.widget.TextView" '
            'text="Power Your Payments with Our Wallet" /></hierarchy>'
        )
        # Match the API 33 failure evidence: Window Manager exposed this
        # through imeInputTarget rather than mCurrentFocus/mFocusedWindow.
        focused_pamoja = (
            "imeInputTarget in display# 0 Window{cd9c157 u0 "
            "space.pamoja.afcon360.user.preview/"
            "space.pamoja.afcon360.user.preview.MainActivity}\n"
        )
        with (
            patch.object(journey, "HOME_LAUNCHER_PACKAGE", "com.google.android.apps.nexuslauncher"),
            patch.object(journey, "dump_tree", side_effect=[stale_dialog, wallet]),
            patch.object(journey, "run_adb", return_value=focused_pamoja) as adb,
            patch.object(journey, "tap_text") as tap,
            patch.object(journey.time, "sleep"),
        ):
            observed = journey.wait_for_text(
                "Power Your Payments with Our Wallet",
                timeout=5,
                label="signed-out Wallet guest page",
            )

        self.assertIn("Power Your Payments with Our Wallet", observed)
        adb.assert_called_once_with(
            "shell", "dumpsys", "window", "windows",
            check=False,
            timeout=20,
        )
        tap.assert_not_called()

    def test_wait_dismisses_only_a_focused_home_launcher_anr_dialog(self) -> None:
        stale_dialog = ET.fromstring(
            '<hierarchy><node package="android" class="android.widget.TextView" '
            'resource-id="android:id/alertTitle" '
            'text="Pixel Launcher isn&#39;t responding" />'
            '<node package="android" class="android.widget.Button" '
            'resource-id="android:id/aerr_wait" text="Wait" '
            'clickable="true" enabled="true" /></hierarchy>'
        )
        wallet = ET.fromstring(
            '<hierarchy><node package="space.pamoja.afcon360.user.preview" '
            'class="android.widget.TextView" '
            'text="Power Your Payments with Our Wallet" /></hierarchy>'
        )
        focused_system_dialog = (
            "mCurrentFocus=Window{abc u0 android/android.app.Dialog}\n"
        )
        last_anr = "packageName=com.google.android.apps.nexuslauncher processName=com.google.android.apps.nexuslauncher"
        with (
            patch.object(journey, "HOME_LAUNCHER_PACKAGE", "com.google.android.apps.nexuslauncher"),
            patch.object(journey, "dump_tree", side_effect=[stale_dialog, wallet]),
            patch.object(journey, "run_adb", side_effect=[focused_system_dialog, last_anr]),
            patch.object(
                journey, "require_user_app_foreground",
                return_value=("3178", "topResumedActivity=space.pamoja.afcon360.user.preview/.MainActivity"),
            ),
            patch.object(journey, "tap_text") as tap,
            patch.object(journey.time, "sleep"),
        ):
            observed = journey.wait_for_text(
                "Power Your Payments with Our Wallet",
                timeout=5,
                label="signed-out Wallet guest page",
            )

        self.assertIn("Power Your Payments with Our Wallet", observed)
        tap.assert_called_once_with("Wait", timeout=4)

    def test_wait_does_not_dismiss_an_unrelated_system_app_anr(self) -> None:
        unrelated_dialog = ET.fromstring(
            '<hierarchy><node package="android" class="android.widget.TextView" '
            'resource-id="android:id/alertTitle" '
            'text="Another app isn&#39;t responding" />'
            '<node package="android" class="android.widget.Button" '
            'resource-id="android:id/aerr_wait" text="Wait" '
            'clickable="true" enabled="true" /></hierarchy>'
        )
        wallet = ET.fromstring(
            '<hierarchy><node package="space.pamoja.afcon360.user.preview" '
            'class="android.widget.TextView" '
            'text="Power Your Payments with Our Wallet" /></hierarchy>'
        )
        focused_system_dialog = (
            "mCurrentFocus=Window{abc u0 android/android.app.Dialog}\n"
        )
        unrelated_last_anr = "packageName=com.example.other processName=com.example.other"
        with (
            patch.object(journey, "HOME_LAUNCHER_PACKAGE", "com.android.launcher3"),
            patch.object(journey, "dump_tree", side_effect=[unrelated_dialog, wallet]),
            patch.object(journey, "run_adb", side_effect=[focused_system_dialog, unrelated_last_anr]),
            patch.object(journey, "require_user_app_foreground") as foreground,
            patch.object(journey, "tap_text") as tap,
            patch.object(journey.time, "sleep"),
        ):
            observed = journey.wait_for_text(
                "Power Your Payments with Our Wallet",
                timeout=5,
                label="signed-out Wallet guest page",
            )

        self.assertIn("Power Your Payments with Our Wallet", observed)
        foreground.assert_not_called()
        tap.assert_not_called()

    def test_recovery_requires_live_pamoja_process_and_pamoja_foreground(self) -> None:
        resumed = (
            "topResumedActivity=ActivityRecord{abc u0 "
            "space.pamoja.afcon360.user.preview/.MainActivity t8}\\n"
        )
        with patch.object(journey, "run_adb", side_effect=["3178", resumed]) as adb:
            pid, activity = journey.require_user_app_foreground()

        self.assertEqual(pid, "3178")
        self.assertIn(journey.PACKAGE, activity)
        self.assertEqual(
            adb.call_args_list[0].args,
            ("shell", "pidof", journey.PACKAGE),
        )
        self.assertEqual(
            adb.call_args_list[1].args,
            ("shell", "dumpsys", "activity", "activities"),
        )

    def test_recovery_refuses_when_launcher_is_foreground(self) -> None:
        launcher = (
            "topResumedActivity=ActivityRecord{abc u0 "
            "com.google.android.apps.nexuslauncher/.NexusLauncherActivity t7}\\n"
        )
        with patch.object(journey, "run_adb", side_effect=["3178", launcher]):
            with self.assertRaisesRegex(AssertionError, "Pamoja is not the top-resumed Activity"):
                journey.require_user_app_foreground()

    def test_recovery_refuses_when_pamoja_process_is_gone(self) -> None:
        with patch.object(journey, "run_adb", return_value=""):
            with self.assertRaisesRegex(AssertionError, "process is no longer running"):
                journey.require_user_app_foreground()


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
            patch.object(journey.time, "monotonic", side_effect=[0.0, 0.0, 0.0]),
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
            patch.object(journey.time, "monotonic", side_effect=[0.0, 0.0, 0.0, 13.0]),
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
        self.assertEqual(tap.call_args_list[0].kwargs, {"timeout": 8})
        self.assertEqual(tap.call_args_list[1].kwargs, {"timeout": 8})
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

        tap.assert_called_once_with(label, timeout=8)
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



class AndroidStatusBarSafeAreaTests(unittest.TestCase):
    WINDOW_DUMP = """Window #7 Window{3d033e9 u0 StatusBar}:
  mOwnerUid=10021 mShowToOwnerOnly=false package=com.android.systemui appop=NONE
  mAttrs=WM.LayoutParams{(0,0)(fillx63) gr=#30 sim=#10 ty=2000}
  Requested w=1080 h=63
  mFrame=[0,0][1080,63] last=[0,0][1080,63]
Window #6 Window{d9a2fa8 u0 KeyguardScrim}:
  mFrame=[0,0][1080,1920] last=[0,0][1080,1920]
"""

    @staticmethod
    def trigger(top: int) -> ET.Element:
        return ET.fromstring(
            '<node class="android.widget.Button" '
            'content-desc="Open workspace navigation" clickable="true" '
            f'enabled="true" bounds="[42,{top}][158,{top + 73}]" />'
        )

    def test_status_bar_parser_reads_the_legacy_physical_window_frame(self) -> None:
        self.assertEqual(
            journey.status_bar_window_frame(self.WINDOW_DUMP),
            (0, 0, 1080, 63),
        )

    def test_status_bar_parser_does_not_guess_when_window_is_missing(self) -> None:
        self.assertIsNone(
            journey.status_bar_window_frame("Window #2 Window{abc u0 KeyguardScrim}:")
        )

    def test_rejects_header_control_overlapped_by_legacy_status_bar(self) -> None:
        with (
            patch.object(
                journey,
                "run_adb",
                side_effect=["24", self.WINDOW_DUMP],
            ) as adb,
        ):
            with self.assertRaisesRegex(
                AssertionError,
                "Android safe-area regression.*y=0px.*bottom y=63px",
            ):
                journey.require_android_control_below_status_bar(
                    self.trigger(0),
                    label="Open workspace navigation",
                )
        self.assertEqual(adb.call_count, 2)
        self.assertEqual(
            adb.call_args_list[1].args,
            ("shell", "dumpsys", "window", "windows"),
        )

    def test_accepts_header_control_below_legacy_status_bar(self) -> None:
        with patch.object(
            journey,
            "run_adb",
            side_effect=["24", self.WINDOW_DUMP],
        ):
            journey.require_android_control_below_status_bar(
                self.trigger(92),
                label="Open workspace navigation",
            )

    def test_fails_closed_when_legacy_status_bar_geometry_is_unavailable(self) -> None:
        with patch.object(
            journey,
            "run_adb",
            side_effect=["24", "Window #2 Window{abc u0 KeyguardScrim}:"],
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "ANDROID_TEST_INFRA_FAILURE.*could not resolve.*StatusBar",
            ):
                journey.require_android_control_below_status_bar(
                    self.trigger(92),
                    label="Open workspace navigation",
                )

    def test_does_not_assume_legacy_window_format_on_newer_android(self) -> None:
        with patch.object(journey, "run_adb", return_value="36") as adb:
            journey.require_android_control_below_status_bar(
                self.trigger(0),
                label="Open workspace navigation",
            )
        adb.assert_called_once_with(
            "shell", "getprop", "ro.build.version.sdk", timeout=10
        )


class DrawerNavigationScrollTests(unittest.TestCase):
    def test_drawer_scroll_stays_inside_scrollable_drawer(self) -> None:
        root = ET.fromstring(
            '<hierarchy>'
            '<node class="android.view.ViewGroup" bounds="[0,0][322,1920]">'
            '<node class="android.widget.Button" content-desc="Close navigation" '
            'clickable="true" enabled="true" bounds="[250,12][300,62]" />'
            '<node class="android.widget.ScrollView" scrollable="true" '
            'bounds="[0,192][286,1840]" />'
            '</node>'
            '</hierarchy>'
        )
        with (
            patch.object(
                journey,
                "run_adb",
                return_value="Physical size: 1080x2400",
            ) as adb,
            patch.object(journey, "dump_tree", return_value=root),
        ):
            journey.swipe_drawer_navigation("down")

        self.assertEqual(
            adb.call_args_list[1].args,
            ("shell", "input", "swipe", "143", "1560", "143", "567", "450"),
        )

    def test_drawer_scroll_fails_closed_without_an_open_drawer_panel(self) -> None:
        # A page ScrollView can exist behind a modal drawer. Without the
        # drawer's own close control, the helper must not gesture on that page.
        root = ET.fromstring(
            '<hierarchy>'
            '<node class="android.widget.ScrollView" scrollable="true" '
            'bounds="[0,192][286,1840]" />'
            '</hierarchy>'
        )
        with (
            patch.object(
                journey,
                "run_adb",
                return_value="Physical size: 1080x2400",
            ) as adb,
            patch.object(journey, "dump_tree", return_value=root),
        ):
            with self.assertRaisesRegex(AssertionError, "Refusing to swipe the page behind it"):
                journey.swipe_drawer_navigation("down")
        adb.assert_called_once_with("shell", "wm", "size")


    def test_drawer_navigation_chooses_drawer_wallet_not_primary_tab_wallet(self) -> None:
        # The workspace drawer and the persistent bottom bar intentionally
        # share visible labels. Drawer navigation must never tap the lower
        # primary-tab duplicate when last=True is used by the emulator journey.
        root = ET.fromstring(
            '<hierarchy>'
            '<node class="android.view.ViewGroup" bounds="[0,0][748,2400]">'
            '<node class="android.widget.Button" content-desc="Close navigation" '
            'clickable="true" enabled="true" bounds="[615,191][710,286]" />'
            '<node class="android.widget.ScrollView" scrollable="true" '
            'bounds="[37,370][711,2185]">'
            '<node class="android.widget.Button" content-desc="Wallet" '
            'clickable="true" enabled="true" bounds="[37,746][711,869]" />'
            '</node>'
            '</node>'
            '<node class="android.view.View" content-desc="Wallet" '
            'clickable="true" enabled="true" bounds="[638,2180][774,2295]" />'
            '</hierarchy>'
        )
        with (
            patch.object(
                journey,
                "run_adb",
                return_value="Physical size: 1080x2400",
            ) as adb,
            patch.object(journey, "dump_tree", return_value=root),
            patch.object(journey.time, "monotonic", side_effect=[0.0, 0.0, 0.0]),
            patch.object(journey.time, "sleep"),
        ):
            journey.tap_text(
                "Wallet",
                last=True,
                allow_drawer_navigation=True,
            )

        self.assertEqual(
            adb.call_args_list[-1].args,
            ("shell", "input", "tap", "374", "807"),
        )


class TapTextScrollingRecoveryTests(unittest.TestCase):
    def test_transient_drawer_ui_tree_timeout_retries_without_swiping(self) -> None:
        transient_snapshot_failure = AssertionError(
            "Could not find tappable Android UI text: 'Events'. "
            "RuntimeError: adb shell uiautomator dump timed out after 1s"
        )
        with (
            patch.object(
                journey,
                "tap_text",
                side_effect=[transient_snapshot_failure, None],
            ) as tap,
            patch.object(journey, "swipe_drawer_navigation") as swipe,
            patch.object(journey.time, "sleep"),
        ):
            journey.tap_text_scrolling(
                "Events",
                allow_drawer_navigation=True,
                max_swipes=4,
            )

        self.assertEqual(tap.call_count, 2)
        self.assertEqual(tap.call_args_list[0].kwargs["timeout"], 8)
        self.assertEqual(tap.call_args_list[1].kwargs["timeout"], 8)
        swipe.assert_not_called()

    def test_drawer_scrolls_only_after_a_fresh_hierarchy_misses_target(self) -> None:
        missing_target = AssertionError(
            "Could not find tappable Android UI text: 'Events'."
        )
        with (
            patch.object(
                journey,
                "tap_text",
                side_effect=[missing_target, None],
            ) as tap,
            patch.object(journey, "swipe_drawer_navigation") as swipe,
            patch.object(journey.time, "sleep"),
        ):
            journey.tap_text_scrolling(
                "Events",
                allow_drawer_navigation=True,
                max_swipes=1,
            )

        self.assertEqual(tap.call_count, 2)
        self.assertEqual(tap.call_args_list[0].kwargs["timeout"], 8)
        swipe.assert_called_once_with("down", anchor_label="Events")


    def test_non_drawer_more_page_control_uses_long_observation_window(self) -> None:
        transient_snapshot_failure = AssertionError(
            "Could not find tappable Android UI text: 'Version and updates'. "
            "RuntimeError: adb shell uiautomator dump timed out after 1s"
        )
        with (
            patch.object(
                journey,
                "tap_text",
                side_effect=[transient_snapshot_failure, None],
            ) as tap,
            patch.object(journey, "swipe_page_body") as swipe,
            patch.object(journey, "swipe_drawer_navigation") as drawer_swipe,
            patch.object(journey.time, "sleep"),
        ):
            journey.tap_text_scrolling("Version and updates", max_swipes=2)

        self.assertEqual(tap.call_count, 2)
        self.assertEqual(tap.call_args_list[0].kwargs["timeout"], 8)
        self.assertEqual(tap.call_args_list[1].kwargs["timeout"], 8)
        swipe.assert_not_called()
        drawer_swipe.assert_not_called()


class UiHierarchyCommandTimeoutTests(unittest.TestCase):
    def test_short_tap_timeout_does_not_round_adb_dump_down_to_one_second(self) -> None:
        root = ET.fromstring(
            '<hierarchy><node class="android.widget.Button" '
            'text="Version and updates" clickable="true" enabled="true" '
            'bounds="[100,100][900,200]" /></hierarchy>'
        )

        def fake_adb(*args: str, **kwargs: object) -> str:
            if args == ("shell", "wm", "size"):
                return "Physical size: 1080x2400"
            return ""

        with (
            patch.object(journey, "run_adb", side_effect=fake_adb),
            patch.object(journey, "dump_tree", return_value=root) as dump,
            patch.object(journey.time, "monotonic", side_effect=[0.0, 0.0, 0.1]),
            patch.object(journey.time, "sleep"),
        ):
            journey.tap_text("Version and updates", timeout=2)

        self.assertEqual(dump.call_args.kwargs["command_timeout"], 2)


class TapSearchResultRecoveryTests(unittest.TestCase):
    def test_geo_result_snapshot_timeout_retries_without_scrolling(self) -> None:
        transient_snapshot_failure = AssertionError(
            "Could not find tappable Android UI text: "
            "'AFCON360 E2E Pickup, Kampala, Uganda'. "
            "RuntimeError: adb shell uiautomator dump timed out after 2s"
        )
        with (
            patch.object(
                journey,
                "tap_text",
                side_effect=[transient_snapshot_failure, None],
            ) as tap,
            patch.object(journey, "dump_tree") as dump,
            patch.object(journey, "scroll_input_container_into_view") as scroll,
            patch.object(journey.time, "sleep"),
        ):
            journey.tap_search_result("AFCON360 E2E Pickup, Kampala, Uganda")

        self.assertEqual(tap.call_count, 2)
        self.assertEqual(tap.call_args_list[0].kwargs["timeout"], 8)
        self.assertEqual(tap.call_args_list[1].kwargs["timeout"], 8)
        dump.assert_not_called()
        scroll.assert_not_called()

    def test_geo_result_scrolls_only_after_fresh_hierarchy_misses_target(self) -> None:
        actual_miss = AssertionError(
            "Could not find tappable Android UI text: 'AFCON360 E2E Pickup, Kampala, Uganda'."
        )
        root = ET.fromstring("<hierarchy />")
        with (
            patch.object(journey, "tap_text", side_effect=[actual_miss, None]) as tap,
            patch.object(journey, "dump_tree", return_value=root) as dump,
            patch.object(
                journey, "scroll_input_container_into_view", return_value=True
            ) as scroll,
            patch.object(journey.time, "sleep"),
        ):
            journey.tap_search_result(
                "AFCON360 E2E Pickup, Kampala, Uganda",
                max_swipes=1,
            )

        self.assertEqual(tap.call_count, 2)
        self.assertEqual(tap.call_args_list[0].kwargs["timeout"], 8)
        dump.assert_called_once_with()
        scroll.assert_called_once_with("place suggestion", root)

    def test_destination_chip_snapshot_timeout_retries_without_scrolling(self) -> None:
        transient_snapshot_failure = AssertionError(
            "Could not find tappable Android UI text: 'Kampala'. "
            "RuntimeError: adb shell uiautomator dump timed out after 2s"
        )
        with (
            patch.object(
                journey,
                "tap_text",
                side_effect=[transient_snapshot_failure, None],
            ) as tap,
            patch.object(journey, "dump_tree") as dump,
            patch.object(journey, "scroll_input_container_into_view") as scroll,
            patch.object(journey.time, "sleep"),
        ):
            journey.tap_suggestion_chip("Kampala")

        self.assertEqual(tap.call_count, 2)
        self.assertEqual(tap.call_args_list[0].kwargs["timeout"], 8)
        self.assertEqual(tap.call_args_list[1].kwargs["timeout"], 8)
        dump.assert_not_called()
        scroll.assert_not_called()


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


class WorkspaceSafeAreaProviderTests(unittest.TestCase):
    def test_user_root_provides_safe_area_metrics_to_workspace_headers(self) -> None:
        mobile_root = Path(__file__).resolve().parents[1]
        root_layout = (mobile_root / "apps/user/app/_layout.tsx").read_text(encoding="utf-8")
        workspace_shell = (
            mobile_root / "apps/user/src/components/workspace/UserWorkspaceShell.tsx"
        ).read_text(encoding="utf-8")
        workspace_home = (
            mobile_root / "apps/user/src/components/workspace/WorkspaceHomeView.tsx"
        ).read_text(encoding="utf-8")

        self.assertIn(
            'from "react-native-safe-area-context"',
            root_layout,
            "Safe-area context must be mounted by the User app root.",
        )
        self.assertIn("<SafeAreaProvider initialMetrics={initialWindowMetrics}>", root_layout)
        self.assertLess(root_layout.index("<SafeAreaProvider"), root_layout.index("<Stack"))
        self.assertLess(root_layout.index("<Stack"), root_layout.index("</SafeAreaProvider>"))
        self.assertIn("const insets = useSafeAreaInsets();", workspace_shell)
        self.assertIn("getEffectiveTopInset(insets.top)", workspace_shell)
        self.assertIn("topInset={topInset}", workspace_shell)
        self.assertIn("const insets = useSafeAreaInsets();", workspace_home)
        self.assertIn("getEffectiveTopInset(insets.top)", workspace_home)
        self.assertIn("{ paddingTop: topInset + 10 }", workspace_home)
        mobile_ui = (mobile_root / "packages/ui/src/index.tsx").read_text(encoding="utf-8")
        self.assertIn("StatusBar.currentHeight", mobile_ui)
        self.assertIn("Math.max(0, safeAreaTop, statusBarHeight)", mobile_ui)
        self.assertIn("export function SafeAreaFrame", mobile_ui)
        menu_start = workspace_home.index('accessibilityLabel="Open workspace navigation"')
        menu_pressable = workspace_home[menu_start:menu_start + 240]
        self.assertIn("hitSlop={10}", menu_pressable)


class WorkspaceNavigationRetryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.open_trigger = ET.fromstring(
            '<hierarchy><node class="android.widget.Button" '
            'content-desc="Open workspace navigation" clickable="true" '
            'enabled="true" bounds="[42,89][158,205]" /></hierarchy>'
        )
        self.drawer_open = ET.fromstring(
            '<hierarchy><node class="android.widget.Button" '
            'content-desc="Close navigation" clickable="true" '
            'enabled="true" bounds="[20,40][90,100]" /></hierarchy>'
        )

    def test_retries_a_missed_tap_only_while_the_real_trigger_remains_openable(self) -> None:
        with (
            patch.object(journey, "dump_tree", return_value=self.open_trigger),
            patch.object(journey, "tap_text") as tap,
            patch.object(
                journey,
                "wait_for_workspace_drawer_state",
                side_effect=[("", self.open_trigger), ("Close navigation", self.drawer_open)],
            ) as observe,
            patch.object(journey.time, "monotonic", return_value=10.0),
            patch.object(journey.time, "sleep"),
        ):
            result = journey.open_workspace_navigation(timeout=25)

        self.assertEqual(result, "Close navigation")
        self.assertEqual(tap.call_count, 2)
        self.assertEqual(
            tap.call_args_list,
            [
                unittest.mock.call("Open workspace navigation", timeout=4),
                unittest.mock.call("Open workspace navigation", timeout=4),
            ],
        )
        self.assertEqual(observe.call_args_list, [unittest.mock.call(10), unittest.mock.call(10)])
        self.assertTrue(
            all(call.args[0] == "Open workspace navigation" for call in tap.call_args_list),
            "A retry must invoke the actual menu control, not a guessed coordinate.",
        )

    def test_drawer_still_fails_when_bounded_retries_do_not_open_it(self) -> None:
        with (
            patch.object(journey, "dump_tree", return_value=self.open_trigger),
            patch.object(journey, "tap_text") as tap,
            patch.object(
                journey,
                "wait_for_workspace_drawer_state",
                return_value=("", self.open_trigger),
            ) as observe,
            patch.object(journey.time, "monotonic", return_value=10.0),
            patch.object(journey.time, "sleep"),
        ):
            with self.assertRaisesRegex(
                AssertionError,
                "Timed out waiting for workspace navigation drawer opened.*Close navigation",
            ):
                journey.open_workspace_navigation(timeout=15)

        self.assertEqual(tap.call_count, 2)
        self.assertEqual(observe.call_count, 2)

    def test_does_not_retry_when_a_fresh_hierarchy_no_longer_has_an_enabled_trigger(self) -> None:
        disabled_trigger = ET.fromstring(
            '<hierarchy><node class="android.widget.Button" '
            'content-desc="Open workspace navigation" clickable="true" '
            'enabled="false" bounds="[42,89][158,205]" /></hierarchy>'
        )
        with (
            patch.object(journey, "dump_tree", return_value=self.open_trigger),
            patch.object(journey, "tap_text") as tap,
            patch.object(
                journey,
                "wait_for_workspace_drawer_state",
                return_value=("", disabled_trigger),
            ),
            patch.object(journey.time, "monotonic", return_value=10.0),
            patch.object(journey.time, "sleep"),
        ):
            with self.assertRaises(AssertionError):
                journey.open_workspace_navigation(timeout=25)

        tap.assert_called_once_with("Open workspace navigation", timeout=4)

    def test_drawer_state_requires_close_navigation_not_the_open_trigger(self) -> None:
        with (
            patch.object(journey, "dump_tree", side_effect=[self.open_trigger, self.drawer_open]) as dump,
            patch.object(journey.time, "monotonic", return_value=0.0),
            patch.object(journey.time, "sleep"),
        ):
            state, tree = journey.wait_for_workspace_drawer_state(timeout=2)

        self.assertIn("Close navigation", state)
        self.assertIs(tree, self.drawer_open)
        self.assertEqual(dump.call_count, 2)

    def test_drawer_observer_recovers_from_transient_uiautomator_snapshot_failures(self) -> None:
        with (
            patch.object(
                journey,
                "dump_tree",
                side_effect=[
                    RuntimeError("uiautomator dump timed out while attaching"),
                    RuntimeError("uiautomator accessibility service restarted"),
                    self.drawer_open,
                ],
            ) as dump,
            patch.object(journey.time, "monotonic", return_value=0.0),
            patch.object(journey.time, "sleep"),
        ):
            state, tree = journey.wait_for_workspace_drawer_state(timeout=10)

        self.assertIn("Close navigation", state)
        self.assertIs(tree, self.drawer_open)
        self.assertEqual(dump.call_count, 3)
        self.assertEqual(dump.call_args_list[0].kwargs["command_timeout"], 8)


class RestoredDashboardAccountHeaderTests(unittest.TestCase):
    def test_waits_for_the_real_account_header_action_before_tapping(self) -> None:
        with (
            patch.object(journey, "visible_text", return_value="Home content"),
            patch.object(journey, "tap_text") as tap,
            patch.object(
                journey, "wait_for_text_scrolling_to_top",
                side_effect=["Open Account\\nTHE WORLD, OPEN TO YOU", "Your account."],
            ) as wait,
        ):
            result = journey.open_dashboard_account(
                label="restored Dashboard Account after process death"
            )

        self.assertEqual(result, "Your account.")
        tap.assert_any_call("Home", last=True, allow_tab_bar=True)
        tap.assert_any_call("Open Account")
        self.assertEqual(
            wait.call_args_list[0].args,
            ("Open Account", "THE WORLD, OPEN TO YOU", "Make every"),
            "The header control itself must be visible before the test opens Account.",
        )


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


def make_location_prompt_tree(
    *,
    precise_checked: bool | None = True,
    apostrophe: str = "\u2019",
    uppercase_buttons: bool = False,
) -> ET.Element:
    """Rebuild Android's location sheet exactly as UIAutomator reported it.

    Bounds, classes, clickable/checked flags and the curly apostrophe are copied
    from the real GrantPermissionsActivity dump captured by the failed CI job on
    a pixel_7 / API 36 emulator. Only the focused window is dumped, so the rider
    card is absent from this hierarchy: that is the whole reason an unhandled
    sheet reads as a missing Pickup field.

    ``uppercase_buttons`` reproduces the API 34 and API 37 dumps, where the same
    three buttons are reported fully capitalised. The accuracy row stays
    title-cased because that is how those releases report it too.
    """
    cap = (lambda value: value.upper()) if uppercase_buttons else (lambda value: value)
    deny_label = f"Don{apostrophe}t allow"
    accuracy = ""
    if precise_checked is not None:
        accuracy = (
            f'<node class="android.widget.RadioButton" text="Precise" '
            f'clickable="true" enabled="true" checkable="true" '
            f'checked="{"true" if precise_checked else "false"}" '
            f'bounds="[157,921][498,1334]" />'
            '<node class="android.widget.RadioButton" text="Approximate" '
            'clickable="true" enabled="true" checkable="true" '
            'checked="false" bounds="[582,921][923,1334]" />'
        )
    return ET.fromstring(
        "<hierarchy>"
        '<node class="android.widget.TextView" '
        f'text="Allow AFCON360 Preview to access this device{apostrophe}s location?" '
        'clickable="false" enabled="true" bounds="[133,725][947,858]" />'
        + accuracy
        + '<node class="android.widget.Button" '
        f'text="{cap("While using the app")}" '
        'clickable="true" enabled="true" bounds="[133,1402][947,1549]" />'
        '<node class="android.widget.Button" '
        f'text="{cap("Only this time")}" '
        'clickable="true" enabled="true" bounds="[133,1559][947,1706]" />'
        '<node class="android.widget.Button" '
        f'text="{cap(deny_label)}" '
        'clickable="true" enabled="true" bounds="[133,1716][947,1863]" />'
        "</hierarchy>"
    )


def make_rider_rest_tree() -> ET.Element:
    """A fragment of the resting booking card the journey asserts."""
    return ET.fromstring(
        '<hierarchy><node class="android.widget.EditText" text="Search pickup" '
        'content-desc="Pickup" clickable="true" enabled="true" '
        'bounds="[170,380][900,470]" /></hierarchy>'
    )


def clock_that_stops_after(ticks: int):
    """Return a monotonic() stand-in that advances once the wait has polled.

    The tail repeats forever, so a helper that polls one more or one fewer time
    than expected reaches the deadline instead of raising StopIteration.
    """
    values = itertools.chain(
        itertools.repeat(0.0, ticks),
        itertools.repeat(10_000.0),
    )
    return lambda: next(values)


class RiderLocationPromptTests(unittest.TestCase):
    """The rider screen's first-use location sheet must be driven, not dodged."""

    def test_location_is_not_pre_granted_before_launch(self) -> None:
        # `pm grant` before launch answers the sheet without ever showing it, so
        # the journey would silently stop covering the first-use permission flow
        # that RideScreen deliberately implements. Guard the replacement.
        self.assertFalse(hasattr(journey, "grant_ride_location_permission"))

    def test_a_plain_screen_is_not_mistaken_for_the_permission_sheet(self) -> None:
        root = make_rider_rest_tree()
        self.assertFalse(journey.location_prompt_is_visible(root))
        with patch.object(journey, "run_adb") as adb:
            self.assertFalse(journey.resolve_android_location_prompt(root))
        adb.assert_not_called()

    def test_another_apps_permission_sheet_is_not_treated_as_location(self) -> None:
        # The AOSP keyboard contacts prompt is denied by its own handler; a
        # location-only matcher must never claim it.
        root = ET.fromstring(
            '<hierarchy><node class="android.widget.TextView" '
            'text="Allow Android Keyboard (AOSP) to access your contacts?" '
            'clickable="false" bounds="[100,700][900,800]" /></hierarchy>'
        )
        self.assertFalse(journey.location_prompt_is_visible(root))

    def test_curly_apostrophe_sheet_is_detected_despite_ascii_mismatch(self) -> None:
        # The real dump spells device’s with U+2019; an ASCII-only comparison
        # used to be the difference between a handled sheet and a timeout.
        self.assertTrue(
            journey.location_prompt_is_visible(make_location_prompt_tree())
        )
        self.assertTrue(
            journey.location_prompt_is_visible(
                make_location_prompt_tree(apostrophe="'")
            )
        )

    def test_capitalised_grant_buttons_are_still_found(self) -> None:
        # CI proved the regression: android-14 and android-17 report the very same
        # sheet as WHILE USING THE APP / ONLY THIS TIME / DON’T ALLOW. A
        # case-sensitive matcher saw a visible sheet with no grant control and
        # failed the journey on two of fourteen Android levels.
        caps = make_location_prompt_tree(uppercase_buttons=True)
        self.assertTrue(journey.location_prompt_is_visible(caps))
        self.assertEqual(
            journey.find_prompt_control(caps, "While using the app").attrib["bounds"],
            "[133,1402][947,1549]",
        )
        self.assertEqual(
            journey.find_prompt_control(caps, "WHILE USING THE APP").attrib["bounds"],
            "[133,1402][947,1549]",
        )

    def test_folded_case_matching_stays_exact_rather_than_substring(self) -> None:
        # Lowercasing must not turn "ALLOW" into a match for "DON’T ALLOW":
        # tapping deny would fail the GEO leg on every Android level at once.
        caps = make_location_prompt_tree(uppercase_buttons=True)
        self.assertIsNone(journey.find_prompt_control(caps, "ALLOW"))
        self.assertEqual(
            journey.find_prompt_control(caps, "DON’T ALLOW").attrib["bounds"],
            "[133,1716][947,1863]",
        )
        # The one-time grant is a real, tappable control: the matcher finds it, and
        # it is the resolver's label set that refuses to tap it.
        self.assertIsNotNone(journey.find_prompt_control(caps, "Only this time"))
        self.assertNotIn("Only this time", journey.LOCATION_ALLOW_LABELS)

    def test_capitalised_sheet_is_driven_to_a_grant(self) -> None:
        caps = make_location_prompt_tree(uppercase_buttons=True)
        gone = make_rider_rest_tree()
        with (
            patch.object(journey, "run_adb") as adb,
            patch.object(journey, "dump_tree", side_effect=[caps, gone]),
            patch.object(journey, "save_screen"),
            patch.object(journey.time, "sleep"),
        ):
            self.assertTrue(journey.resolve_android_location_prompt(caps))

        # Precise is already checked, so exactly one tap lands on the
        # while-in-use button: centre of [133,1402][947,1549].
        self.assertEqual(
            [entry.args for entry in adb.call_args_list],
            [("shell", "input", "tap", "540", "1475")],
        )

    def test_precise_default_is_answered_while_using_the_app_at_measured_bounds(self) -> None:
        dialog = make_location_prompt_tree(precise_checked=True)
        gone = make_rider_rest_tree()
        with (
            patch.object(journey, "run_adb") as adb,
            patch.object(journey, "dump_tree", side_effect=[dialog, gone]),
            patch.object(journey, "save_screen"),
            patch.object(journey.time, "sleep"),
        ):
            self.assertTrue(journey.resolve_android_location_prompt(dialog))

        # Already checked, so Precise is left alone and only the grant is tapped:
        # centre of [133,1402][947,1549].
        self.assertEqual(
            [entry.args for entry in adb.call_args_list],
            [("shell", "input", "tap", "540", "1475")],
        )

    def test_approximate_default_is_switched_to_precise_before_granting(self) -> None:
        dialog = make_location_prompt_tree(precise_checked=False)
        confirmed = make_location_prompt_tree(precise_checked=True)
        gone = make_rider_rest_tree()
        with (
            patch.object(journey, "run_adb") as adb,
            patch.object(
                journey, "dump_tree", side_effect=[confirmed, confirmed, gone]
            ),
            patch.object(journey, "save_screen"),
            patch.object(journey.time, "sleep"),
        ):
            self.assertTrue(journey.resolve_android_location_prompt(dialog))

        # Centre of the Precise radio [157,921][498,1334], then the grant.
        self.assertEqual(
            [entry.args for entry in adb.call_args_list],
            [
                ("shell", "input", "tap", "327", "1127"),
                ("shell", "input", "tap", "540", "1475"),
            ],
        )

    def test_sheet_without_an_accuracy_row_grants_directly(self) -> None:
        # Older Android images ask the same question with no Precise/Approximate
        # row, so a missing selector must not be reported as a missing control.
        dialog = make_location_prompt_tree(precise_checked=None)
        gone = make_rider_rest_tree()
        with (
            patch.object(journey, "run_adb") as adb,
            patch.object(journey, "dump_tree", side_effect=[dialog, gone]),
            patch.object(journey, "save_screen"),
            patch.object(journey.time, "sleep"),
        ):
            self.assertTrue(journey.resolve_android_location_prompt(dialog))

        self.assertEqual(
            [entry.args for entry in adb.call_args_list],
            [("shell", "input", "tap", "540", "1475")],
        )

    def test_never_taps_only_this_time_or_deny(self) -> None:
        # "Only this time" lets the grant lapse mid-journey and "Don't allow"
        # breaks the GEO flow. Both are real, tappable controls on the sheet, so
        # the guard has to be the label set rather than a lucky absence.
        dialog = make_location_prompt_tree()
        self.assertEqual(
            journey.find_prompt_control(dialog, "Only this time").attrib["bounds"],
            "[133,1559][947,1706]",
        )
        self.assertEqual(
            journey.find_prompt_control(dialog, "Don\u2019t allow").attrib["bounds"],
            "[133,1716][947,1863]",
        )
        # The same control is found whichever apostrophe the call site typed.
        self.assertEqual(
            journey.find_prompt_control(dialog, "Don't allow").attrib["bounds"],
            "[133,1716][947,1863]",
        )
        for forbidden in ("Only this time", "Allow this time only", "Deny"):
            self.assertNotIn(forbidden, journey.LOCATION_ALLOW_LABELS)

    def test_a_sheet_offering_only_a_one_time_grant_fails_closed(self) -> None:
        # Silently accepting "Only this time" would pass this stage and then
        # re-raise the sheet on top of a later fare or status assertion, so an
        # image that exposes no while-in-use grant must stop the journey here.
        one_time_only = ET.fromstring(
            "<hierarchy>"
            '<node class="android.widget.TextView" '
            'text="Allow AFCON360 Preview to access this device\u2019s location?" '
            'clickable="false" bounds="[133,725][947,858]" />'
            '<node class="android.widget.Button" text="Only this time" '
            'clickable="true" enabled="true" bounds="[133,1559][947,1706]" />'
            "</hierarchy>"
        )
        with (
            patch.object(journey, "run_adb") as adb,
            patch.object(journey, "dump_tree", return_value=one_time_only),
            patch.object(journey, "save_screen"),
            patch.object(journey.time, "sleep"),
        ):
            with self.assertRaisesRegex(AssertionError, "no tappable"):
                journey.resolve_android_location_prompt(one_time_only)
        adb.assert_not_called()

    def test_fails_closed_when_the_sheet_survives_the_grant(self) -> None:
        dialog = make_location_prompt_tree()
        with (
            patch.object(journey, "run_adb"),
            patch.object(journey, "dump_tree", return_value=dialog),
            patch.object(journey, "save_screen"),
            patch.object(journey.time, "sleep"),
            patch.object(journey.time, "monotonic", side_effect=clock_that_stops_after(2)),
        ):
            with self.assertRaisesRegex(
                AssertionError, "remained visible after"
            ):
                journey.resolve_android_location_prompt(dialog, dismiss_timeout=8)

    def test_wait_resolves_the_sheet_then_asserts_the_real_rider_screen(self) -> None:
        # This is the exact CI shape: the rider card is present in the app but
        # unreadable while the sheet owns the focused window.
        dialog = make_location_prompt_tree()
        state = {"granted": False}

        def fake_dump():
            return make_rider_rest_tree() if state["granted"] else dialog

        def fake_adb(*args):
            if args[:3] == ("shell", "input", "tap") and args[4] == "1475":
                state["granted"] = True
            return ""

        with (
            patch.object(journey, "dump_tree", side_effect=fake_dump),
            patch.object(journey, "run_adb", side_effect=fake_adb),
            patch.object(journey, "save_screen"),
            patch.object(journey.time, "sleep"),
        ):
            text = journey.wait_for_text(
                "Pickup",
                timeout=20,
                label="current AFCON360 rider request screen",
                resolve_location_prompt=True,
            )

        self.assertTrue(state["granted"])
        self.assertIn("Pickup", text)

    def test_other_waits_never_touch_a_permission_sheet(self) -> None:
        # Opt-in only: Home, Wallet and Account assertions must not start tapping
        # system dialogs, which would mask an app that really lost its screen.
        dialog = make_location_prompt_tree()
        with (
            patch.object(journey, "dump_tree", return_value=dialog),
            patch.object(journey, "run_adb") as adb,
            patch.object(journey, "save_screen"),
            patch.object(journey.time, "sleep"),
            patch.object(journey.time, "monotonic", side_effect=clock_that_stops_after(4)),
        ):
            with self.assertRaisesRegex(AssertionError, "Timed out waiting for"):
                journey.wait_for_text("Pickup", timeout=20, label="rider screen")

        adb.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
