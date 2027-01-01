#!/usr/bin/env python3
"""Disposable-CI Android UI journey for the AFCON360 User APK.

The test account and backend exist only in the workflow's fresh PostgreSQL/Redis
services. No production account, payment, booking, or financial write is used.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

PACKAGE = "space.pamoja.afcon360.user.preview"
APK_PATH = os.environ.get("AFCON360_USER_E2E_APK", "mobile-e2e-evidence/user-e2e.apk")

USERNAME = os.environ.get("AFCON360_E2E_USERNAME", "native_e2e_user")
EMAIL = os.environ.get("AFCON360_E2E_EMAIL", "native-e2e@afcon360.test")
PASSWORD = os.environ.get("AFCON360_E2E_PASSWORD", "NativeE2ePassword2026")
EVIDENCE = Path(os.environ.get("AFCON360_E2E_EVIDENCE_DIR", "mobile-e2e-evidence"))
UI_XML = "/sdcard/afcon360-user-e2e-ui.xml"

PROGRESS = EVIDENCE / "journey-progress.json"
LAUNCHER_ANR_MAX_RECOVERIES = 4
HOME_LAUNCHER_PACKAGE = ""


def mark_stage(stage: str) -> None:
    """Persist completed stages and wall-clock timestamps for backend correlation."""
    progress = {"completed_stages": [], "stage_timestamps": {}}
    if PROGRESS.is_file():
        try:
            loaded = json.loads(PROGRESS.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                progress.update(loaded)
        except (OSError, ValueError, TypeError):
            pass
    completed = list(progress.get("completed_stages", []))
    if stage not in completed:
        completed.append(stage)
    timestamps = progress.get("stage_timestamps", {})
    if not isinstance(timestamps, dict):
        timestamps = {}
    timestamps[stage] = time.time()
    progress.update({
        "completed_stages": completed,
        "stage_timestamps": timestamps,
        "last_completed_stage": stage,
    })
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    PROGRESS.write_text(json.dumps(progress, indent=2) + "\n", encoding="utf-8")


def auth_logout_request_count() -> int | None:
    """Count server-confirmed mobile logout requests in the isolated E2E log."""
    request_log = os.environ.get("AFCON360_E2E_REQUEST_LOG")
    if not request_log:
        return None
    try:
        rows = Path(request_log).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return None

    count = 0
    for row in rows:
        fields = row.split("\t")
        if (
            len(fields) >= 3
            and fields[1].strip().upper() == "POST"
            and fields[2].strip().split("?", 1)[0]
            == "/api/mobile/v1/auth/logout"
        ):
            count += 1
    return count


def assert_no_new_auth_logout_requests(before: int | None, label: str) -> None:
    """Prove a workspace menu selection did not revoke its authenticated session."""
    if before is None:
        return
    after = auth_logout_request_count()
    if after is None:
        return
    if after > before:
        raise AssertionError(
            f"Selecting workspace drawer item {label!r} unexpectedly issued "
            f"{after - before} POST /api/mobile/v1/auth/logout request(s)."
        )
    print(
        f"PASS: workspace drawer item {label!r} did not issue an auth logout request.",
        flush=True,
    )


def run_adb(
    *args: str,
    check: bool = True,
    capture: bool = True,
    timeout: int = 120,
) -> str:
    try:
        result = subprocess.run(
            ["adb", *args], check=False, text=True,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.STDOUT if capture else None,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as error:
        output = error.stdout or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", errors="replace")
        raise RuntimeError(
            f"adb {' '.join(args[:4])} timed out after {timeout}s: "
            f"{str(output)[-2000:]}"
        ) from error

    output = result.stdout or ""
    if check and result.returncode:
        raise RuntimeError(f"adb {' '.join(args[:4])} failed ({result.returncode}): {output[-2000:]}")
    return output


def dump_tree(retries: int = 4, command_timeout: int = 15) -> ET.Element:
    """Read a fresh UI hierarchy, retrying transient Android UIAutomator bridge failures.

    Older emulator images can briefly return "null root node" even while the
    app's Activity is visible and rendering. Retry those snapshot failures, but
    still fail the test if no valid hierarchy can be obtained after the bounded
    retry window. Never reuse an old UI tree.
    """
    last_error = "Android did not return a UI hierarchy."
    for attempt in range(1, retries + 1):
        run_adb("shell", "rm", "-f", UI_XML, check=False)
        try:
            result = run_adb(
                "shell", "uiautomator", "dump", UI_XML,
                check=False, timeout=command_timeout,
            )
        except RuntimeError as error:
            # adb can hit its local command deadline after the emulator has
            # already written the requested hierarchy. run_adb preserves the
            # command's partial stdout on timeout; accept this path only when
            # that output explicitly confirms the fresh file was written.
            diagnostic = str(error)
            if "timed out after" not in diagnostic.casefold() or "dumped to:" not in diagnostic.casefold():
                raise
            result = diagnostic
            print(
                "ANDROID_UI_TREE_DUMP_COMPLETED_AFTER_ADB_TIMEOUT: the fresh "
                "hierarchy file was reported written; reading that exact file.",
                flush=True,
            )
        if "dumped to:" not in result.lower():
            last_error = (
                "Android did not create a fresh UI hierarchy: "
                + result[-1000:]
            )
        else:
            raw = run_adb("shell", "cat", UI_XML, check=False, timeout=command_timeout)
            start = raw.find("<?xml")
            if start < 0:
                last_error = (
                    "Fresh Android UI hierarchy was not readable: "
                    + raw[-1000:]
                )
            else:
                try:
                    return ET.fromstring(raw[start:])
                except ET.ParseError as error:
                    last_error = f"Fresh Android UI hierarchy was not valid XML: {error}"

        if attempt < retries:
            print(
                "ANDROID_UI_TREE_RETRY: "
                f"snapshot attempt {attempt}/{retries} failed; retrying: "
                + last_error.replace("\\n", " ")[:500],
                flush=True,
            )
            time.sleep(min(0.5 * attempt, 1.5))

    raise RuntimeError(
        f"Android could not produce a fresh UI hierarchy after {retries} attempts: "
        + last_error[-1000:]
    )


def node_value(node: ET.Element) -> str:
    return " ".join(
        value for value in (node.attrib.get("text", ""), node.attrib.get("content-desc", ""))
        if value
    )


def tree_text(root: ET.Element) -> str:
    return "\n".join(filter(None, (node_value(node) for node in root.iter("node"))))


def visible_text() -> str:
    return tree_text(dump_tree())


def require_current_dashboard_tab(home_text: str) -> None:
    """Reject a cached embedded bundle that predates the PR's Dashboard tabs."""
    if "Dashboard" in home_text:
        return
    visible_legacy_tab = "Activity" if "Activity" in home_text else "Dashboard label absent"
    raise AssertionError(
        "Stale embedded JavaScript bundle detected before the authenticated journey: "
        "the PR requires a visible Dashboard tab, but the launched APK shows "
        f"{visible_legacy_tab}. The current-source E2E APK must be rebuilt or its "
        "compatible update loaded; refusing to continue with positional tab taps."
    )


def resumed_activity_from_dump(activity_dump: str) -> str:
    """Return Android's currently resumed Activity across old and new API formats."""
    lines = activity_dump.splitlines()
    for marker in ("topResumedActivity=", "mResumedActivity:"):
        for line in lines:
            if marker in line:
                value = line.split(marker, 1)[1].strip()
                if value and value.casefold() not in {"null", "none"}:
                    return value
    return ""


def focused_window_line(window_dump: str) -> str:
    """Return Window Manager's focused-window/input-target record across API formats."""
    lines = window_dump.splitlines()
    for marker in ("mCurrentFocus=", "mFocusedWindow="):
        for line in lines:
            if marker in line:
                return line.split(marker, 1)[1].strip()

    # Recent Android emulator images may omit mCurrentFocus/mFocusedWindow from
    # dumpsys window windows while still exposing the active input target. This
    # is the actual target record seen in API 36 evidence:
    # imeInputTarget in display# 0 Window{... u0 package/activity}.
    for line in lines:
        if "imeInputTarget in display" in line:
            return line.strip()
    return ""


def _focused_package_from_line(line: str) -> str:
    # Window Manager can include a user handle ("u0 package/activity"),
    # whereas InputDispatcher commonly emits the owning component directly.
    user_handle = re.search(
        r"\bu\d+\s+([A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*)(?:/|(?=\s|\}))",
        line,
    )
    if user_handle:
        return user_handle.group(1)
    component = re.search(
        r"\b([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*)/[A-Za-z0-9_.$]+",
        line,
    )
    return component.group(1) if component else ""


def focused_window_package_from_dump(window_dump: str) -> str:
    """Extract the package that owns the current focused Android window."""
    return _focused_package_from_line(focused_window_line(window_dump))


def focused_input_window_line(input_dump: str) -> str:
    """Return InputManager's focused input window across Android dump formats."""
    lines = input_dump.splitlines()
    for index, line in enumerate(lines):
        if not re.search(r"\bfocused\s*windows?\s*[:=]", line, re.IGNORECASE):
            continue
        for candidate in [line, *lines[index + 1:index + 8]]:
            if (
                "name=" in candidate
                and "<none>" not in candidate.casefold()
                and (
                    "Window{" in candidate
                    or re.search(
                        r"\b[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*/[A-Za-z0-9_.$]+",
                        candidate,
                    )
                )
            ):
                return candidate.strip()
    return ""


def android_error_dialog_has_focus(window_dump: str) -> bool:
    """Require the system error dialog itself to own input focus before tapping it."""
    line = focused_window_line(window_dump)
    package = focused_window_package_from_dump(window_dump)
    return (
        package == "android"
        or "application error" in line.casefold()
    )


def is_android_anr_dialog(root: ET.Element) -> bool:
    """Recognize Android's native App-Not-Responding dialog accessibility structure."""
    has_anr_title = any(
        node.attrib.get("resource-id") == "android:id/alertTitle"
        and "isn't responding" in node.attrib.get("text", "").casefold()
        for node in root.iter("node")
    )
    has_wait_action = any(
        node.attrib.get("resource-id") == "android:id/aerr_wait"
        and node.attrib.get("text", "").strip().casefold() == "wait"
        and node.attrib.get("clickable", "").casefold() == "true"
        and node.attrib.get("enabled", "").casefold() == "true"
        for node in root.iter("node")
    )
    return has_anr_title and has_wait_action


def last_anr_belongs_to_home_package() -> bool:
    """Return whether Android's recorded last ANR belongs to the resolved HOME app."""
    if not HOME_LAUNCHER_PACKAGE:
        return False
    last_anr = run_adb(
        "shell", "dumpsys", "activity", "lastanr",
        check=False,
        timeout=20,
    )
    last_anr_packages = re.findall(
        r"(?m)\bpackageName=([A-Za-z0-9_.]+)",
        last_anr,
    )
    return bool(last_anr_packages and last_anr_packages[0] == HOME_LAUNCHER_PACKAGE)


def home_package_from_activity_dump(activity_dump: str) -> str:
    """Resolve HOME from the resumed HOME task on Android versions with older pm shells."""
    resumed = resumed_activity_from_dump(activity_dump)
    component = re.search(
        r"\bu\d+\s+([A-Za-z0-9_.]+)/([A-Za-z0-9_.$]+)",
        resumed,
    )
    if not component:
        return ""

    package, activity = component.groups()
    resumed_component = f"{package}/{activity}"

    # Android 7/8 report TaskRecord; newer ActivityManager versions report Task.
    # Require the resumed component, HOME intent category and explicit HOME task
    # type to occur in the same task block. Never infer HOME from an app task.
    task_records = re.split(r"(?m)^\s*\*?\s*Task(?:Record)?\{", activity_dump)
    for task in task_records:
        if resumed_component not in task:
            continue
        if "android.intent.category.HOME" not in task:
            continue
        home_activity_type = (
            "HOME_ACTIVITY_TYPE" in task
            or re.search(r"\bmActivityType\s*=\s*home\b", task, re.IGNORECASE)
            or re.search(r"\btype=home\b", task, re.IGNORECASE)
        )
        if home_activity_type:
            return package
    return ""


def resolve_android_home_package() -> str:
    """Resolve HOME via Package Manager, with a verified ActivityManager fallback."""
    result = run_adb(
        "shell", "pm", "resolve-activity", "--brief",
        "-a", "android.intent.action.MAIN",
        "-c", "android.intent.category.HOME",
        check=False,
        timeout=20,
    )
    components = re.findall(
        r"(?m)^\s*([A-Za-z0-9_.]+)/([A-Za-z0-9_.$]+)\s*$",
        result,
    )
    if components:
        return components[-1][0]

    # Older Android package-manager shells may emit command help instead of
    # a resolved component. Recover only from the currently resumed Activity
    # when its containing task explicitly declares the HOME intent/type.
    activity_dump = run_adb(
        "shell", "dumpsys", "activity", "activities",
        check=False,
        timeout=20,
    )
    home_package = home_package_from_activity_dump(activity_dump)
    if home_package:
        print(
            "ANDROID_HOME_RESOLVED_FROM_ACTIVITY_MANAGER: "
            f"verified resumed HOME task belongs to {home_package}.",
            flush=True,
        )
        return home_package

    raise RuntimeError(
        "ANDROID_TEST_INFRA_FAILURE: Android could not resolve its HOME activity. "
        f"Package Manager output: {result[-1200:]}; "
        "ActivityManager had no resumed task explicitly identified as HOME."
    )


def wait_for_android_home_stability(
    launcher_package: str,
    timeout: int = 15,
    stable_checks: int = 3,
) -> tuple[bool, str, str]:
    """Require the configured HOME Activity and its window to own focus repeatedly."""
    if not launcher_package or timeout < 1 or stable_checks < 1:
        raise ValueError("Launcher package, timeout and stable_checks must be valid.")

    deadline = time.monotonic() + timeout
    consecutive_ready = 0
    last_resumed = ""
    last_focused_window = ""

    while time.monotonic() < deadline:
        activity_dump = run_adb(
            "shell", "dumpsys", "activity", "activities",
            check=False,
            timeout=20,
        )
        window_dump = run_adb(
            "shell", "dumpsys", "window",
            check=False,
            timeout=20,
        )
        last_resumed = resumed_activity_from_dump(activity_dump)
        last_focused_window = focused_window_line(window_dump)
        focused_package = focused_window_package_from_dump(window_dump)
        if not focused_package:
            # Some emulator/API combinations omit Window Manager's legacy
            # focus fields from the "windows" subcommand. InputManager exposes
            # the actual input target, including system dialogs; use it as a
            # fallback rather than treating a resumed HOME Activity as proof.
            input_dump = run_adb(
                "shell", "dumpsys", "input",
                check=False,
                timeout=20,
            )
            input_focus = focused_input_window_line(input_dump)
            if input_focus:
                last_focused_window = input_focus
                focused_package = _focused_package_from_line(input_focus)

        if launcher_package in last_resumed and focused_package == launcher_package:
            consecutive_ready += 1
            if consecutive_ready >= stable_checks:
                return True, last_resumed, last_focused_window
        else:
            consecutive_ready = 0

        time.sleep(1)

    return False, last_resumed, last_focused_window


