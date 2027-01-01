#!/usr/bin/env python3
"""Force-sampled Hermes/GWP-ASan cold-start qualification for Android x86_64."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Sequence

PACKAGE = "space.pamoja.afcon360.user.preview"
DEFAULT_ITERATIONS = 20
DEFAULT_HOLD_SECONDS = 6
PROCESS_PROPERTY = "libc.debug.gwp_asan.process_sampling." + PACKAGE
SAMPLE_RATE_PROPERTY = "libc.debug.gwp_asan.sample_rate." + PACKAGE
MAX_ALLOCS_PROPERTY = "libc.debug.gwp_asan.max_allocs." + PACKAGE

CRASH_SIGNATURE = re.compile(
    r"android_unsafe_frame_pointer_chase|"
    r"AllocationMetadata::CallSiteInfo::RecordBacktrace|"
    r"GuardedPoolAllocator::deallocate|"
    r"hoost_make_fcontext",
    re.IGNORECASE,
)
FATAL_SIGNATURE = re.compile(
    r"FATAL EXCEPTION:|Fatal signal (?:6|11)|SIGSEGV",
    re.IGNORECASE,
)


class PreflightFailure(RuntimeError):
    """The target device or native runtime failed an admission assertion."""


def run_adb(*args: str, check: bool = True, timeout: int = 30) -> str:
    try:
        result = subprocess.run(
            ["adb", *args],
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as error:
        raise PreflightFailure(
            "ADB command timed out after "
            + str(timeout)
            + "s: adb "
            + " ".join(args[:5])
        ) from error
    output = result.stdout or ""
    if check and result.returncode != 0:
        raise PreflightFailure(
            "ADB command failed ("
            + str(result.returncode)
            + "): adb "
            + " ".join(args[:5])
            + "\n"
            + output[-3000:]
        )
    return output.strip()


def require_qualifying_device(api_level: str, abi: str) -> tuple[int, str]:
    try:
        api = int(api_level)
    except ValueError as error:
        raise PreflightFailure("Android API level is missing or not numeric.") from error
    if api < 34:
        raise PreflightFailure(
            "This GWP-ASan preflight is only valid for Android API 34+; "
            + "the configured device reports API "
            + str(api)
            + "."
        )
    normalized_abi = abi.strip().lower()
    if normalized_abi != "x86_64":
        raise PreflightFailure(
            "This Hermes frame-pointer preflight requires the x86_64 ABI; "
            + "the device reports "
            + repr(abi)
            + "."
        )
    return api, normalized_abi


def configure_forced_gwp_asan_sampling(adb: Callable[..., str]) -> dict[str, str]:
    values = {
        PROCESS_PROPERTY: "1",
        SAMPLE_RATE_PROPERTY: "1",
        MAX_ALLOCS_PROPERTY: "4096",
    }
    for key, value in values.items():
        adb("shell", "setprop", key, value)
        observed = adb("shell", "getprop", key)
        if observed != value:
            raise PreflightFailure(
                "Could not enable forced GWP-ASan sampling: "
                + key
                + " expected "
                + value
                + " but read "
                + repr(observed)
                + "."
            )
    return values


def _has_target_process_context(lines: list[str], index: int, package: str) -> bool:
    start = max(0, index - 120)
    end = min(len(lines), index + 121)
    context = "\n".join(lines[start:end])
    package_pattern = re.compile(
        r"(?:Process|Cmdline):\s*" + re.escape(package) + r"(?:\s|,|$)|"
        r"\bProcess\s+" + re.escape(package) + r"(?:\s|,|$)",
        re.IGNORECASE,
    )
    return bool(package_pattern.search(context))



def is_hermes_gwp_asan_frame_walker_crash(logcat: str, package: str = PACKAGE) -> bool:
    lines = logcat.splitlines()
    for index, line in enumerate(lines):
        if CRASH_SIGNATURE.search(line) and _has_target_process_context(lines, index, package):
            return True
    return False


def is_target_process_fatal_crash(logcat: str, package: str = PACKAGE) -> bool:
    lines = logcat.splitlines()
    for index, line in enumerate(lines):
        if FATAL_SIGNATURE.search(line) and _has_target_process_context(lines, index, package):
            return True
    return False


def run_cold_start_preflight(
    *,
    package: str = PACKAGE,
    iterations: int = DEFAULT_ITERATIONS,
    hold_seconds: int = DEFAULT_HOLD_SECONDS,
    evidence_dir: Path | None = None,
    apk_path: Path | None = None,
    adb: Callable[..., str] = run_adb,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, object]:
    if iterations < 1 or iterations > 100:
        raise ValueError("iterations must be between 1 and 100")
    if hold_seconds < 4 or hold_seconds > 30:
        raise ValueError("hold_seconds must be between 4 and 30")

    root_status = adb("root", check=False, timeout=15)
    adb("wait-for-device", timeout=60)
    uid = adb("shell", "id", "-u")
    if uid.strip() != "0":
        raise PreflightFailure(
            "Android emulator did not grant root ADB access, so forced GWP-ASan "
            "sampling cannot be verified. adb root response: "
            + root_status[-500:]
        )

    api_level = adb("shell", "getprop", "ro.build.version.sdk")
    abi = adb("shell", "getprop", "ro.product.cpu.abi")
    api, normalized_abi = require_qualifying_device(api_level, abi)
    apk_sha256 = None
    if apk_path is not None:
        if not apk_path.is_file():
            raise PreflightFailure("The exact APK for GWP-ASan preflight is missing: " + str(apk_path))
        checksum_file = apk_path.with_name("user-e2e-apk.sha256")
        build_info_file = apk_path.with_name("user-e2e-build-info.txt")
        if not checksum_file.is_file() or not build_info_file.is_file():
            raise PreflightFailure(
                "The staged APK is missing its adjacent SHA-256 or build-info provenance file."
            )
        apk_sha256 = hashlib.sha256(apk_path.read_bytes()).hexdigest()
        expected_sha = checksum_file.read_text(encoding="utf-8").split()[0]
        build_info = build_info_file.read_text(encoding="utf-8")
        if apk_sha256 != expected_sha:
            raise PreflightFailure("The APK SHA-256 does not match its staged checksum file.")
        if "app=user\n" not in build_info or "package=" + package + "\n" not in build_info:
            raise PreflightFailure("The staged APK build-info does not identify the expected Native User package.")
        adb("reverse", "tcp:5000", "tcp:5000")
        adb("install", "--no-streaming", str(apk_path), timeout=120)
    properties = configure_forced_gwp_asan_sampling(adb)

    evidence: dict[str, object] = {
        "schema_version": 1,
        "package": package,
        "apk_sha256": apk_sha256,
        "android_api": api,
        "abi": normalized_abi,
        "iterations_requested": iterations,
        "hold_seconds": hold_seconds,
        "gwp_asan_sampling": properties,
        "attempts": [],
        "result": "running",
    }
    if evidence_dir is not None:
        evidence_dir.mkdir(parents=True, exist_ok=True)
        (evidence_dir / "device-and-sampling.json").write_text(
            json.dumps(
                {
                    "android_api": api,
                    "abi": normalized_abi,
                    "package": package,
                    "gwp_asan_sampling": properties,
                    "adb_root_response": root_status,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    attempts: list[dict[str, object]] = []
    for number in range(1, iterations + 1):
        # A normal force-stop generates process-death log entries. Clear those
        # records after the stop and immediately before the next launch so they
        # cannot be misclassified as a native crash from the new process.
        adb("shell", "am", "force-stop", package)
        adb("logcat", "-c", check=False)
        adb(
            "shell",
            "monkey",
            "-p",
            package,
            "-c",
            "android.intent.category.LAUNCHER",
            "1",
            timeout=20,
        )

        launched_pid = ""
        for _ in range(30):
            launched_pid = adb("shell", "pidof", package, check=False)
            if launched_pid:
                break
            sleep(1)
        if not launched_pid:
            crash_log = adb("logcat", "-d", "-b", "all", "-v", "threadtime", check=False)
            frame_walker_crash = is_hermes_gwp_asan_frame_walker_crash(crash_log, package)
            target_fatal_crash = is_target_process_fatal_crash(crash_log, package)
            category = (
                "known Hermes/GWP-ASan frame-walker SIGSEGV"
                if frame_walker_crash
                else "fatal Native User process exit during launch"
                if target_fatal_crash
                else "Native User process did not become available after launch"
            )
            evidence["result"] = "failure"
            evidence["failed_attempt"] = number
            evidence["attempts"] = attempts + [{
                "attempt": number,
                "pid_after_launch": "",
                "live_after_hold": False,
                "hermes_gwp_asan_frame_walker_crash": frame_walker_crash,
                "fatal_signature_seen": target_fatal_crash,
            }]
            if evidence_dir is not None:
                (evidence_dir / "failure-logcat.txt").write_text(
                    crash_log[-1_500_000:], encoding="utf-8"
                )
                (evidence_dir / "result.json").write_text(
                    json.dumps(evidence, indent=2) + "\n",
                    encoding="utf-8",
                )
            raise PreflightFailure(
                "Cold-start attempt "
                + str(number)
                + " failed: "
                + category
                + ". See the saved failure-logcat.txt.\n"
                + crash_log[-6000:]
            )

        sleep(hold_seconds)
        crash_log = adb("logcat", "-d", "-b", "all", "-v", "threadtime", check=False)
        live_pid = adb("shell", "pidof", package, check=False)
        frame_walker_crash = is_hermes_gwp_asan_frame_walker_crash(crash_log, package)
        fatal_seen = is_target_process_fatal_crash(crash_log, package)
        attempt = {
            "attempt": number,
            "pid_after_launch": launched_pid,
            "pid_after_hold": live_pid,
            "live_after_hold": bool(live_pid),
            "hermes_gwp_asan_frame_walker_crash": frame_walker_crash,
            "fatal_signature_seen": fatal_seen,
        }
        attempts.append(attempt)
        evidence["attempts"] = attempts
        if evidence_dir is not None:
            (evidence_dir / "attempts.json").write_text(
                json.dumps(evidence, indent=2) + "\n",
                encoding="utf-8",
            )

        if frame_walker_crash or fatal_seen or not live_pid:
            evidence["result"] = "failure"
            evidence["failed_attempt"] = number
            if evidence_dir is not None:
                (evidence_dir / "failure-logcat.txt").write_text(
                    crash_log[-1_500_000:], encoding="utf-8"
                )
                (evidence_dir / "result.json").write_text(
                    json.dumps(evidence, indent=2) + "\n",
                    encoding="utf-8",
                )
            category = (
                "known Hermes/GWP-ASan frame-walker SIGSEGV"
                if frame_walker_crash
                else "fatal app process exit during cold start"
            )
            raise PreflightFailure(
                "Native User cold-start preflight failed on attempt "
                + str(number)
                + ": "
                + category
                + ". See the saved failure-logcat.txt."
            )

        print(
            "HERMES_GWP_ASAN_COLD_START_PASS: "
            + str(number)
            + "/"
            + str(iterations)
            + " (pid "
            + live_pid
            + ")",
            flush=True,
        )

    evidence["result"] = "success"
    if evidence_dir is not None:
        (evidence_dir / "result.json").write_text(
            json.dumps(evidence, indent=2) + "\n",
            encoding="utf-8",
        )
    return evidence


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--package", default=PACKAGE)
    parser.add_argument(
        "--iterations",
        type=int,
        default=int(os.environ.get("AFCON360_HERMES_GWP_ASAN_ITERATIONS", DEFAULT_ITERATIONS)),
    )
    parser.add_argument("--hold-seconds", type=int, default=DEFAULT_HOLD_SECONDS)
    parser.add_argument(
        "--apk",
        default=os.environ.get("AFCON360_USER_E2E_APK", ""),
        help="Exact APK under qualification; defaults to AFCON360_USER_E2E_APK.",
    )
    parser.add_argument(
        "--evidence-dir",
        default=os.environ.get(
            "AFCON360_HERMES_GWP_ASAN_EVIDENCE_DIR",
            "hermes-gwp-asan-evidence",
        ),
    )
    args = parser.parse_args()
    if not args.apk:
        print(
            "HERMES_GWP_ASAN_PREFLIGHT_FAILURE: AFCON360_USER_E2E_APK is required.",
            file=sys.stderr,
        )
        return 1
    try:
        result = run_cold_start_preflight(
            package=args.package,
            iterations=args.iterations,
            hold_seconds=args.hold_seconds,
            evidence_dir=Path(args.evidence_dir),
            apk_path=Path(args.apk) if args.apk else None,
        )
    except (PreflightFailure, ValueError) as error:
        print("HERMES_GWP_ASAN_PREFLIGHT_FAILURE: " + str(error), file=sys.stderr)
        return 1
    print(
        "HERMES_GWP_ASAN_PREFLIGHT_PASS: "
        + str(result["iterations_requested"])
        + " forced-sampled Android x86_64 cold starts completed.",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