def wait_for_android_launcher_ready(
    initial_timeout: int = 15,
    recovery_timeout: int = 25,
    stable_checks: int = 3,
) -> str:
    """Stabilize Android HOME before Pamoja launch, with one launcher-only recovery.

    Android can report boot and Package Manager readiness while the HOME app is
    still drawing its first window. If that process stalls, the system can leave
    an ANR/accessibility surface behind the subsequently launched app. We only
    restart the dynamically resolved HOME package, never the emulator or Pamoja.
    """
    launcher_package = resolve_android_home_package()
    global HOME_LAUNCHER_PACKAGE
    HOME_LAUNCHER_PACKAGE = launcher_package
    ready, resumed, focused = wait_for_android_home_stability(
        launcher_package,
        timeout=initial_timeout,
        stable_checks=stable_checks,
    )
    if ready:
        print(
            "ANDROID_HOME_READY: "
            f"{launcher_package} is resumed and owns the focused window "
            f"for {stable_checks} consecutive checks.",
            flush=True,
        )
        return launcher_package

    print(
        "ANDROID_HOME_RECOVERY: HOME did not obtain a stable focused window; "
        f"restarting only {launcher_package}. Last resumed={resumed or 'unknown'}; "
        f"last focused window={focused or 'unknown'}.",
        flush=True,
    )
    run_adb(
        "shell", "am", "force-stop", launcher_package,
        check=False,
        timeout=20,
    )
    relaunch = run_adb(
        "shell", "am", "start", "-W",
        "-a", "android.intent.action.MAIN",
        "-c", "android.intent.category.HOME",
        check=False,
        timeout=45,
    )
    ready, resumed, focused = wait_for_android_home_stability(
        launcher_package,
        timeout=recovery_timeout,
        stable_checks=stable_checks,
    )
    if ready:
        print(
            "ANDROID_HOME_RECOVERED: "
            f"{launcher_package} restarted and owns the focused window "
            f"for {stable_checks} consecutive checks.",
            flush=True,
        )
        return launcher_package

    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "android-home-readiness.txt").write_text(
        f"launcher_package={launcher_package}\n"
        f"initial_timeout={initial_timeout}\n"
        f"recovery_timeout={recovery_timeout}\n"
        f"last_resumed_activity={resumed}\n"
        f"last_focused_window={focused}\n"
        f"home_relaunch_output:\n{relaunch}\n",
        encoding="utf-8",
    )
    raise RuntimeError(
        "ANDROID_TEST_INFRA_FAILURE: Android HOME did not become stable after "
        f"one launcher-only restart ({launcher_package}). "
        f"Last resumed={resumed or 'unknown'}; "
        f"last focused window={focused or 'unknown'}."
    )


def require_user_app_foreground() -> tuple[str, str]:
    """Fail closed unless the live Pamoja process is still the resumed Activity."""
    app_pid = run_adb("shell", "pidof", PACKAGE).strip()
    if not app_pid:
        raise AssertionError(
            "Pixel Launcher displayed an ANR dialog, but the AFCON360 User app "
            "process is no longer running."
        )
    activity_dump = run_adb(
        "shell", "dumpsys", "activity", "activities", check=False, timeout=20
    )
    resumed = resumed_activity_from_dump(activity_dump)
    if PACKAGE not in resumed:
        raise AssertionError(
            "Pixel Launcher displayed an ANR dialog, but Pamoja is not the "
            f"top-resumed Activity (pid={app_pid}; resumed={resumed or 'unavailable'}). "
            "Refusing to dismiss another app's or the system's foreground state."
        )
    return app_pid, resumed


def wait_for_text(
    *needles: str,
    timeout: int = 35,
    label: str = "screen",
    resolve_location_prompt: bool = False,
) -> str:
    """Wait for app text, optionally answering a blocking system location sheet.

    UIAutomator reports the focused window only, so an OS permission sheet does
    not merely hide the expected text: it replaces it. A wait left unattended
    therefore times out naming dialog buttons instead of the screen it was
    checking. Where a screen is known to raise one, answer it and re-measure.
    """
    deadline = time.monotonic() + timeout
    last = ""
    last_focused_window = ""
    stale_launcher_hierarchy_reported = False
    unfocused_launcher_dialog_reported = False
    launcher_anr_wait_recoveries = 0
    while time.monotonic() < deadline:
        try:
            root = dump_tree()
        except Exception:
            time.sleep(1)
            continue
        last = tree_text(root)
        if (
            label.startswith("workspace active tab ")
            and "Sign in securely" in last
            and "Username or email" in last
        ):
            target = label.removeprefix("workspace active tab ")
            raise AssertionError(
                f"Opening {target!r} from the workspace drawer returned to the "
                "signed-out login screen. A navigation tap may have escaped the "
                "drawer and activated Sign out."
            )
        if all(needle in last for needle in needles):
            print(f"PASS: {label}: " + " | ".join(needles), flush=True)
            return last

        # UIAutomator can retain an old system-dialog accessibility root after
        # Window Manager has already returned focus to Pamoja. Never tap a stale
        # "Wait" node: consult the authoritative focused window first.
        if is_android_anr_dialog(root):
            window_dump = run_adb(
                "shell", "dumpsys", "window", "windows",
                check=False,
                timeout=20,
            )
            last_focused_window = focused_window_line(window_dump)
            focused_package = focused_window_package_from_dump(window_dump)

            if focused_package == PACKAGE:
                if not stale_launcher_hierarchy_reported:
                    print(
                        "ANDROID_STALE_SYSTEM_DIALOG_HIERARCHY: UIAutomator reported "
                        "the old HOME launcher ANR while Window Manager reports "
                        "Pamoja owns input focus. Ignoring the stale Wait node and "
                        "requesting a fresh hierarchy.",
                        flush=True,
                    )
                    stale_launcher_hierarchy_reported = True
                time.sleep(0.5)
                continue

            # A real system ANR surface must own focus. A background launcher's
            # historical ANR record alone is not evidence that its dialog is
            # currently blocking the app.
            if not android_error_dialog_has_focus(window_dump):
                if not unfocused_launcher_dialog_reported:
                    print(
                        "ANDROID_SYSTEM_DIALOG_NOT_FOCUSED: the launcher ANR text "
                        "is present in UIAutomator, but the focused window is "
                        f"{last_focused_window or 'unknown'}. Refusing to tap it.",
                        flush=True,
                    )
                    unfocused_launcher_dialog_reported = True
                time.sleep(0.5)
                continue

            # A focused system ANR dialog is dismissible here only when Android's
            # own last-ANR record identifies the configured HOME package. Never
            # dismiss an unrelated app's ANR just because it uses the same dialog.
            if not last_anr_belongs_to_home_package():
                if not unfocused_launcher_dialog_reported:
                    print(
                        "ANDROID_UNRELATED_SYSTEM_ANR_DIALOG: Android's focused "
                        "ANR dialog is not recorded against the configured HOME "
                        "launcher. Refusing to dismiss it.",
                        flush=True,
                    )
                    unfocused_launcher_dialog_reported = True
                time.sleep(0.5)
                continue

            if launcher_anr_wait_recoveries >= LAUNCHER_ANR_MAX_RECOVERIES:
                app_pid, resumed = require_user_app_foreground()
                raise AssertionError(
                    f"Android HOME launcher repeatedly reported an ANR while waiting for {label} "
                    f"(recoveries={LAUNCHER_ANR_MAX_RECOVERIES}; Pamoja pid={app_pid}; "
                    f"resumed={resumed}; focused window={last_focused_window}). "
                    f"The expected app UI was still not verified. "
                    f"Last visible hierarchy:\\n{last[:6000]}"
                )
            app_pid, resumed = require_user_app_foreground()
            try:
                tap_text("Wait", timeout=4)
            except Exception as error:
                raise AssertionError(
                    f"Android HOME launcher ANR dialog owned system input focus while Pamoja "
                    f"remained top-resumed (pid={app_pid}; resumed={resumed}; "
                    f"focused window={last_focused_window}), but its exact Wait action "
                    f"could not be safely selected: {error}"
                ) from error
            launcher_anr_wait_recoveries += 1
            print(
                "ANDROID_SYSTEM_OVERLAY_RECOVERY: selected Pixel Launcher Wait; "
                f"Pamoja remains top-resumed (pid={app_pid}; resumed={resumed}); "
                f"recovery={launcher_anr_wait_recoveries}/{LAUNCHER_ANR_MAX_RECOVERIES}.",
                flush=True,
            )
            time.sleep(1.5)
            continue
        if resolve_location_prompt and resolve_android_location_prompt(root):
            # The sheet owned the window, so this hierarchy proved nothing about
            # the app screen. Take a fresh one immediately.
            continue
        time.sleep(1)
    focus_detail = (
        f"\nLast focused window: {last_focused_window}"
        if last_focused_window else ""
    )
    raise AssertionError(
        f"Timed out waiting for {label}: {needles}. "
        f"Last visible hierarchy:\n{last[:6000]}{focus_detail}"
    )


def bounds_rect(value: str) -> tuple[int, int, int, int] | None:
    match = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", value or "")
    if not match:
        return None
    left, top, right, bottom = map(int, match.groups())
    if right <= left or bottom <= top:
        return None
    return left, top, right, bottom



def status_bar_window_frame(window_dump: str) -> tuple[int, int, int, int] | None:
    """Read the physical Android StatusBar window frame from WindowManager."""
    blocks = re.split(
        r"(?=^\\s*Window\\s+#\\d+\\s+)",
        window_dump or "",
        flags=re.MULTILINE,
    )
    for block in blocks:
        header = block.splitlines()[0] if block.splitlines() else ""
        if not re.search(r"\\bStatusBar\\}", header, re.IGNORECASE):
            continue
        match = re.search(
            r"\\bmFrame=\\[(\\d+),(\\d+)\\]\\[(\\d+),(\\d+)\\]",
            block,
        )
        if not match:
            continue
        frame = tuple(map(int, match.groups()))
        if frame[2] > frame[0] and frame[3] > frame[1]:
            return frame  # physical pixels, matching UIAutomator bounds
    return None


def require_android_control_below_status_bar(node: ET.Element, *, label: str) -> None:
    """On legacy Android, prove a tappable header control is below the real status bar."""
    sdk_text = run_adb(
        "shell", "getprop", "ro.build.version.sdk", timeout=10
    ).strip()
    if not re.fullmatch(r"\\d+", sdk_text):
        raise RuntimeError(
            "ANDROID_TEST_INFRA_FAILURE: Android SDK level could not be read "
            f"before checking {label!r}: {sdk_text!r}"
        )
    sdk = int(sdk_text)
    # The known regression was reproduced on Android 7.0/7.1, whose WindowManager
    # exposes an unambiguous StatusBar window frame. Keep this geometry gate
    # focused on those legacy images rather than guessing at newer inset formats.
    if sdk > 25:
        return

    window_dump = run_adb(
        "shell", "dumpsys", "window", "windows",
        check=False, timeout=20,
    )
    status_frame = status_bar_window_frame(window_dump)
    if status_frame is None:
        raise RuntimeError(
            "ANDROID_TEST_INFRA_FAILURE: could not resolve the Android StatusBar "
            f"window frame on API {sdk}; refusing to tap {label!r} without geometry proof."
        )

    target_bounds = bounds_rect(node.attrib.get("bounds", ""))
    if target_bounds is None:
        raise AssertionError(
            f"Android safe-area check could not read tappable bounds for {label!r}."
        )
    status_bar_bottom = status_frame[3]
    if target_bounds[1] < status_bar_bottom:
        raise AssertionError(
            "Android safe-area regression: "
            f"{label!r} begins at y={target_bounds[1]}px, above the StatusBar "
            f"bottom y={status_bar_bottom}px (StatusBar frame={status_frame}; "
            f"target bounds={target_bounds})."
        )
    print(
        "PASS: Android safe-area geometry: "
        f"{label!r} starts at y={target_bounds[1]}px below StatusBar "
        f"bottom y={status_bar_bottom}px (API {sdk}).",
        flush=True,
    )


def bounds_center(value: str) -> tuple[int, int] | None:
    rect = bounds_rect(value)
    if not rect:
        return None
    left, top, right, bottom = rect
    return ((left + right) // 2, (top + bottom) // 2)


def node_is_within(
    node: ET.Element,
    container: ET.Element,
    parents: dict[ET.Element, ET.Element],
) -> bool:
    """Return whether a UIAutomator node is nested inside a specific container."""
    current: ET.Element | None = node
    while current is not None:
        if current is container:
            return True
        current = parents.get(current)
    return False


def workspace_drawer_navigation_scroll_view(
    root: ET.Element,
    parents: dict[ET.Element, ET.Element] | None = None,
    screen_size: tuple[int, int] | None = None,
    anchor_label: str | None = None,
) -> ET.Element | None:
    """Find the open drawer's own vertical menu viewport, never the page behind it.

    Android versions expose different accessibility wrappers for the same drawer.
    Find the drawer panel by walking up from its unique close control, then prefer
    a recognized scrolling widget inside that panel. On older Android releases a
    React Native list can be exposed as a generic ViewGroup; that fallback is only
    accepted when it contains the exact requested menu item and multiple clickable
    menu descendants. This keeps swipes scoped to the drawer rather than guessing
    a page-wide gesture from screen coordinates.
    """
    if parents is None:
        parents = {
            child: parent
            for parent in root.iter("node")
            for child in parent
        }

    close_button = next(
        (
            node for node in root.iter("node")
            if node.attrib.get("content-desc", "").strip() == "Close navigation"
            and node.attrib.get("clickable") == "true"
        ),
        None,
    )
    if close_button is None:
        return None

    screen_width, screen_height = screen_size or screen_dimensions()
    close_bounds = bounds_rect(close_button.attrib.get("bounds", ""))
    if close_bounds is None:
        return None

    # The close control can sit inside a header wrapper rather than being a
    # direct child of the drawer panel. Walk ancestors until a side-panel-sized
    # container is found; the app's full-screen page/root is deliberately excluded.
    drawer_panels: list[tuple[int, ET.Element, tuple[int, int, int, int]]] = []
    ancestor = parents.get(close_button)
    while ancestor is not None:
        rect = bounds_rect(ancestor.attrib.get("bounds", ""))
        if rect is not None:
            left, top, right, bottom = rect
            contains_close = (
                left <= close_bounds[0]
                and top <= close_bounds[1]
                and right >= close_bounds[2]
                and bottom >= close_bounds[3]
            )
            width = right - left
            height = bottom - top
            if (
                contains_close
                and int(screen_width * 0.20) <= width < int(screen_width * 0.99)
                and height >= int(screen_height * 0.55)
            ):
                drawer_panels.append((width * height, ancestor, rect))
        ancestor = parents.get(ancestor)

    if not drawer_panels:
        return None

    # Ancestors are visited from the close control outward. The nearest qualifying
    # panel is the narrowest container that still owns the drawer header and menu.
    _, drawer_panel, panel_rect = drawer_panels[0]
    panel_left, panel_top, panel_right, panel_bottom = panel_rect
    panel_width = panel_right - panel_left

    def inside_panel(rect: tuple[int, int, int, int]) -> bool:
        left, top, right, bottom = rect
        return (
            left >= panel_left
            and top >= panel_top
            and right <= panel_right
            and bottom <= panel_bottom
        )

    def has_anchor(container: ET.Element) -> bool:
        return bool(
            anchor_label
            and any(node_value(node).strip() == anchor_label for node in container.iter("node"))
        )

    # Prefer explicit Android scrolling classes or scrollable containers. The
    # hierarchy relationship and panel bounds prevent a background page ScrollView
    # from being mistaken for the drawer list.
    scroller_candidates: list[tuple[int, int, ET.Element]] = []
    for node in drawer_panel.iter("node"):
        if node is drawer_panel:
            continue
        klass = node.attrib.get("class", "")
        is_vertical_scroller = (
            any(name in klass for name in ("ScrollView", "RecyclerView", "ListView"))
            and "HorizontalScrollView" not in klass
        ) or node.attrib.get("scrollable", "").lower() == "true"
        if not is_vertical_scroller:
            continue

        rect = bounds_rect(node.attrib.get("bounds", ""))
        if rect is None or not inside_panel(rect):
            continue
        left, top, right, bottom = rect
        width = right - left
        height = bottom - top
        if (
            width < int(screen_width * 0.20)
            or width > panel_width
            or height < int(screen_height * 0.20)
        ):
            continue
        area = width * height
        scroller_candidates.append((area, 1 if has_anchor(node) else 0, node))

    if scroller_candidates:
        # Prefer a scroll container that actually owns the target menu item; if
        # UIAutomator virtualizes that item, retain the largest proven drawer scroller.
        anchored = [item for item in scroller_candidates if item[1] == 1]
        selected = max(anchored or scroller_candidates, key=lambda item: item[0])
        return selected[2]

    # Older Android UIAutomator versions may omit the ScrollView class and the
    # scrollable flag for a React Native menu. In that case, walk upward from the
    # exact requested drawer item and accept only a bounded container with at least
    # two clickable descendants, all still nested inside the verified drawer panel.
    if not anchor_label:
        return None

    generic_candidates: list[tuple[int, ET.Element]] = []
    for item in drawer_panel.iter("node"):
        if node_value(item).strip() != anchor_label:
            continue
        ancestor = parents.get(item)
        while ancestor is not None and ancestor is not drawer_panel:
            rect = bounds_rect(ancestor.attrib.get("bounds", ""))
            if rect is not None and inside_panel(rect):
                left, top, right, bottom = rect
                width = right - left
                height = bottom - top
                if (
                    width >= int(screen_width * 0.20)
                    and width <= panel_width
                    and height >= int(screen_height * 0.20)
                ):
                    clickable_descendants = 0
                    for descendant in ancestor.iter("node"):
                        if descendant is ancestor or descendant.attrib.get("clickable") != "true":
                            continue
                        descendant_bounds = bounds_rect(descendant.attrib.get("bounds", ""))
                        if descendant_bounds is not None and inside_panel(descendant_bounds):
                            clickable_descendants += 1
                    if clickable_descendants >= 2:
                        generic_candidates.append((width * height, ancestor))
            ancestor = parents.get(ancestor)

    if not generic_candidates:
        return None
    # The smallest containing menu region excludes the drawer header/footer where
    # possible, while the two-clickable-descendant requirement proves it is a list.
    return min(generic_candidates, key=lambda item: item[0])[1]


def screen_dimensions() -> tuple[int, int]:
    size_output = run_adb("shell", "wm", "size")
    sizes = re.findall(r"(\d+)x(\d+)", size_output)
    if not sizes:
        raise RuntimeError(f"Could not determine Android display size: {size_output.strip()}")
    return tuple(map(int, sizes[-1]))


def page_scroll_band(root: ET.Element | None = None) -> tuple[int, int, int]:
    """Measure (centre_x, top, bottom) of the region that scrolls the page body.

    The scroll helpers used to swipe from a fixed fraction of the raw display
    height. Screens that reserve a taller status, tab or system-navigation inset
    render their scrollable body well above that fraction, so the gesture started
    on dead chrome: the page never moved, and a control that genuinely existed
    below the fold timed out as if it were missing. Read the live UIAutomator
    container instead, and only fall back to display fractions when the
    hierarchy exposes no page-sized scroller.

    The Leaflet map is a WebView that owns its own pan/zoom gestures, so it is
    never treated as the page scroller. Narrow or short containers (the rider
    search card, the destination chips) are inner rails and are skipped too.
    """
    width, height = screen_dimensions()
    if root is None:
        root = dump_tree()
    scrollable: list[tuple[int, tuple[int, int, int, int]]] = []
    declared: list[tuple[int, tuple[int, int, int, int]]] = []
    for node in root.iter("node"):
        klass = node.attrib.get("class", "")
        if "WebView" in klass:
            continue
        rect = bounds_rect(node.attrib.get("bounds", ""))
        if rect is None:
            continue
        left, top, right, bottom = rect
        # A page scroller is full-bleed: every screen in this app renders its
        # ScrollView edge to edge. Inset containers are inner rails (the rider
        # search card is 960px of a 1080px screen, the wallet card less) and
        # swiping one does not move the page.
        if right - left < int(width * 0.95) or bottom - top < int(height * 0.3):
            continue
        area = (right - left) * (bottom - top)
        if node.attrib.get("scrollable", "").lower() == "true":
            scrollable.append((area, rect))
        elif "ScrollView" in klass:
            declared.append((area, rect))
    for candidates in (scrollable, declared):
        if candidates:
            _, (left, top, right, bottom) = max(candidates, key=lambda item: item[0])
            return (left + right) // 2, top, min(bottom, int(height * 0.96))
    return width // 2, int(height * 0.15), int(height * 0.80)


def swipe_page_body(
    direction: str,
    *,
    root: ET.Element | None = None,
    duration: str = "450",
) -> tuple[int, int, int]:
    """Scroll the page body inside the measured band and report that band.

    ``direction`` names what the viewport does: ``down`` reveals content further
    down the page, ``up`` travels back toward the page top.
    """
    x, top, bottom = page_scroll_band(root)
    span = bottom - top
    if direction == "down":
        start_y, end_y = top + int(span * 0.85), top + int(span * 0.25)
    elif direction == "up":
        start_y, end_y = top + int(span * 0.25), top + int(span * 0.85)
    else:
        raise ValueError(f"Unknown page swipe direction: {direction!r}")
    print(
        "ANDROID_PAGE_SWIPE: "
        f"direction={direction}, band=[{top},{bottom}], "
        f"gesture=({x},{start_y})->({x},{end_y})",
        flush=True,
    )
    run_adb("shell", "input", "swipe", str(x), str(start_y), str(x), str(end_y), duration)
    return x, top, bottom


def swipe_drawer_navigation(
    direction: str,
    *,
    root: ET.Element | None = None,
    anchor_label: str | None = None,
    duration: str = "450",
) -> tuple[int, int, int]:
    """Scroll only the workspace drawer's own menu viewport."""
    if root is None:
        root = dump_tree()
    parents = {
        child: parent
        for parent in root.iter("node")
        for child in parent
    }
    width, height = screen_dimensions()
    drawer_scroll = workspace_drawer_navigation_scroll_view(
        root, parents, (width, height), anchor_label=anchor_label
    )
    if drawer_scroll is None:
        raise AssertionError(
            "Cannot scroll workspace navigation: the open drawer menu "
            "ScrollView could not be identified. Refusing to swipe the page behind it."
        )

    rect = bounds_rect(drawer_scroll.attrib.get("bounds", ""))
    if rect is None:
        raise AssertionError(
            "Cannot scroll workspace navigation: drawer menu bounds are invalid."
        )
    left, top, right, bottom = rect
    top = max(top, int(height * 0.12))
    bottom = min(bottom, int(height * 0.82))
    span = bottom - top
    if span < 120:
        raise AssertionError(
            "Cannot scroll workspace navigation: the visible drawer menu viewport "
            "is too small for a safe swipe."
        )

    x = (left + right) // 2
    if direction == "down":
        start_y, end_y = top + int(span * 0.82), top + int(span * 0.18)
    elif direction == "up":
        start_y, end_y = top + int(span * 0.18), top + int(span * 0.82)
    else:
        raise ValueError(f"Unknown drawer swipe direction: {direction!r}")
    print(
        "ANDROID_DRAWER_SWIPE: "
        f"direction={direction}, drawer_band=[{top},{bottom}], "
        f"gesture=({x},{start_y})->({x},{end_y})",
        flush=True,
    )
    run_adb("shell", "input", "swipe", str(x), str(start_y), str(x), str(end_y), duration)
    return x, top, bottom


def scroll_input_container_into_view(label: str, root: ET.Element) -> bool:
    """Scroll the compact rider search panel when a later input is clipped.

    A pickup GEO empty-state message can expand the first PlaceSearchField and
    move Destination below the fixed-height search card's viewport. UIAutomator
    then correctly omits that off-screen EditText. Scroll the smallest native
    ScrollView containing the visible Pickup input, take a fresh hierarchy,
    and let tap_edit_field resolve the destination's new coordinates.
    """
    pickup_node = None
    for node in root.iter("node"):
        description = node.attrib.get("content-desc", "").strip()
        text_value = node.attrib.get("text", "").strip()
        klass = node.attrib.get("class", "")
        if "EditText" in klass and (
            description == "Pickup" or text_value in {"Pickup", "Search pickup"}
        ):
            pickup_node = node
            break

    if pickup_node is None:
        print(
            f"ANDROID_EDIT_FIELD_SCROLL_SKIPPED: {label}; visible Pickup field is not available.",
            flush=True,
        )
        return False

    pickup_center = bounds_center(pickup_node.attrib.get("bounds", ""))
    if pickup_center is None:
        return False
    pickup_x, pickup_y = pickup_center

    containers = []
    for node in root.iter("node"):
        klass = node.attrib.get("class", "")
        scrollable = node.attrib.get("scrollable", "").lower() == "true"
        if not scrollable and "ScrollView" not in klass:
            continue
        rect = bounds_rect(node.attrib.get("bounds", ""))
        if rect is None:
            continue
        left, top, right, bottom = rect
        if left <= pickup_x <= right and top <= pickup_y <= bottom:
            area = (right - left) * (bottom - top)
            containers.append((area, rect, klass))

    if not containers:
        print(
            f"ANDROID_EDIT_FIELD_SCROLL_SKIPPED: {label}; no scrollable parent contains Pickup.",
            flush=True,
        )
        return False

    _, (left, top, right, bottom), klass = min(containers, key=lambda item: item[0])
    width = right - left
    height = bottom - top
    if width < 100 or height < 100:
        return False

    x = (left + right) // 2
    start_y = top + int(height * 0.82)
    end_y = top + int(height * 0.22)
    print(
        "ANDROID_EDIT_FIELD_SCROLL: "
        f"label={label!r}, container={klass!r}, "
        f"bounds=[{left},{top}][{right},{bottom}], "
        f"gesture=({x},{start_y})->({x},{end_y})",
        flush=True,
    )
    run_adb(
        "shell", "input", "swipe",
        str(x), str(start_y), str(x), str(end_y), "420",
    )
    time.sleep(0.5)
    return True


def tap_text(
    value: str,
    *,
    last: bool = False,
    timeout: int = 12,
    require_enabled: bool = False,
    allow_tab_bar: bool = False,
    allow_bottom_action: bool = False,
    allow_drawer_footer: bool = False,
    allow_drawer_navigation: bool = False,
) -> None:
    """Tap a visible text target through its real clickable ancestor when needed.

    Android versions differ in how UIAutomator reports bounds for nested
    React Native Text nodes. Some return [0,0][0,0] for a visible tab label;
    tapping that Text node would silently tap screen coordinate (0,0). Walk
    up the native hierarchy and prefer the nearest enabled clickable parent.

    Never fall back to a non-clickable parent or a full-screen view.
    Never tap into the Android system navigation area. allow_tab_bar only
    permits the app tab band. allow_bottom_action is reserved for the
    explicit Rider sticky actions/payment choice listed below. Drawer navigation
    is scoped to the open drawer's own menu ScrollView, never the page behind it.
    """
    bottom_action_labels = {
        "See Ride Options",
        "Review Booking",
        "Cash",
        "Confirm Fare & Request Ride",
    }
    drawer_navigation_labels = {
        "Home", "Events", "Wallet", "Rides", "Stays", "Tourism",
        "Become a Partner", "Public Profile", "Account", "Edit Profile",
        "Settings", "Explore",
    }
    if sum((
        allow_tab_bar,
        allow_bottom_action,
        allow_drawer_footer,
        allow_drawer_navigation,
    )) > 1:
        raise ValueError(
            "Choose only one of tab-bar, bottom-action, drawer-footer or "
            "drawer-navigation tapping"
        )
    if allow_bottom_action and value not in bottom_action_labels:
        raise ValueError(f"Bottom-action tapping is not allowed for {value!r}")
    if allow_drawer_footer and value != "Return to app Home":
        raise ValueError(f"Drawer-footer tapping is not allowed for {value!r}")
    if allow_drawer_navigation and value not in drawer_navigation_labels:
        raise ValueError(f"Drawer-navigation tapping is not allowed for {value!r}")

    # Get screen dimensions once for navigation-area protection.
    size_output = run_adb("shell", "wm", "size")
    sizes = re.findall(r"(\d+)x(\d+)", size_output)
    if not sizes:
        raise RuntimeError(f"Could not determine Android display size: {size_output.strip()}")
    screen_width, screen_height = map(int, sizes[-1])
    # Regular controls must stay above the bottom 15% of the screen.
    # The app tab bar is in that band, but its controls remain above Android's
    # system navigation; permit only the 85%-96% vertical band when requested.
    regular_tap_limit_y = int(screen_height * 0.85)
    tab_bar_top_y = regular_tap_limit_y
    system_navigation_top_y = int(screen_height * 0.96)
    # Drawer selections may be below the app's bottom tab bar, but only inside
    # the drawer menu viewport. The scoped hierarchy check below prevents a tap
    # from escaping onto an overlapping page control; Android system navigation
    # remains excluded in every case.
    tap_limit_y = (
        system_navigation_top_y
        if (allow_tab_bar or allow_bottom_action or allow_drawer_footer or allow_drawer_navigation)
        else regular_tap_limit_y
    )

    deadline = time.monotonic() + timeout
    last_diagnostics = []
    while time.monotonic() < deadline:
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            root = dump_tree(
                retries=1,
                command_timeout=min(8, max(2, int(remaining) + 1)),
            )
            parents = {
                child: parent
                for parent in root.iter("node")
                for child in parent
            }
            drawer_navigation_scroll = (
                workspace_drawer_navigation_scroll_view(
                    root, parents, (screen_width, screen_height), anchor_label=value
                )
                if allow_drawer_navigation else None
            )
            if allow_drawer_navigation and drawer_navigation_scroll is None:
                last_diagnostics = [
                    "the open workspace drawer menu ScrollView could not be identified; "
                    "refusing to choose a same-named control elsewhere on the screen"
                ]
                time.sleep(0.5)
                continue
            drawer_navigation_bounds = (
                bounds_rect(drawer_navigation_scroll.attrib.get("bounds", ""))
                if drawer_navigation_scroll is not None else None
            )
            matches = []
            for node in root.iter("node"):
                if allow_drawer_navigation and not node_is_within(
                    node, drawer_navigation_scroll, parents
                ):
                    continue
                text_value = node.attrib.get("text", "").strip()
                description = node.attrib.get("content-desc", "").strip()
                if text_value != value and description != value:
                    continue

                matched = {
                    "class": node.attrib.get("class", ""),
                    "clickable": node.attrib.get("clickable", ""),
                    "enabled": node.attrib.get("enabled", ""),
                    "bounds": node.attrib.get("bounds", ""),
                    "text": text_value,
                    "content_desc": description,
                }

                ancestor = node
                clickable_target = None
                disabled_clickable_ancestor = False
                depth = 0
                while ancestor is not None:
                    if allow_drawer_navigation and not node_is_within(
                        ancestor, drawer_navigation_scroll, parents
                    ):
                        break
                    center = bounds_center(ancestor.attrib.get("bounds", ""))
                    if center is not None:
                        cx, cy = center
                        if allow_drawer_navigation and (
                            drawer_navigation_bounds is None
                            or not (
                                drawer_navigation_bounds[0] <= cx < drawer_navigation_bounds[2]
                                and drawer_navigation_bounds[1] <= cy < drawer_navigation_bounds[3]
                            )
                        ):
                            ancestor = parents.get(ancestor)
                            depth += 1
                            continue
                        # Body actions stay above the bottom tab bar. Explicit
                        # tab actions may use the app tab band, but never the
                        # Android system navigation area.
                        if allow_tab_bar:
                            if cy < tab_bar_top_y or cy >= system_navigation_top_y:
                                ancestor = parents.get(ancestor)
                                depth += 1
                                continue
                        elif allow_drawer_footer or allow_bottom_action or allow_drawer_navigation:
                            # The drawer menu and exact footer/action labels may
                            # reach below 85%, but never Android system UI.
                            if cy >= system_navigation_top_y:
                                ancestor = parents.get(ancestor)
                                depth += 1
                                continue
                        elif cy >= regular_tap_limit_y:
                            ancestor = parents.get(ancestor)
                            depth += 1
                            continue
                        candidate = {
                            "center": center,
                            "bounds": ancestor.attrib.get("bounds", ""),
                            "class": ancestor.attrib.get("class", ""),
                            "clickable": ancestor.attrib.get("clickable", ""),
                            "enabled": ancestor.attrib.get("enabled", ""),
                            "depth": depth,
                        }
                        if candidate["clickable"] == "true":
                            if candidate["enabled"] == "false":
                                disabled_clickable_ancestor = True
                            else:
                                clickable_target = candidate
                                break
                    ancestor = parents.get(ancestor)
                    depth += 1

                # Only accept a clickable, enabled ancestor with valid bounds.
                # Do NOT fall back to nearest_visible (non-clickable parent).
                if clickable_target is not None and not (
                    require_enabled
                    and (
                        clickable_target["enabled"] == "false"
                        or disabled_clickable_ancestor
                    )
                ):
                    matches.append({
                        "matched_node": matched,
                        "target_node": clickable_target,
                        "target_source": "nearest-clickable-ancestor",
                    })

            if matches:
                chosen = matches[-1] if last else matches[0]
                x, y = chosen["target_node"]["center"]
                # Final guard mirrors the per-ancestor safety band.
                too_high_for_tab = allow_tab_bar and y < tab_bar_top_y
                if y >= tap_limit_y or too_high_for_tab:
                    allowed_region = (
                        "app tab-bar band" if allow_tab_bar
                        else "workspace drawer menu area above Android system navigation" if allow_drawer_navigation
                        else "app area above system navigation" if allow_bottom_action
                        else "content area"
                    )
                    last_diagnostics = [
                        f"chosen target center ({x},{y}) is outside the allowed "
                        f"{allowed_region}; refusing to tap"
                    ]
                else:
                    print(
                        "ANDROID_TAP_TARGET: "
                        + json.dumps({
                            "label": value,
                            "match_count": len(matches),
                            "chosen": chosen,
                            "all_matches": matches,
                        }, sort_keys=True),
                        flush=True,
                    )
                    run_adb("shell", "input", "tap", str(x), str(y))
                    time.sleep(0.7)
                    return

            # Fallback for tab bar: when allow_tab_bar=True and text was found but
            # no clickable ancestor detected (common with React Native tab bars).
            # Calculate tap coordinates based on tab label and screen width.
            if allow_tab_bar:
                if value == "Dashboard" and not matches:
                    # Never map a missing Dashboard label onto the old Activity
                    # slot by position: that hides a stale embedded JS/OTA failure.
                    last_diagnostics = [
                        "Dashboard tab label is absent; refusing positional fallback because it could tap the legacy Activity tab from a stale embedded bundle"
                    ]
                else:
                    tab_order = ["Home", "Dashboard", "Explore", "Wallet", "More"]
                    if value in tab_order:
                        tab_index = tab_order.index(value)
                        # Each tab is 1/5 of screen width; tap center of tab.
                        tab_center_x = int(screen_width * (tab_index + 0.5) / len(tab_order))
                        tab_center_y = int((tab_bar_top_y + system_navigation_top_y) / 2)
                        print(
                            "ANDROID_TAP_TARGET (tab bar fallback): "
                            + json.dumps({
                                "label": value,
                                "tab_index": tab_index,
                                "center": [tab_center_x, tab_center_y],
                            }, sort_keys=True),
                            flush=True,
                        )
                        run_adb("shell", "input", "tap", str(tab_center_x), str(tab_center_y))
                        time.sleep(0.7)
                        return

            if not (allow_tab_bar and value == "Dashboard" and not matches):
                last_diagnostics = [
                    f"matching text {value!r} was found but no enabled clickable ancestor with valid bounds outside navigation area"
                ]
        except Exception as error:
            last_diagnostics = [f"{type(error).__name__}: {error}"]
        time.sleep(0.5)
    raise AssertionError(
        f"Could not find tappable Android UI text: {value!r}. "
        + "; ".join(last_diagnostics)
    )


def ui_hierarchy_observation_unavailable(error: BaseException) -> bool:
    """Distinguish a failed Android snapshot from a fresh tree missing its target."""
    diagnostic = str(error).casefold()
    return any(
        marker in diagnostic
        for marker in (
            "uiautomator dump",
            "fresh android ui hierarchy",
            "could not produce a fresh ui hierarchy",
        )
    )


def wait_for_text_scrolling(
    *needles: str,
    timeout: int = 35,
    label: str = "screen section",
    max_swipes: int = 8,
) -> str:
    """Wait for content inside a scroll view, swiping until it becomes visible.

    UIAutomator reports only the current viewport. Long Home screens therefore
    need a deliberate scroll before lower sections can be asserted. Each swipe is
    taken inside the measured page band so a tall system inset cannot put the
    gesture below the scrollable body.
    """
    deadline = time.monotonic() + timeout
    last = ""
    swipes = 0

    while time.monotonic() < deadline:
        root: ET.Element | None = None
        try:
            root = dump_tree()
            last = tree_text(root)
            if all(needle in last for needle in needles):
                print(
                    f"PASS: {label} after {swipes} scroll(s): " + " | ".join(needles),
                    flush=True,
                )
                return last
        except Exception as error:
            last = f"{type(error).__name__}: {error}"

        if swipes >= max_swipes:
            break

        try:
            swipe_page_body("down", root=root)
        except Exception as error:
            last = f"ANDROID_PAGE_SWIPE_FAILED: {type(error).__name__}: {error}"
        swipes += 1
        time.sleep(0.6)

    raise AssertionError(
        f"Timed out waiting for {label} after {swipes} scroll(s): {needles}. "
        f"Last visible hierarchy:\\n{last[:6000]}"
    )



def wait_for_text_scrolling_to_top(
    *needles: str,
    timeout: int = 20,
    label: str = "screen heading",
    max_swipes: int = 8,
) -> str:
    """Scroll a long native screen back to its top before asserting its heading.

    UIAutomator exposes only the current viewport. A previous action may have
    scrolled More down to Version and updates; after returning from Android
    Settings, restore the viewport before asserting the Account heading. The
    reverse gesture stays inside the measured page band for the same reason the
    downward swipe does.
    """
    deadline = time.monotonic() + timeout
    last = ""
    swipes = 0

    while time.monotonic() < deadline:
        root: ET.Element | None = None
        try:
            root = dump_tree()
            last = tree_text(root)
            if all(needle in last for needle in needles):
                print(
                    f"PASS: {label} at page top after {swipes} upward scroll(s): "
                    + " | ".join(needles),
                    flush=True,
                )
                return last
        except Exception as error:
            last = f"{type(error).__name__}: {error}"

        if swipes >= max_swipes:
            break

        # Swipe downward through the content to move the viewport back up.
        # The measured band already excludes the tab bar and Android navigation.
        try:
            swipe_page_body("up", root=root)
        except Exception as error:
            last = f"ANDROID_PAGE_SWIPE_FAILED: {type(error).__name__}: {error}"
        swipes += 1
        time.sleep(0.6)

    raise AssertionError(
        f"Timed out restoring {label} after {swipes} upward scroll(s): {needles}. "
        f"Last visible hierarchy:\n{last[:6000]}"
    )


def tap_text_scrolling(
    value: str,
    *,
    max_swipes: int = 6,
    allow_bottom_action: bool = False,
    allow_drawer_navigation: bool = False,
    last: bool = False,
) -> None:
    """Scroll a long native screen until an exact action is visible, then tap it.

    The reveal gesture is measured, so a device whose scrollable body ends above
    0.82 of the display still scrolls; a fixed-fraction swipe there lands on the
    tab bar and the action is reported as unreachable.
    """
    last_error: AssertionError | None = None
    for attempt in range(max_swipes + 1):
        # Drawer selections can coincide with a transient UIAutomator bridge
        # timeout while the drawer itself is still open and the item is visible.
        # Give that observation a bounded window; a missing hierarchy is not
        # evidence that the item is off-screen and must never trigger another swipe.
        observation_timeout = 8
        try:
            tap_text(
                value,
                timeout=observation_timeout,
                allow_bottom_action=allow_bottom_action,
                allow_drawer_navigation=allow_drawer_navigation,
                last=last,
            )
            print(f"PASS: tapped after {attempt} scroll(s): {value}", flush=True)
            return
        except AssertionError as error:
            last_error = error

        snapshot_unavailable = ui_hierarchy_observation_unavailable(last_error)
        if snapshot_unavailable:
            print(
                "ANDROID_UI_TREE_OBSERVATION_RETRY: the fresh hierarchy was "
                "unavailable; retrying the same screen without a gesture.",
                flush=True,
            )
            if attempt < max_swipes:
                time.sleep(0.25)
                continue
            break

        if attempt < max_swipes:
            if allow_drawer_navigation:
                swipe_drawer_navigation("down", anchor_label=value)
            else:
                swipe_page_body("down")
            time.sleep(0.5)
    raise AssertionError(
        f"Could not reveal and tap {value!r} after {max_swipes} vertical swipes."
    ) from last_error


def wait_for_workspace_drawer_state(timeout: int) -> tuple[str, ET.Element | None]:
    """Poll fresh Android hierarchies for the real drawer-open state.

    A single transient UIAutomator bridge failure must not consume the entire
    retry window. Use one bounded snapshot attempt per poll and retain the last
    valid hierarchy so the caller can decide whether another tap is safe.
    """
    deadline = time.monotonic() + timeout
    last_root: ET.Element | None = None
    last_snapshot_error = ""
    while time.monotonic() < deadline:
        remaining = deadline - time.monotonic()
        command_timeout = min(8, max(2, int(remaining)))
        try:
            root = dump_tree(retries=1, command_timeout=command_timeout)
        except Exception as error:
            # A missing accessibility snapshot is not proof that the drawer
            # stayed closed. Keep observing the same screen; never send a
            # second tap without a fresh tree proving the trigger is still open.
            if not last_snapshot_error:
                print(
                    "ANDROID_WORKSPACE_DRAWER_SNAPSHOT_RETRY: "
                    f"fresh hierarchy unavailable ({str(error)[:350]}); "
                    "retrying observation without another gesture.",
                    flush=True,
                )
            last_snapshot_error = str(error)
            time.sleep(min(0.5, max(0.0, deadline - time.monotonic())))
            continue

        current = tree_text(root)
        if "Close navigation" in current:
            return current, root
        last_root = root
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(0.25, remaining))

    if last_root is None and last_snapshot_error:
        print(
            "ANDROID_WORKSPACE_DRAWER_SNAPSHOT_UNAVAILABLE: "
            + last_snapshot_error[:500],
            flush=True,
        )
    return "", last_root


def open_workspace_navigation(timeout: int = 25) -> str:
    """Open the drawer with a verified trigger and a genuinely bounded retry.

    The app root supplies safe-area metrics so this control is laid out below
    Android's status bar. Each retry is allowed only after a fresh hierarchy
    proves the drawer is still closed and the enabled trigger remains visible.
    The drawer's Close navigation control remains the sole success condition.
    """
    deadline = time.monotonic() + timeout
    root = dump_tree()
    current = tree_text(root)
    if "Close navigation" in current:
        return current

    if "Open workspace navigation" not in current:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AssertionError(
                "Timed out waiting for workspace navigation trigger. "
                f"Last visible hierarchy:\\n{current[:6000]}"
            )
        wait_for_text_scrolling_to_top(
            "Open workspace navigation",
            timeout=max(1, int(remaining)),
            label="workspace navigation trigger",
        )
        root = dump_tree()
        current = tree_text(root)
        if "Close navigation" in current:
            return current

    attempts = 2
    last_root: ET.Element | None = root

    def enabled_trigger(tree: ET.Element | None) -> ET.Element | None:
        if tree is None:
            return None
        return next(
            (
                node for node in tree.iter("node")
                if node.attrib.get("content-desc", "").strip() == "Open workspace navigation"
                and node.attrib.get("clickable") == "true"
                and node.attrib.get("enabled") == "true"
                and bounds_center(node.attrib.get("bounds", "")) is not None
            ),
            None,
        )

    for attempt in range(1, attempts + 1):
        current = tree_text(root)
        if "Close navigation" in current:
            return current

        trigger = enabled_trigger(root)
        if trigger is None:
            break

        require_android_control_below_status_bar(
            trigger,
            label="Open workspace navigation",
        )

        remaining = deadline - time.monotonic()
        retry_reserve = 8 if attempt < attempts else 0
        tap_budget = min(4, int(remaining - retry_reserve))
        if tap_budget < 1:
            break

        print(
            "ANDROID_WORKSPACE_DRAWER_OPEN_ATTEMPT: "
            f"{attempt}/{attempts}; "
            f"bounds={trigger.attrib.get('bounds', '')}",
            flush=True,
        )
        tap_text("Open workspace navigation", timeout=tap_budget)

        # Reserve enough time for the second physical tap and its state check.
        # Poll using fresh, single-attempt UI snapshots; don't burn the retry
        # budget on dump_tree's four-attempt recovery loop.
        remaining = deadline - time.monotonic()
        # Older/slow emulator APIs can take several seconds to deliver a
        # fresh accessibility tree after a React Native modal transition.
        # Spend more of the overall deadline observing; a missing snapshot is
        # never evidence that the open drawer failed to render.
        observe_budget = min(10, int(remaining - retry_reserve))
        if observe_budget < 1:
            break

        opened_text, observed_root = wait_for_workspace_drawer_state(observe_budget)
        if opened_text and "Close navigation" in opened_text:
            return opened_text

        if observed_root is None:
            break
        last_root = observed_root
        root = observed_root
        trigger_still_available = enabled_trigger(observed_root) is not None
        if not trigger_still_available:
            break

        if attempt < attempts:
            print(
                "ANDROID_WORKSPACE_DRAWER_OPEN_RETRY: the drawer is still closed "
                "and its enabled trigger remains visible in a fresh hierarchy; "
                "retrying the real action.",
                flush=True,
            )
            time.sleep(0.25)

    last_visible = tree_text(last_root) if last_root is not None else current
    raise AssertionError(
        "Timed out waiting for workspace navigation drawer opened: "
        "('Close navigation',). Last visible hierarchy:\\n"
        + last_visible[:6000]
    )


def tap_edit_field(label: str, attempts: int = 5) -> None:
    """Reveal, tap and focus a native input using fresh Android hierarchies.

    Empty-state/help text can make the first search field taller and push the
    next field below the fixed search card. If the requested EditText is not in
    the visible tree, scroll the containing search panel and look again. Never
    reuse coordinates from a previous layout or from before the swipe.
    """
    last_state = "field was not found"
    for attempt in range(1, attempts + 1):
        root = dump_tree()
        candidates = []
        for node in root.iter("node"):
            description = node.attrib.get("content-desc", "").strip()
            text_value = node.attrib.get("text", "").strip()
            klass = node.attrib.get("class", "")
            if (description == label or text_value == label) and "EditText" in klass:
                center = bounds_center(node.attrib.get("bounds", ""))
                if center:
                    candidates.append((center, node.attrib.get("bounds", "")))

        if not candidates:
            last_state = (
                f"field {label!r} is not currently visible in the Android hierarchy "
                f"(attempt {attempt}/{attempts})"
            )
            if attempt < attempts and scroll_input_container_into_view(label, root):
                continue
            if attempt < attempts:
                time.sleep(0.35)
                continue
            visible = "\n".join(
                filter(None, (node_value(node) for node in root.iter("node")))
            )
            raise AssertionError(
                f"Could not locate native input field {label!r} after scrolling the search panel. "
                f"{last_state}. Last visible hierarchy:\n{visible[:6000]}"
            )

        (x, y), bounds = candidates[0]
        print(
            f"ANDROID_EDIT_FIELD_TARGET: label={label!r}, bounds={bounds}, center=({x},{y})",
            flush=True,
        )
        run_adb("shell", "input", "tap", str(x), str(y))

        focus_deadline = time.monotonic() + 3
        while time.monotonic() < focus_deadline:
            focused_tree = dump_tree()
            for node in focused_tree.iter("node"):
                description = node.attrib.get("content-desc", "").strip()
                text_value = node.attrib.get("text", "").strip()
                klass = node.attrib.get("class", "")
                if (
                    "EditText" in klass
                    and (description == label or text_value == label)
                    and node.attrib.get("focused", "").lower() == "true"
                ):
                    print(f"ANDROID_EDIT_FIELD_FOCUSED: {label}", flush=True)
                    return
            time.sleep(0.25)
        last_state = f"field {label!r} did not become focused on attempt {attempt}/{attempts}"

    raise AssertionError(f"Android input focus verification failed: {last_state}")


def tap_search_result(value: str, max_swipes: int = 4) -> None:
    """Select a GEO suggestion, scrolling only the Rider's inner search panel.

    The pickup/destination fields and their result cards live in a fixed-height
    nested ScrollView. On compact Android layouts UIAutomator can expose the
    suggestion text while clipping its clickable Pressable bounds. Reuse the
    panel-specific scroll recovery used by tap_edit_field; never guess screen
    coordinates or swipe the outer page/map.
    """
    if max_swipes < 0:
        raise ValueError("max_swipes must be zero or greater")

    observation_timeout = 8
    last_error: AssertionError | None = None
    for attempt in range(max_swipes + 1):
        try:
            tap_text(value, timeout=observation_timeout)
            print(
                f"PASS: selected GEO suggestion after {attempt} inner-panel scroll(s): {value}",
                flush=True,
            )
            return
        except AssertionError as error:
            last_error = error

        # A failed hierarchy snapshot says nothing about whether the suggestion
        # is visible. Retry the same screen; never swipe away a result that may
        # already be present and clickable.
        if ui_hierarchy_observation_unavailable(last_error):
            print(
                "ANDROID_UI_TREE_OBSERVATION_RETRY: GEO suggestion hierarchy "
                "was unavailable; retrying without an inner-panel gesture.",
                flush=True,
            )
            if attempt < max_swipes:
                time.sleep(0.25)
                continue
            break

        if attempt >= max_swipes:
            break

        root = dump_tree()
        if not scroll_input_container_into_view("place suggestion", root):
            raise AssertionError(
                f"Could not reveal GEO suggestion {value!r}: "
                "the Rider search panel has no visible scroll container."
            ) from last_error
        time.sleep(0.5)

    raise AssertionError(
        f"Could not reveal and select GEO suggestion {value!r} "
        f"after {max_swipes} inner search-panel scroll(s)."
    ) from last_error


def clear_edit_field(label: str, max_chars: int = 120) -> None:
    """Clear a focused native search field and prove it is empty."""
    if max_chars < 1:
        raise ValueError("max_chars must be at least one")
    tap_edit_field(label)
    run_adb("shell", "input", "keyevent", "KEYCODE_MOVE_END")
    run_adb("shell", "input", "keyevent", *("KEYCODE_DEL",) * max_chars)

    placeholder_by_label = {
        "Pickup": "Search pickup",
        "Destination": "Where to?",
    }
    deadline = time.monotonic() + 5
    last_value = None
    while time.monotonic() < deadline:
        root = dump_tree()
        field = next(
            (
                node for node in root.iter("node")
                if "EditText" in node.attrib.get("class", "")
                and node.attrib.get("content-desc", "").strip() == label
            ),
            None,
        )
        if field is not None:
            last_value = field.attrib.get("text", "")
            if last_value in ("", placeholder_by_label.get(label, "")):
                print(f"PASS: cleared native {label} input.", flush=True)
                return
        time.sleep(0.25)
    raise AssertionError(
        f"Could not clear native {label!r} input; last value was {last_value!r}."
    )


def tap_suggestion_chip(value: str, max_swipes: int = 4) -> None:
    """Tap a personal/area destination chip inside the Rider's search panel."""
    observation_timeout = 8
    last_error: AssertionError | None = None
    for attempt in range(max_swipes + 1):
        try:
            tap_text(value, timeout=observation_timeout)
            print(
                f"PASS: selected destination suggestion chip after {attempt} "
                f"inner-panel scroll(s): {value}",
                flush=True,
            )
            return
        except AssertionError as error:
            last_error = error
        if ui_hierarchy_observation_unavailable(last_error):
            print(
                "ANDROID_UI_TREE_OBSERVATION_RETRY: destination chip hierarchy "
                "was unavailable; retrying without an inner-panel gesture.",
                flush=True,
            )
            if attempt < max_swipes:
                time.sleep(0.25)
                continue
            break
        if attempt >= max_swipes:
            break
        root = dump_tree()
        if not scroll_input_container_into_view("suggested destination chip", root):
            raise AssertionError(
                "Could not reveal the destination suggestion chip inside the Rider search panel."
            ) from last_error
        time.sleep(0.5)
    raise AssertionError(
        f"Could not reveal and select destination suggestion chip {value!r} "
        f"after {max_swipes} inner search-panel scroll(s)."
    ) from last_error


def type_text(value: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9._@+-]+", value):
        raise ValueError("The synthetic CI test value contains unsupported input characters.")
    run_adb("shell", "input", "text", value)
    time.sleep(0.25)


def type_text_verified(label: str, value: str, attempts: int = 4) -> None:
    """Enter a complete value and verify Android retained every character.

    Android's shell input command can occasionally lose trailing key events
    while a controlled React Native TextInput is triggering its debounced GEO
    search. Read the live EditText value after each injection and append only
    the missing suffix. Never clear, replace, or type into an unexpected or
    unfocused field.
    """
    if not re.fullmatch(r"[A-Za-z0-9._@+-]+", value):
        raise ValueError("The synthetic CI test value contains unsupported input characters.")
    if attempts < 1:
        raise ValueError("attempts must be at least one")

    placeholder_by_label = {
        "Pickup": "Search pickup",
        "Destination": "Where to?",
    }
    last_value = ""
    for attempt in range(1, attempts + 1):
        root = dump_tree()
        field = next(
            (
                node for node in root.iter("node")
                if "EditText" in node.attrib.get("class", "")
                and node.attrib.get("content-desc", "").strip() == label
            ),
            None,
        )
        if field is None:
            raise AssertionError(
                f"Cannot verify typed value: native {label!r} EditText is absent."
            )
        if field.attrib.get("focused", "").lower() != "true":
            raise AssertionError(
                f"Cannot continue typing {label!r}: the native input is no longer focused."
            )

        current = field.attrib.get("text", "")
        last_value = current
        if current == value:
            print(
                f"PASS: verified complete native {label} input ({len(value)} characters).",
                flush=True,
            )
            return
        if current == placeholder_by_label.get(label, ""):
            current = ""
        if not value.startswith(current):
            raise AssertionError(
                f"Refusing to overwrite unexpected {label!r} text. "
                f"Expected a prefix of {value!r}, found {last_value!r}."
            )

        missing = value[len(current):]
        if not missing:
            raise AssertionError(
                f"Native {label!r} input verification stalled at {last_value!r}."
            )
        print(
            f"ANDROID_INPUT_RETRY: {label} retained {len(current)}/{len(value)} "
            f"characters; appending only the missing {len(missing)}.",
            flush=True,
        )
        type_text(missing)
        # Allow the TextInput value and its debounced search state to settle
        # before taking a fresh accessibility snapshot.
        time.sleep(0.45)

    raise AssertionError(
        f"Native {label!r} input remained incomplete after {attempts} verified "
        f"attempts: expected {value!r}, last observed {last_value!r}."
    )


def dismiss_aosp_keyboard_contacts_prompt(timeout: int = 5) -> bool:
    """Deny the optional AOSP keyboard contacts prompt used by older AVD images.

    Android 7.x default system images can surface this OS permission sheet the
    first time Android Keyboard (AOSP) receives text input. It overlays the
    app's sign-in button and makes the background button appear to UIAutomator
    without usable bounds. AFCON360's login flow does not require keyboard
    contacts access, so deny only this known prompt and verify it closes.
    """
    deadline = time.monotonic() + timeout
    prompt = "Allow Android Keyboard (AOSP) to access your contacts?"
    while time.monotonic() < deadline:
        root = dump_tree()
        visible = " ".join(
            value for value in (node_value(node) for node in root.iter("node")) if value
        )
        if prompt in visible:
            tap_text("DENY", timeout=8)
            verify_deadline = time.monotonic() + 8
            while time.monotonic() < verify_deadline:
                root = dump_tree()
                visible = " ".join(
                    value for value in (node_value(node) for node in root.iter("node")) if value
                )
                if prompt not in visible:
                    print(
                        "ANDROID_SYSTEM_PERMISSION_HANDLED: denied optional "
                        "AOSP keyboard contacts access.",
                        flush=True,
                    )
                    return True
                time.sleep(0.4)
            raise AssertionError(
                "The AOSP keyboard contacts permission dialog remained visible after DENY."
            )
        time.sleep(0.4)
    return False


LOCATION_PROMPT_QUESTION = "access this device's location"
LOCATION_PRECISE_LABEL = "Precise"
# Android renamed this grant across releases. While-in-use is required in every
# case: "Only this time" / "Allow this time only" lapse inside one journey, and a
# lapsed grant re-raises the sheet on top of a later fare or status assertion.
LOCATION_ALLOW_LABELS = (
    "While using the app",
    "Allow only while using the app",
    "ALLOW",
)
LOCATION_PROMPT_CAPTURES = 0


def normalize_ui_text(value: str) -> str:
    """Fold the two ways Android decorates a system-dialog label.

    Punctuation: the permission controller writes its question and its decline
    button with a curly apostrophe (U+2019) rather than the ASCII one every other
    string in this script is written with.

    Case: the grant buttons are title-cased on some releases ("While using the
    app") and fully capitalised on others ("WHILE USING THE APP", observed on the
    API 34 and API 37 emulator images). A case-sensitive comparison finds the
    button on one Android and reports the sheet as having no grant control at all
    on another.
    """
    return value.replace("\u2019", "'").replace("\u2018", "'").strip().casefold()


def location_prompt_is_visible(root: ET.Element) -> bool:
    """True only for Android's runtime location permission sheet.

    Match the question Android asks rather than the app name inside it: the
    Preview and production builds name themselves differently on one dialog.
    """
    for node in root.iter("node"):
        value = normalize_ui_text(node_value(node))
        if "allow" in value and LOCATION_PROMPT_QUESTION in value:
            return True
    return False


def find_prompt_control(root: ET.Element, label: str) -> ET.Element | None:
    """Return the clickable, enabled node carrying a system-dialog label.

    Both sides go through normalize_ui_text, so a control is found whichever
    apostrophe Android printed and whichever letter case that release uses, and a
    caller may spell the label either way. Comparison stays exact otherwise: an
    uppercase "ALLOW" must not match "DON'T ALLOW".

    Never fall back to a non-clickable text node or a guessed coordinate: a tap
    that does not land on the control is how a stale dialog survives a verdict
    that it was handled.
    """
    wanted = normalize_ui_text(label)
    for node in root.iter("node"):
        text_value = normalize_ui_text(node.attrib.get("text", ""))
        description = normalize_ui_text(node.attrib.get("content-desc", ""))
        if text_value != wanted and description != wanted:
            continue
        if node.attrib.get("clickable") != "true":
            continue
        if node.attrib.get("enabled") == "false":
            continue
        if bounds_center(node.attrib.get("bounds", "")) is None:
            continue
        return node
    return None


def tap_prompt_control(root: ET.Element, labels: str | tuple[str, ...]) -> bool:
    """Tap the first verified control carrying one of ``labels``, or report none.

    Label sets let one helper serve the wording Android changed between releases
    without ever falling back to an unverified coordinate.
    """
    if isinstance(labels, str):
        labels = (labels,)
    for label in labels:
        node = find_prompt_control(root, label)
        if node is None:
            continue
        center = bounds_center(node.attrib.get("bounds", ""))
        if center is None:
            continue
        print(
            "ANDROID_LOCATION_PROMPT_TAP: "
            + json.dumps(
                {
                    "label": label,
                    "class": node.attrib.get("class", ""),
                    "checked": node.attrib.get("checked", ""),
                    "bounds": node.attrib.get("bounds", ""),
                    "center": list(center),
                },
                sort_keys=True,
            ),
            flush=True,
        )
        run_adb("shell", "input", "tap", str(center[0]), str(center[1]))
        time.sleep(0.7)
        return True
    return False


def capture_location_prompt() -> None:
    """Keep visual proof that the first-use permission flow was really driven.

    The screenshot is the only artifact that distinguishes an answered sheet from
    a skipped one. A failing screencap must not fail the journey, so report it.
    """
    global LOCATION_PROMPT_CAPTURES
    LOCATION_PROMPT_CAPTURES += 1
    name = f"06a-android-location-permission-{LOCATION_PROMPT_CAPTURES}"
    try:
        save_screen(name)
    except Exception as error:
        print(
            f"WARN: could not capture the Android location sheet as {name}: "
            f"{type(error).__name__}: {error}",
            flush=True,
        )


def resolve_android_location_prompt(root: ET.Element, dismiss_timeout: int = 12) -> bool:
    """Drive the rider screen's first-use location sheet the way a rider does.

    RideScreen asks for while-in-use location once when the booking screen opens;
    that is the intended product flow, so it is settled on screen rather than
    hidden by granting the permission from ADB before launch. Choose Precise,
    then allow while using the app, then prove the sheet closed.

    "While using the app" is deliberate: "Only this time" lets the grant lapse
    inside the same journey, so a later fix would re-raise the sheet on top of a
    fare or status assertion. Every step fails closed on unverified state.
    """
    if not location_prompt_is_visible(root):
        return False
    capture_location_prompt()

    # An Android image with no accuracy row grants outright; where the row is
    # present, require it to report Precise instead of trusting the default.
    precise = find_prompt_control(root, LOCATION_PRECISE_LABEL)
    if precise is None:
        print(
            "ANDROID_LOCATION_PROMPT: this Android image exposes no "
            "Precise/Approximate selector.",
            flush=True,
        )
    elif precise.attrib.get("checked") == "true":
        print("ANDROID_LOCATION_PROMPT: Precise accuracy is already selected.", flush=True)
    else:
        tap_prompt_control(root, LOCATION_PRECISE_LABEL)
        select_deadline = time.monotonic() + 8
        while True:
            root = dump_tree()
            precise = find_prompt_control(root, LOCATION_PRECISE_LABEL)
            if precise is not None and precise.attrib.get("checked") == "true":
                print("PASS: Android location sheet set to Precise accuracy.", flush=True)
                break
            if not location_prompt_is_visible(root):
                raise AssertionError(
                    "The Android location sheet closed while Precise accuracy was "
                    "being selected, so the grant was never driven through the UI. "
                    "Visible hierarchy:\n" + tree_text(root)[:2000]
                )
            if time.monotonic() >= select_deadline:
                raise AssertionError(
                    "The Android location sheet did not report Precise accuracy "
                    "after the selector was tapped. Visible hierarchy:\n"
                    + tree_text(root)[:2000]
                )
            time.sleep(0.4)

    root = dump_tree()
    if not location_prompt_is_visible(root):
        raise AssertionError(
            "The Android location sheet closed before an explicit grant was tapped, "
            "so the first-use flow was not completed through the UI. "
            "Visible hierarchy:\n" + tree_text(root)[:2000]
        )
    if not tap_prompt_control(root, LOCATION_ALLOW_LABELS):
        raise AssertionError(
            "The Android location sheet is visible but exposes no tappable "
            "while-in-use grant control. Visible hierarchy:\n" + tree_text(root)[:2000]
        )

    deadline = time.monotonic() + dismiss_timeout
    while time.monotonic() < deadline:
        root = dump_tree()
        if not location_prompt_is_visible(root):
            print(
                "ANDROID_SYSTEM_PERMISSION_HANDLED: granted while-in-use location "
                "through the Android sheet.",
                flush=True,
            )
            return True
        time.sleep(0.4)
    raise AssertionError(
        "The Android location permission sheet remained visible after "
        "'While using the app' was tapped. Visible hierarchy:\n" + tree_text(root)[:2000]
    )


def save_screen(name: str) -> None:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    data = subprocess.run(
        ["adb", "exec-out", "screencap", "-p"],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ).stdout
    # Preserve the visual checkpoint even if Android's accessibility bridge
    # transiently fails to provide a hierarchy snapshot.
    (EVIDENCE / f"{name}.png").write_bytes(data)
    root = dump_tree()
    (EVIDENCE / f"{name}.xml").write_bytes(ET.tostring(root, encoding="utf-8"))
    (EVIDENCE / f"{name}.txt").write_text(
        "\n".join(filter(None, (node_value(node) for node in root.iter("node")))),
        encoding="utf-8",
    )


def return_to_explore() -> None:
    """Return to Explore and normalize its scroll position before checking actions."""
    run_adb("shell", "input", "keyevent", "4")
    time.sleep(1)
    try:
        # The Events card is lower on Explore than the Stays card. After tapping
        # Events, Android restores the previous deep scroll offset on Back, so
        # normalize the page to its top before checking the header. Only the
        # header is asserted here: on shorter viewports the Stays card starts
        # below the fold even at page top, so requiring both labels in one
        # hierarchy asked for a screen the page never renders. Callers reach the
        # Stays action through the scroll-aware tapper instead.
        wait_for_text_scrolling_to_top(
            "Make more of the journey.",
            timeout=20,
            label="Explore after Android Back",
        )
    except AssertionError:
        # If Back leaves us on another tab, explicitly select Explore and repeat
        # the same scroll normalization rather than trusting a preserved offset.
        tap_text("Explore Pamoja", last=True, allow_tab_bar=True)
        wait_for_text_scrolling_to_top(
            "Make more of the journey.",
            timeout=20,
            label="Explore tab after Android Back",
        )


def save_failure_diagnostics() -> None:
    """Capture safe device diagnostics before the emulator action shuts down."""
    EVIDENCE.mkdir(parents=True, exist_ok=True)

    def capture(name: str, *args: str) -> None:
        try:
            result = subprocess.run(
                ["adb", *args], check=False, text=True,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=45,
            )
            (EVIDENCE / name).write_text(result.stdout or "", encoding="utf-8")
        except Exception as error:
            (EVIDENCE / name).write_text(
                f"Diagnostic command failed: {type(error).__name__}: {error}\n",
                encoding="utf-8",
            )

    try:
        image = subprocess.run(
            ["adb", "exec-out", "screencap", "-p"],
            check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45,
        ).stdout
        if image:
            (EVIDENCE / "failure-screen.png").write_bytes(image)
    except Exception as error:
        (EVIDENCE / "failure-screen-error.txt").write_text(
            f"{type(error).__name__}: {error}\n", encoding="utf-8",
        )

    app_pid = run_adb("shell", "pidof", PACKAGE, check=False).strip().split()
    capture("failure-process.txt", "shell", "pidof", PACKAGE)
    if app_pid:
        # App-specific logs are small and remain useful even when emulator
        # services generate thousands of unrelated logcat records.
        capture("failure-app-logcat.txt", "logcat", "-d", f"--pid={app_pid[0]}", "-v", "threadtime")
        capture("failure-app-process-status.txt", "shell", "cat", f"/proc/{app_pid[0]}/status")
    capture("failure-logcat-full.txt", "logcat", "-b", "all", "-d", "-t", "4000")
    capture(
        "failure-logcat-errors.txt", "logcat", "-d", "-t", "4000",
        "AndroidRuntime:E", "ReactNativeJS:E", "ReactNative:E", "Expo:E",
        "system_server:E", "PackageManager:E", "PackageManagerService:E",
        "ActivityManager:E", "installd:E", "*:S",
    )
    capture("failure-foreground-activity.txt", "shell", "dumpsys", "activity", "activities")
    capture("failure-activity-top.txt", "shell", "dumpsys", "activity", "top")
    capture("failure-focused-window.txt", "shell", "dumpsys", "window", "windows")
    capture("failure-package-path.txt", "shell", "pm", "path", PACKAGE)
    capture("failure-app-meminfo.txt", "shell", "dumpsys", "meminfo", PACKAGE)
    capture("failure-last-anr.txt", "shell", "dumpsys", "activity", "lastanr")
    capture("failure-ui-dump-command.txt", "shell", "uiautomator", "dump", UI_XML)
    capture("failure-ui-hierarchy.xml", "shell", "cat", UI_XML)



def wait_for_android_package_manager(timeout: int = 120, stable_checks: int = 3) -> None:
    """Wait for several consecutive successful Package Manager Binder checks.

    Some Android 17 CI emulator boots report sys.boot_completed before the
    package service is usable, or briefly expose the service before it drops.
    Requiring consecutive successful checks avoids treating one brief response
    as proof that Android is ready to install an APK.
    """
    deadline = time.monotonic() + timeout
    last_service = ""
    last_packages = ""
    consecutive_ready = 0
    while time.monotonic() < deadline:
        last_service = run_adb("shell", "service", "check", "package", check=False)
        last_packages = run_adb("shell", "pm", "list", "packages", check=False)
        package_service_ready = "found" in last_service.lower()
        package_list_ready = any(
            line.strip().startswith("package:")
            for line in last_packages.splitlines()
        )
        if package_service_ready and package_list_ready:
            consecutive_ready += 1
            if consecutive_ready >= stable_checks:
                print(
                    "ANDROID_PACKAGE_MANAGER_READY: system package service "
                    f"responded successfully {stable_checks} consecutive times.",
                    flush=True,
                )
                return
        else:
            consecutive_ready = 0
        time.sleep(2)

    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "package-manager-readiness.txt").write_text(
        "service check output:\n"
        + last_service
        + "\npackage list output:\n"
        + last_packages
        + "\n",
        encoding="utf-8",
    )
    raise RuntimeError(
        "ANDROID_TEST_INFRA_FAILURE: Android reported boot completion but its "
        f"Package Manager service did not remain usable for {stable_checks} "
        f"consecutive checks within {timeout} seconds."
    )


def wait_for_android_hostname_resolution(
    hostname: str = "u.expo.dev",
    timeout: int = 120,
    stable_checks: int = 2,
) -> str:
    """Wait until the emulator can resolve the EAS Update host before app startup.

    Expo Updates checks on launch. If Android reports boot complete while its
    DNS resolver is not yet ready, the app immediately falls back to its
    embedded JS bundle and does not prove the newly published OTA update loaded.
    Confirm DNS first, then let the normal ON_LOAD update check run in the app.
    ICMP echo replies are not required; only the DNS-resolved address in ping's
    initial line is used as the readiness signal.
    """
    if not hostname or stable_checks < 1 or timeout < 1:
        raise ValueError("Hostname, timeout and stable_checks must be valid.")

    deadline = time.monotonic() + timeout
    consecutive_ready = 0
    resolved_address = ""
    last_probe = "DNS probe has not run."

    while time.monotonic() < deadline:
        last_probe = run_adb(
            "shell", "ping", "-c", "1", "-W", "2", hostname,
            check=False,
            timeout=8,
        )
        match = re.search(
            rf"(?im)^PING\s+{re.escape(hostname)}\s+\((?P<address>[^)]+)\)",
            last_probe,
        )
        if match:
            resolved_address = match.group("address").strip()
            consecutive_ready += 1
            if consecutive_ready >= stable_checks:
                print(
                    "ANDROID_OTA_DNS_READY: "
                    f"{hostname} resolved to {resolved_address} "
                    f"({stable_checks} consecutive checks).",
                    flush=True,
                )
                return resolved_address
        else:
            consecutive_ready = 0
        time.sleep(2)

    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "ota-dns-readiness.txt").write_text(
        f"hostname={hostname}\n"
        f"stable_checks_required={stable_checks}\n"
        f"last_probe_output:\n{last_probe}\n",
        encoding="utf-8",
    )
    raise RuntimeError(
        "ANDROID_TEST_INFRA_FAILURE: the Android emulator could not resolve "
        f"{hostname!r} within {timeout}s. The E2E OTA update cannot be verified; "
        "the journey will not count the APK's embedded fallback bundle as a pass. "
        f"Last DNS probe: {last_probe[-1200:]}"
    )


def install_user_apk_with_retries(apk_path: str, attempts: int = 3) -> None:
    """Retry only when Android's Package Manager Binder service has broken."""
    for attempt in range(1, attempts + 1):
        try:
            run_adb("install", "--no-streaming", apk_path)
            return
        except RuntimeError as error:
            message = str(error).lower()
            transient_package_service_error = (
                "failure calling service package" in message
                or "broken pipe" in message
            )
            if not transient_package_service_error or attempt >= attempts:
                raise

            print(
                "ANDROID_TEST_INFRA_RETRY: Package Manager Binder failed during "
                f"APK install (attempt {attempt}/{attempts}); waiting for a "
                "stable service before retrying.",
                flush=True,
            )
            try:
                wait_for_android_package_manager(timeout=60, stable_checks=5)
            except RuntimeError as readiness_error:
                raise RuntimeError(
                    f"{error}; Package Manager did not recover: {readiness_error}"
                ) from error
            time.sleep(3)



def run_workspace_fixture_command(command: str) -> None:
    """Operate a visual-only scheduled-ride fixture in the disposable E2E database."""
    helper = Path(__file__).with_name("mobile-user-e2e-backend.py")
    result = subprocess.run(
        [sys.executable, str(helper), command],
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=60,
    )
    if result.stdout:
        print(result.stdout.rstrip(), flush=True)
    if result.returncode:
        raise RuntimeError(
            f"Workspace visual fixture command {command!r} failed "
            f"({result.returncode}): {(result.stdout or '')[-3000:]}"
        )


def assert_more_option_selected(label: str, timeout: int = 15) -> None:
    """Wait until a More preference is selected in Android's native accessibility tree.

    The app updates local selection only after SecureStore confirms the write, so
    observing selected=true proves both persistence completion and rendered state.
    """
    deadline = time.monotonic() + timeout
    last_state = "not found"
    while time.monotonic() < deadline:
        try:
            root = dump_tree()
            matches = [
                node for node in root.iter("node")
                if node.attrib.get("content-desc", "").strip() == label
                and node.attrib.get("class", "").endswith(".Button")
            ]
            if len(matches) != 1:
                last_state = f"found {len(matches)} matching native buttons"
            else:
                last_state = "selected=" + matches[0].attrib.get("selected", "false")
                if matches[0].attrib.get("selected", "").lower() == "true":
                    print(f"PASS: More preference {label!r} is selected.", flush=True)
                    return
        except Exception as error:
            last_state = f"{type(error).__name__}: {error}"
        time.sleep(0.35)
    raise AssertionError(
        f"More preference {label!r} did not become selected after the save: {last_state}."
    )


def open_dashboard_account(*, label: str) -> str:
    """Open the user Account screen through the Dashboard workspace, never the More tab."""
    current = visible_text()
    if "Your account." not in current:
        if "Open your account" in current:
            tap_text("Open your account")
        elif "Open Account" in current:
            tap_text("Open Account")
        else:
            # Workspace/app tabs can return to regular app Home. The Home
            # header then exposes the authenticated Account entry point.
            tap_text("Home", last=True, allow_tab_bar=True)
            # HomeHeader scrolls with the Home feed. Reaching the hero heading
            # does not prove the viewport is back at scroll offset zero: the
            # signed-in Account action can still be above the viewport. Wait
            # for the actual authenticated header control as well as the hero
            # content before attempting the Account navigation.
            wait_for_text_scrolling_to_top(
                "Open Account",
                "THE WORLD, OPEN TO YOU",
                "Make every",
                timeout=35,
                label="regular app Home header before opening Dashboard Account",
            )
            tap_text("Open Account")

    return wait_for_text_scrolling_to_top(
        "Your account.",
        timeout=30,
        label=label,
    )


def main() -> None:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    PROGRESS.write_text(json.dumps({"completed_stages": []}, indent=2) + "\n", encoding="utf-8")
    run_adb("wait-for-device")
    wait_for_android_package_manager()
    run_adb("reverse", "tcp:5000", "tcp:5000")
    install_user_apk_with_retries(APK_PATH)
    # The current E2E update is already published to this APK's isolated channel.
    # Wait for emulator DNS before ON_LOAD so a transient boot-time resolver race
    # cannot silently leave the test running the older embedded JS bundle.
    wait_for_android_hostname_resolution("u.expo.dev")
    # Do not launch Pamoja over a HOME process that has not drawn/focused its
    # first window. Older Google APIs images can leave a stale launcher ANR root.
    wait_for_android_launcher_ready()
    # Location is deliberately not pre-granted before launch. RideScreen raises
    # Android's while-in-use prompt when the booking screen first opens and the
    # journey answers that sheet on screen; see resolve_android_location_prompt.
    run_adb("shell", "monkey", "-p", PACKAGE, "-c", "android.intent.category.LAUNCHER", "1")

    initial_home_text = wait_for_text(
        "Make every",
        "THE WORLD, OPEN TO YOU",
        timeout=45,
        label="signed-out curated Pamoja Home",
    )
    require_current_dashboard_tab(initial_home_text)

    # A signed-out user can browse public Home, Wallet and the app-only More area.
    tap_text("Wallet", last=True, allow_tab_bar=True)
    wait_for_text(
        "Power Your Payments with Our Wallet",
        timeout=35,
        label="signed-out Wallet guest page",
    )
    wait_for_text_scrolling(
        "Why use our Wallet?",
        timeout=25,
        label="signed-out Wallet benefits",
    )
    save_screen("01-wallet-guest")
    mark_stage("signed_out_wallet_guest")

    tap_text("More", last=True, allow_tab_bar=True)
    more_text = wait_for_text(
        "Language preference",
        "Region preference",
        timeout=35,
        label="signed-out More app settings",
    )
    if "Sign in securely" in more_text or "Your account." in more_text:
        raise AssertionError(
            "More must remain an app/system management screen, not a sign-in or user Account surface."
        )
    save_screen("01-more-signed-out")
    mark_stage("signed_out_more_app_settings")

    # Change non-default preferences and prove they are reflected by native
    # selected-state accessibility, not merely by transient button colour.
    tap_text("Kiswahili")
    wait_for_text(
        "Preferences saved securely on this device.",
        timeout=20,
        label="language preference save confirmation",
    )
    assert_more_option_selected("Kiswahili")
    tap_text("Kenya")
    wait_for_text(
        "Preferences saved securely on this device.",
        timeout=20,
        label="region preference save confirmation",
    )
    assert_more_option_selected("Kenya")
    save_screen("01-more-preferences-selected")

    # A process restart is a remount boundary. Restore More and verify that the
    # SecureStore-backed language/region selections survive it while signed out.
    run_adb("shell", "am", "force-stop", PACKAGE)
    time.sleep(1)
    run_adb("shell", "monkey", "-p", PACKAGE, "-c", "android.intent.category.LAUNCHER", "1")
    wait_for_text(
        "THE WORLD, OPEN TO YOU",
        "Make every",
        "journey matter.",
        timeout=45,
        label="signed-out Home after More preference persistence restart",
    )
    tap_text("More", last=True, allow_tab_bar=True)
    wait_for_text(
        "Language preference",
        "Region preference",
        timeout=30,
        label="More after preference persistence restart",
    )
    assert_more_option_selected("Kiswahili")
    assert_more_option_selected("Kenya")
    save_screen("01-more-preferences-restored-after-restart")

    # Restore the neutral defaults so later steps and screenshots do not rely
    # on an artificial locale/region choice.
    tap_text("English")
    wait_for_text("Preferences saved securely on this device.", timeout=20, label="restore default language preference")
    tap_text("International")
    wait_for_text("Preferences saved securely on this device.", timeout=20, label="restore default region preference")
    assert_more_option_selected("English")
    assert_more_option_selected("International")
    save_screen("01-more-preferences-defaults-restored")

    tap_text("Home", last=True, allow_tab_bar=True)
    wait_for_text(
        "THE WORLD, OPEN TO YOU",
        "Make every",
        timeout=35,
        label="public Home before sign-in",
    )
    tap_text("Sign in")
    wait_for_text(
        "Sign in securely",
        "Username or email",
        label="standalone sign-in route",
    )
    save_screen("01-login")
    mark_stage("login_screen")

    tap_edit_field("Username or email")
    type_text(USERNAME)
    dismiss_aosp_keyboard_contacts_prompt(timeout=2)

    # Close the keyboard before measuring Password. On some AOSP/Gboard
    # versions the form resizes when the IME appears; using pre-resize bounds
    # can tap a keyboard key instead of the Password input.
    run_adb("shell", "input", "keyevent", "4")
    time.sleep(0.5)
    tap_edit_field("Password")
    type_text(PASSWORD)
    dismiss_aosp_keyboard_contacts_prompt(timeout=2)
    run_adb("shell", "input", "keyevent", "4")
    time.sleep(0.5)
    tap_text("Sign in securely", require_enabled=True)

    # The standalone /login route redirects back to public Home after auth.
    signed_in_home = wait_for_text(
        "THE WORLD, OPEN TO YOU",
        "Make every",
        "journey matter.",
        timeout=45,
        label="authenticated Home after standalone sign-in",
    )
    save_screen("02-home-after-sign-in")

    # The Home header is the user Account entry point; More stays app-only.
    tap_text("Open Account")
    account_text = wait_for_text(
        "Your account.",
        USERNAME,
        EMAIL,
        timeout=45,
        label="authenticated Dashboard Account after Home header sign-in",
    )
    if USERNAME not in account_text or EMAIL not in account_text:
        raise AssertionError(
            "The Dashboard Account route did not reveal the authenticated synthetic user's identity."
        )
    save_screen("02-dashboard-account-authenticated")
    mark_stage("authenticated_account")

    workspace_visual_audit = (
        os.environ.get("AFCON360_E2E_WORKSPACE_VISUAL_AUDIT") == "true"
    )
    if workspace_visual_audit:
        # Exercise the workspace with a genuinely empty activity feed before
        # creating the isolated next-ride visual fixture.
        tap_text("Dashboard", last=True, allow_tab_bar=True)
        wait_for_text(
            "NEXT UP",
            "No plans yet",
            "Plan a trip",
            "Your Activity",
            timeout=45,
            label="workspace Home without an upcoming ride",
        )
        save_screen("02-workspace-home-no-ride")
        mark_stage("workspace_home_no_ride")

        # Wait for the authenticated bell's live unread count. Its accessible
        # label intentionally changes from "Open notifications" to
        # "Notifications, N unread" when the badge is populated.
        bell_text = ""
        bell_match = None
        bell_deadline = time.monotonic() + 20
        while time.monotonic() < bell_deadline:
            bell_text = visible_text()
            bell_match = re.search(r"Notifications,\s+(\d+)\s+unread", bell_text)
            if bell_match:
                break
            time.sleep(0.5)
        if bell_match is None or int(bell_match.group(1)) < 2:
            raise AssertionError(
                "The authenticated Home bell must expose at least the two seeded "
                f"unread notifications. Visible hierarchy: {bell_text[:4000]}"
            )
        # Open the exact accessible bell label after confirming its unread count.
        tap_text(bell_match.group(0), timeout=20)

        # Exercise the shared notification inbox with seeded disposable User rows:
        # module filtering, opening/marking one read, and mark-all-read.
        inbox_text = wait_for_text(
            "Notifications",
            "Native E2E Transport update",
            "Native E2E Events update",
            timeout=35,
            label="authenticated shared notification inbox",
        )
        save_screen("02a-workspace-notifications")
        tap_text("Transport")
        transport_text = wait_for_text(
            "Notifications",
            "Native E2E Transport update",
            timeout=20,
            label="Transport-only notification filter",
        )
        if "Native E2E Events update" in transport_text:
            raise AssertionError("The Transport notification filter leaked an Events notification.")
        tap_text("Everywhere")
        wait_for_text(
            "Native E2E Transport update",
            "Native E2E Events update",
            timeout=20,
            label="all-module notification inbox",
        )
        tap_text("Native E2E Transport update")
        wait_for_text(
            "Native E2E Transport update",
            "Your Pamoja ride update is ready to review.",
            timeout=15,
            label="notification detail after opening an unread item",
        )
        tap_text("Close notification")
        tap_text("Unread notifications")
        unread_text = wait_for_text(
            "Notifications",
            "Native E2E Events update",
            timeout=20,
            label="single notification marked read",
        )
        if "Native E2E Transport update" in unread_text:
            raise AssertionError("The already-read Transport notification remained in the Unread filter.")
        tap_text("Mark all read")
        wait_for_text(
            "You’re all caught up",
            timeout=20,
            label="all notifications marked read",
        )
        save_screen("02b-notifications-all-read")
        tap_text("All")
        wait_for_text(
            "Native E2E Transport update",
            "Native E2E Events update",
            timeout=20,
            label="read notifications remain available in All",
        )
        tap_text("Back")
        wait_for_text(
            "NEXT UP",
            "No plans yet",
            timeout=20,
            label="workspace Home after notification journey",
        )
        wait_for_text_scrolling(
            "Your Activity",
            timeout=20,
            label="workspace Home Activity section after notification journey",
        )

        # Preserve and verify the existing route back to the regular app.
        open_workspace_navigation()
        wait_for_text("Return to app Home", timeout=20, label="workspace drawer return action")
        save_screen("02b-workspace-navigation-drawer")
        tap_text("Return to app Home", allow_drawer_footer=True)
    else:
        # Keep the regular authenticated journey lightweight on the 14 Android
        # compatibility-matrix emulators; the detailed workspace audit runs
        # once on the primary Pixel 7/API 36 emulator.
        tap_text("Home", last=True, allow_tab_bar=True)

    wait_for_text(
        "THE WORLD, OPEN TO YOU",
        "Make every",
        "journey matter.",
        timeout=35,
        label="authenticated curated Pamoja Home",
    )
    save_screen("02-home")
    wait_for_text_scrolling(
        "Open your Pamoja wallet",
        timeout=35,
        label="updated curated Home wallet card",
    )
    save_screen("02a-home-wallet-card")
    mark_stage("authenticated_home")

    if workspace_visual_audit:
        # Insert one confirmed scheduled ride only after proving the genuine
        # no-ride state. It lives in disposable PostgreSQL, with no Wallet
        # invoice or payment transaction, and is removed before backend asserts.
        run_workspace_fixture_command("seed-workspace-next-ride")
        try:
            open_dashboard_account(label="Dashboard Account before next-ride workspace re-entry")
            tap_text("Dashboard", last=True, allow_tab_bar=True)
            wait_for_text(
                "Your next ride",
                "Pamoja E2E Pickup",
                "Pamoja E2E Destination",
                "View ride",
                timeout=45,
                label="workspace Home with a real future scheduled ride",
            )
            save_screen("02c-workspace-home-next-ride")
            mark_stage("workspace_home_next_ride")

            # Capture every real workspace module's active tab label. The
            # long Public Profile and Edit Profile titles get their own
            # screenshots to expose truncation or overflow.
            module_tabs = (
                ("Events", "events"),
                ("Wallet", "wallet"),
                ("Rides", "rides"),
                ("Stays", "stays"),
                ("Tourism", "tourism"),
                ("Become a Partner", "become-a-partner"),
                ("Public Profile", "public-profile"),
                ("Account", "account"),
                ("Edit Profile", "edit-profile"),
                ("Settings", "settings"),
            )
            logout_requests_before_workspace_navigation = auth_logout_request_count()
            for label, slug in module_tabs:
                open_workspace_navigation()
                tap_text_scrolling(
                    label,
                    last=True,
                    allow_drawer_navigation=True,
                    max_swipes=4,
                )
                workspace_screen = wait_for_text(
                    label,
                    timeout=35,
                    label=f"workspace active tab {label}",
                )
                if "Close navigation" in workspace_screen or "Close navigation menu" in workspace_screen:
                    raise AssertionError(
                        f"Selecting workspace drawer item {label!r} did not close the drawer."
                    )
                assert_no_new_auth_logout_requests(
                    logout_requests_before_workspace_navigation, label
                )
                save_screen(f"workspace-tab-{slug}")
                mark_stage(f"workspace_tab_{slug.replace('-', '_')}")

            # Return to workspace Home, then enlarge the emulator viewport to
            # exercise the shared wide-screen header/sidebar composition.
            open_workspace_navigation()
            tap_text_scrolling(
                "Home",
                last=True,
                allow_drawer_navigation=True,
                max_swipes=4,
            )
            wait_for_text(
                "NEXT UP",
                "Your next ride",
                "Pamoja E2E Pickup",
                "Pamoja E2E Destination",
                timeout=35,
                label="workspace Home before wide-screen layout check",
            )
            wide_viewport_applied = False
            try:
                # Mark before either mutation so a partially-applied viewport
                # change is still restored if the second command fails.
                wide_viewport_applied = True
                run_adb("shell", "wm", "size", "2400x1600")
                run_adb("shell", "wm", "density", "240")
                time.sleep(2)

                # Android applies wm size/density changes by recreating the
                # Activity. Expo Router restores the signed-in app at its
                # regular tab Home rather than retaining the nested workspace
                # route, so re-enter the dashboard at the new wide dimensions
                # before asserting the desktop sidebar/header composition.
                resized_screen = visible_text()
                if "Your next ride" not in resized_screen:
                    if "Your account." not in resized_screen:
                        open_dashboard_account(
                            label="Dashboard Account after wide-screen Activity recreation"
                        )
                    # At wide widths UserWorkspaceShell hides the bottom tab bar
                    # and exposes Home in its permanent desktop navigation panel.
                    print(
                        "ANDROID_WIDE_WORKSPACE_NAVIGATION: selecting the persistent sidebar Home item.",
                        flush=True,
                    )
                    tap_text("Home", last=True)

                wait_for_text(
                    "Your next ride",
                    "Pamoja E2E Pickup",
                    "Pamoja E2E Destination",
                    "Pamoja Workspace",
                    "Become a Partner",
                    timeout=35,
                    label="wide-screen workspace sidebar and next-ride scene",
                )
                save_screen("02d-workspace-wide-next-ride")
                mark_stage("workspace_wide_layout")
            finally:
                if wide_viewport_applied:
                    try:
                        run_adb("shell", "wm", "size", "reset")
                    finally:
                        run_adb("shell", "wm", "density", "reset")
        finally:
            run_workspace_fixture_command("cleanup-workspace-next-ride")

        # Restoring Android's original size/density can recreate the Activity
        # and Expo Router may already restore the regular public Home. Only use
        # the workspace drawer when the app is still inside the workspace.
        post_audit_screen = visible_text()
        if "THE WORLD, OPEN TO YOU" not in post_audit_screen:
            open_workspace_navigation()
            tap_text("Return to app Home", allow_drawer_footer=True)
        wait_for_text(
            "THE WORLD, OPEN TO YOU",
            "journey matter.",
            timeout=35,
            label="regular app Home after workspace visual audit",
        )

    mark_stage("dashboard_navigation_started")
    tap_text("Dashboard", last=True, allow_tab_bar=True)
    wait_for_text(
        "NEXT UP",
        "No plans yet",
        timeout=35,
        label="primary Dashboard workspace top section",
    )
    wait_for_text_scrolling(
        "Your Activity",
        timeout=20,
        label="primary Dashboard Activity section",
    )
    open_workspace_navigation()
    tap_text_scrolling(
        "Rides",
        last=True,
        allow_drawer_navigation=True,
        max_swipes=4,
    )
    rides_screen_text = wait_for_text(
        "My Trips",
        "No trips yet",
        "Book a Ride",
        timeout=35,
        label="authenticated Dashboard Rides history",
    )
    if "0 trips" in rides_screen_text:
        raise AssertionError(
            "An empty Rides feed must display 'No trips yet', not a numeric zero count."
        )
    save_screen("03-dashboard-rides")
    mark_stage("dashboard_rides")

    mark_stage("wallet_navigation_started")
    tap_text("Wallet", last=True, allow_tab_bar=True)
    wait_for_text(
        "Your money, clearly managed.", "Wallet accounts", "You don't have a wallet yet. Create one to start sending and receiving money.",
        timeout=35, label="authenticated Wallet read views",
    )
    save_screen("04-wallet")
    mark_stage("wallet_screen")

    account_text = open_dashboard_account(label="authenticated Dashboard Account")
    if USERNAME not in account_text and os.environ.get("AFCON360_E2E_EMAIL", "native-e2e@afcon360.test") not in account_text:
        raise AssertionError("The authenticated account screen did not display the synthetic user's identity.")
    save_screen("05-account")
    mark_stage("account_screen")

    # Verify More owns app/device settings while the user Account remains in Dashboard.
    # Cancel the uninstall prompt; never remove the test APK from the emulator.
    tap_text("More", last=True, allow_tab_bar=True)
    wait_for_text(
        "More.",
        "Language preference",
        timeout=25,
        label="More app/system management",
    )
    tap_text_scrolling("Version and updates")
    wait_for_text("App settings.", "Method 1", timeout=25, label="app installation settings")
    tap_text_scrolling("Uninstall AFCON360 from this device")
    wait_for_text("Uninstall AFCON360?", timeout=12, label="AFCON360 uninstall confirmation")
    save_screen("05a-uninstall-confirmation")
    tap_text("KEEP AFCON360")
    # The settings screen may remain scrolled below its heading after the
    # native confirmation closes. Verify the actual invariant instead:
    # Android still resolves the installed package after cancellation.
    installed_package = run_adb("shell", "pm", "path", PACKAGE).strip()
    if not installed_package.startswith("package:"):
        raise AssertionError(
            "AFCON360 was not found as an installed Android package after "
            "cancelling the uninstall confirmation: " + installed_package
        )
    print("PASS: AFCON360 remains installed after cancelling uninstall", flush=True)
    mark_stage("uninstall_confirmation_cancelled")
    run_adb("shell", "input", "keyevent", "4")
    restored_more_text = wait_for_text_scrolling_to_top(
        "More.",
        timeout=20,
        label="return to More after uninstall test",
    )
    if "Language preference" not in restored_more_text:
        raise AssertionError(
            "More did not restore its app-preference content after cancelling uninstall."
        )
    save_screen("05b-more-restored-after-uninstall-cancel")
    mark_stage("more_restored_after_uninstall_cancel")

    tap_text("Explore Pamoja", last=True, allow_tab_bar=True)
    wait_for_text("Make more of the journey.", "Rides", label="Explore services")
    save_screen("06-explore")
    mark_stage("explore_screen")

    tap_text("Book a ride")
    ride_contract = json.loads(
        Path(__file__).with_name("user-ride-screen-contract.json").read_text(encoding="utf-8")
    )
    # Only the resting "where" stage is asserted here. The search-mode header,
    # the Later pop-up and the choose stage each replace this card, so their
    # labels can never share one hierarchy with it.
    required_ride_text = [
        item["text"] for item in ride_contract.get("requiredVisibleText", [])
        if isinstance(item, dict)
        and isinstance(item.get("text"), str)
        and item.get("stage", "where") == "where"
    ]
    if not required_ride_text:
        raise RuntimeError("The current rider-screen UI contract contains no resting-stage visible text.")

    ride_screen_text = wait_for_text(
        *required_ride_text,
        timeout=35,
        label="current AFCON360 rider request screen",
        resolve_location_prompt=True,
    )
    if "Map unavailable" in ride_screen_text:
        # This is an intentional, recoverable state in the current UI. Keep
        # the search/booking journey test running; the screen remains usable.
        wait_for_text("Retry map", label="recoverable map-unavailable fallback")
        print(
            "WARN: map tiles were unavailable in the emulator; the current "
            "screen's search and booking controls are still present.",
            flush=True,
        )
    save_screen("07-ride")
    mark_stage("ride_screen")

    # Verify that both native location inputs reach the shared GEO endpoint
    # and display its truthful empty state when a deliberately unique query
    # has no provider match. This does not create a booking or touch Wallet.
    tap_edit_field("Pickup")
    type_text_verified("Pickup", "AFCON360E2ENoSuchPickup92746215")
    wait_for_text(
        "No matching places were found.",
        timeout=30,
        label="native pickup GEO search empty state",
    )
    mark_stage("pickup_geo_search_empty_state")

    # Dismiss Android's soft keyboard before targeting the second field. On
    # compact emulators the keyboard can cover the destination input.
    run_adb("shell", "input", "keyevent", "4")
    tap_edit_field("Destination")
    type_text_verified("Destination", "AFCON360E2ENoSuchDestination92746215")
    deadline = time.monotonic() + 30
    last_visible = ""
    while time.monotonic() < deadline:
        last_visible = visible_text()
        if last_visible.count("No matching places were found.") >= 2:
            print(
                "PASS: native pickup and destination fields both show the GEO empty state.",
                flush=True,
            )
            break
        time.sleep(1)
    else:
        raise AssertionError(
            "Destination GEO search did not show its own empty state. "
            f"Visible screen text:\n{last_visible[:6000]}"
        )
    save_screen("07a-pickup-destination-geo-search")
    mark_stage("pickup_and_destination_geo_search")

    # The destination TextInput still owns Android's soft keyboard. Dismiss
    # it before return_to_explore sends the separate navigation Back action.
    run_adb("shell", "input", "keyevent", "4")
    time.sleep(0.5)
    return_to_explore()
    save_screen("07b-explore-before-stays")
    mark_stage("explore_after_ride")

    # Run one positive, authenticated Rider journey against the disposable
    # local Photon/Valhalla fixtures. Place search, route quote, fare review,
    # payment-method eligibility and request commitment all use native screens.
    mark_stage("native_ride_route_request_started")
    tap_text("Book a ride")
    wait_for_text(
        *required_ride_text,
        timeout=35,
        label="native Rider form before a real place search",
        resolve_location_prompt=True,
    )

    tap_edit_field("Pickup")
    type_text_verified("Pickup", "AFCON360E2EPickup")
    wait_for_text(
        "AFCON360 E2E Pickup, Kampala, Uganda",
        timeout=30,
        label="verified synthetic pickup candidate from Photon",
    )
    tap_search_result("AFCON360 E2E Pickup, Kampala, Uganda")
    tap_edit_field("Destination")
    type_text_verified("Destination", "AFCON360E2EDestination")
    wait_for_text(
        "AFCON360 E2E Destination, Kampala, Uganda",
        timeout=30,
        label="verified synthetic destination candidate from Photon",
    )
    tap_search_result("AFCON360 E2E Destination, Kampala, Uganda")
    save_screen("07c-verified-road-trip-places")

    tap_text_scrolling("See Ride Options", allow_bottom_action=True)
    wait_for_text(
        "Choose a vehicle class",
        "Driving route ·",
        "Route provider: valhalla",
        timeout=60,
        label="native road-network fare options from Valhalla",
    )
    save_screen("07d-road-route-fare-options")
    mark_stage("native_ride_road_fare_options")

    tap_text_scrolling("Review Booking", allow_bottom_action=True)
    wait_for_text(
        "How would you like to pay?",
        timeout=35,
        label="native fare review payment choices before request commitment",
    )
    wait_for_text("Cash", timeout=30, label="Wallet-certified cash-on-completion option")
    save_screen("07e-fare-review-before-commit")
    tap_text_scrolling("Cash", allow_bottom_action=True)
    mark_stage("native_ride_fare_review")
    tap_text_scrolling("Confirm Fare & Request Ride", allow_bottom_action=True)
    wait_for_text(
        "Your driver journey.",
        timeout=60,
        label="native ride request status screen",
    )
    wait_for_text(
        "Request reference",
        timeout=20,
        label="public ride-request tracking reference",
    )
    save_screen("07f-ride-request-created")
    mark_stage("native_ride_request_created")
    return_to_explore()

    # The previous real GEO selection was persisted as this rider's recent
    # destination. Re-enter Rider, clear the old value, tap that chip, and prove
    # the remembered coordinate is re-resolved through live transport GEO.
    tap_text("Book a ride")
    wait_for_text(
        *required_ride_text,
        timeout=35,
        label="Rider form before destination suggestion verification",
        resolve_location_prompt=True,
    )
    clear_edit_field("Destination")
    # The chip may be below the search card's current viewport while the
    # keyboard is open. The chip helper scrolls that inner panel and waits for
    # the exact accessible label; do not require clipped text to be visible
    # before giving the helper a chance to reveal it.
    time.sleep(2)
    tap_suggestion_chip(
        "Use suggested destination AFCON360 E2E Destination, Kampala, Uganda",
        max_swipes=7,
    )
    wait_for_text(
        "AFCON360 E2E Destination, Kampala, Uganda",
        "Destination: verified search result",
        timeout=35,
        label="recent destination chip re-resolved by current transport GEO",
    )
    save_screen("07g-recent-destination-chip-re-resolved")
    mark_stage("native_destination_suggestion_resolved")
    return_to_explore()

    # Explore is normalized to its top here, and on shorter screens the Stays
    # card is the first thing the scroll has to reveal.
    tap_text_scrolling("Find and book a stay")
    time.sleep(2)
    save_screen("08-stays-navigation-attempt")
    wait_for_text("Find your place to stay.", timeout=30, label="native accommodation screen")
    save_screen("08-stays")
    mark_stage("stays_screen")
    return_to_explore()
    mark_stage("explore_after_stays")

    mark_stage("events_navigation_started")
    tap_text_scrolling("Discover events and tickets")
    wait_for_text(
        "Be there for the moments.",
        "Find events",
        timeout=30,
        label="native events screen",
    )
    # The disposable E2E database has no published event fixtures. Wait for
    # the explicit empty result so the test proves the Events API finished
    # loading instead of passing on the static page heading alone.
    # The disposable E2E database has no published event fixtures. The
    # empty-state message is below the fold on shorter Android viewports, so
    # scroll the page body while waiting instead of treating clipped content
    # as a missing Events response.
    wait_for_text_scrolling(
        "No published events matched that search.",
        timeout=30,
        label="native Events discovery completed",
        max_swipes=6,
    )
    save_screen("09-events")
    mark_stage("events_screen")
    return_to_explore()
    mark_stage("explore_after_events")

    # Force-stop the Android process and prove that SecureStore credentials
    # restore the authenticated session after an actual app restart.
    run_adb("shell", "am", "force-stop", PACKAGE)
    time.sleep(1)
    # Timestamp only after Android has stopped the process. The backend can
    # then distinguish the cold-launch identity request from earlier reads.
    mark_stage("session_restore_started")
    run_adb("shell", "monkey", "-p", PACKAGE, "-c", "android.intent.category.LAUNCHER", "1")
    # A protected tab route and the synthetic user's identity must both restore.
    wait_for_text(
        "THE WORLD, OPEN TO YOU",
        "Make every",
        "journey matter.",
        timeout=45,
        label="restored Pamoja Home header after app relaunch",
    )
    save_screen("10-session-restored")
    wait_for_text_scrolling(
        "Open your Pamoja wallet",
        timeout=35,
        label="restored updated Home wallet card",
    )
    save_screen("10a-restored-home-wallet-card")

    restored_identity = open_dashboard_account(
        label="restored synthetic Dashboard Account identity after process death"
    )
    if USERNAME not in restored_identity or EMAIL not in restored_identity:
        raise AssertionError("The restored Account screen did not show the synthetic user's identity.")
    mark_stage("session_restored")

    # The first tap opens the native confirmation dialog. Wait for that
    # dialog before selecting its unique uppercase destructive action.
    tap_text_scrolling("Sign out")
    wait_for_text("Sign out of AFCON360 on this device?", timeout=12, label="logout confirmation")
    mark_stage("logout_started")
    # The Android confirmation action is rendered in uppercase; target that
    # actual dialog button, not its title or the underlying Account action.
    tap_text("SIGN OUT")
    # Account is protected inside the Dashboard workspace. Once local
    # credentials are cleared, the route guard returns to the public app tabs.
    wait_for_text_scrolling_to_top(
        "THE WORLD, OPEN TO YOU",
        "Make every",
        timeout=35,
        label="public Home after Dashboard Account logout",
    )
    save_screen("11-home-after-dashboard-account-signout")
    mark_stage("logout_completed")

    # The signed-out user can still open app-only More without being asked to
    # sign in or being shown profile/account-management controls.
    tap_text("More", last=True, allow_tab_bar=True)
    signed_out_more = wait_for_text(
        "Language preference",
        "Region preference",
        timeout=25,
        label="signed-out More app settings after logout",
    )
    if "Your account." in signed_out_more or "Sign in securely" in signed_out_more:
        raise AssertionError("More exposed user-account or sign-in UI after logout.")
    save_screen("12-signed-out-more")
    tap_text("Home", last=True, allow_tab_bar=True)
    wait_for_text_scrolling_to_top(
        "THE WORLD, OPEN TO YOU",
        "Make every",
        timeout=25,
        label="public Home remains accessible after sign-out",
    )
    save_screen("13-signed-out-home")
    mark_stage("signed_out_home_accessible")

    print(
        "USER_ANDROID_E2E_UI_PASS: signed-out Home and Wallet guest, More app settings, "
        "Home-header sign-in, Dashboard Account, authenticated Home/Dashboard-Rides/Wallet, "
        "Explore, Ride, Stays, Events, process-death session restore, protected-workspace "
        "logout and public Home/More after sign-out.",
        flush=True,
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        try:
            save_failure_diagnostics()
            print("ANDROID_E2E_FAILURE_DIAGNOSTICS_CAPTURED", flush=True)
        except Exception as diagnostic_error:
            print(f"ANDROID_E2E_DIAGNOSTICS_ERROR: {diagnostic_error}", flush=True)
        raise
