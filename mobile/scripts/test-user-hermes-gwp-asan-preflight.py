#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

script_path = Path(__file__).with_name("verify-user-hermes-gwp-asan-preflight.py")
spec = importlib.util.spec_from_file_location("hermes_gwp_asan_preflight", script_path)
if spec is None or spec.loader is None:
    raise RuntimeError("Could not import Hermes GWP-ASan preflight.")
preflight = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preflight)


class HermesGwpAsanDeviceAdmissionTests(unittest.TestCase):
    def test_accepts_android_14_x86_64(self) -> None:
        self.assertEqual(
            preflight.require_qualifying_device("34", "x86_64"),
            (34, "x86_64"),
        )

    def test_rejects_android_13_before_forced_sampling(self) -> None:
        with self.assertRaisesRegex(preflight.PreflightFailure, "API 34+"):
            preflight.require_qualifying_device("33", "x86_64")

    def test_rejects_arm64_because_this_is_an_x86_64_runtime_check(self) -> None:
        with self.assertRaisesRegex(preflight.PreflightFailure, "x86_64 ABI"):
            preflight.require_qualifying_device("34", "arm64-v8a")

    def test_rejects_unknown_api_level(self) -> None:
        with self.assertRaisesRegex(preflight.PreflightFailure, "not numeric"):
            preflight.require_qualifying_device("unknown", "x86_64")


class HermesGwpAsanSamplingTests(unittest.TestCase):
    def test_sets_and_verifies_all_forced_sampling_properties(self) -> None:
        values = {
            preflight.PROCESS_PROPERTY: "1",
            preflight.SAMPLE_RATE_PROPERTY: "1",
            preflight.MAX_ALLOCS_PROPERTY: "4096",
        }
        observed = {}

        def fake_adb(*args, **kwargs):
            if args[:2] == ("shell", "setprop"):
                observed[args[2]] = args[3]
                return ""
            if args[:2] == ("shell", "getprop"):
                return observed.get(args[2], "")
            raise AssertionError("Unexpected ADB call: " + repr(args))

        self.assertEqual(preflight.configure_forced_gwp_asan_sampling(fake_adb), values)
        self.assertEqual(observed, values)

    def test_fails_if_android_refuses_a_forced_sampling_property(self) -> None:
        def fake_adb(*args, **kwargs):
            if args[:2] == ("shell", "setprop"):
                return ""
            if args[:2] == ("shell", "getprop"):
                return "0"
            raise AssertionError("Unexpected ADB call: " + repr(args))

        with self.assertRaisesRegex(preflight.PreflightFailure, "Could not enable forced GWP-ASan"):
            preflight.configure_forced_gwp_asan_sampling(fake_adb)

    def test_detects_the_known_hermes_frame_walker_signature_for_pamoja(self) -> None:
        logcat = "\n".join([
            "Process: " + preflight.PACKAGE + ", PID: 9001",
            "Fatal signal 11 (SIGSEGV)",
            "android_unsafe_frame_pointer_chase",
            "gwp_asan::AllocationMetadata::CallSiteInfo::RecordBacktrace",
            "gwp_asan::GuardedPoolAllocator::deallocate",
            "hoost_make_fcontext",
        ])
        self.assertTrue(preflight.is_hermes_gwp_asan_frame_walker_crash(logcat))

    def test_rejects_the_same_hermes_signature_from_an_unrelated_process(self) -> None:
        logcat = "\n".join([
            "Process: com.android.systemui, PID: 7001",
            "Fatal signal 11 (SIGSEGV)",
            "android_unsafe_frame_pointer_chase",
            "gwp_asan::AllocationMetadata::CallSiteInfo::RecordBacktrace",
            "gwp_asan::GuardedPoolAllocator::deallocate",
            "hoost_make_fcontext",
        ])
        self.assertFalse(preflight.is_hermes_gwp_asan_frame_walker_crash(logcat))

    def test_does_not_call_a_normal_force_stop_a_native_crash(self) -> None:
        logcat = (
            "ActivityManager: Process " + preflight.PACKAGE +
            " (pid 9001) has died: fg"
        )
        self.assertFalse(preflight.is_target_process_fatal_crash(logcat))

    def test_detects_a_target_package_sigsegv(self) -> None:
        logcat = "\n".join([
            "Process: " + preflight.PACKAGE + ", PID: 9001",
            "Fatal signal 11 (SIGSEGV), code 1",
            "backtrace:",
        ])
        self.assertTrue(preflight.is_target_process_fatal_crash(logcat))

    def test_unrelated_system_sigsegv_does_not_fail_pamoja_preflight(self) -> None:
        logcat = "\n".join([
            "Process: com.android.systemui, PID: 7001",
            "Fatal signal 11 (SIGSEGV), code 1",
        ])
        self.assertFalse(preflight.is_target_process_fatal_crash(logcat))


class HermesGwpAsanColdStartTests(unittest.TestCase):
    def _fake_adb(self, *, crash_log: str = "", keep_process: bool = True, calls=None):
        properties = {}
        pid_counter = {"value": 9000}
        if calls is None:
            calls = []

        def fake_adb(*args, **kwargs):
            calls.append(args)
            if args == ("root",):
                return "restarting adbd as root"
            if args == ("wait-for-device",):
                return ""
            if args == ("reverse", "tcp:5000", "tcp:5000"):
                return ""
            if args[:2] == ("install", "--no-streaming"):
                return "Success"
            if args == ("shell", "id", "-u"):
                return "0"
            if args == ("shell", "getprop", "ro.build.version.sdk"):
                return "34"
            if args == ("shell", "getprop", "ro.product.cpu.abi"):
                return "x86_64"
            if args[:2] == ("shell", "setprop"):
                properties[args[2]] = args[3]
                return ""
            if args[:2] == ("shell", "getprop"):
                return properties.get(args[2], "")
            if args == ("logcat", "-c"):
                return ""
            if args[:3] == ("shell", "am", "force-stop"):
                pid_counter["value"] += 1
                return ""
            if args[:3] == ("shell", "monkey", "-p"):
                return "Events injected: 1"
            if args[:3] == ("shell", "pidof", preflight.PACKAGE):
                return str(pid_counter["value"]) if keep_process else ""
            if args[:4] == ("logcat", "-d", "-b", "all"):
                return crash_log
            raise AssertionError("Unexpected ADB call: " + repr(args))

        return fake_adb

    def test_clean_cold_start_is_recorded_as_a_pass_for_the_exact_staged_apk(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            evidence_dir = Path(temp)
            apk = Path(temp) / "user-e2e.apk"
            apk.write_bytes(b"synthetic staged APK bytes")
            digest = hashlib.sha256(apk.read_bytes()).hexdigest()
            apk.with_name("user-e2e-apk.sha256").write_text(
                digest + "  user-e2e.apk\n", encoding="utf-8"
            )
            apk.with_name("user-e2e-build-info.txt").write_text(
                "app=user\npackage=" + preflight.PACKAGE + "\n",
                encoding="utf-8",
            )
            calls = []
            adb = self._fake_adb(calls=calls)
            result = preflight.run_cold_start_preflight(
                iterations=2,
                hold_seconds=4,
                evidence_dir=evidence_dir,
                apk_path=apk,
                adb=adb,
                sleep=lambda _duration: None,
            )
            self.assertEqual(result["result"], "success")
            self.assertEqual(result["apk_sha256"], digest)
            self.assertEqual(len(result["attempts"]), 2)
            first_stop = calls.index(("shell", "am", "force-stop", preflight.PACKAGE))
            first_logcat_clear = calls.index(("logcat", "-c"))
            first_launch = next(
                index for index, command in enumerate(calls)
                if command[:3] == ("shell", "monkey", "-p")
            )
            self.assertLess(first_stop, first_logcat_clear)
            self.assertLess(first_logcat_clear, first_launch)
            saved = json.loads((evidence_dir / "result.json").read_text())
            self.assertEqual(saved["result"], "success")
            self.assertEqual(saved["android_api"], 34)
            self.assertEqual(saved["abi"], "x86_64")

    def _staged_apk(self, directory: Path) -> Path:
        apk = directory / "user-e2e.apk"
        apk.write_bytes(b"synthetic staged APK bytes")
        digest = hashlib.sha256(apk.read_bytes()).hexdigest()
        apk.with_name("user-e2e-apk.sha256").write_text(
            digest + "  user-e2e.apk\n", encoding="utf-8"
        )
        apk.with_name("user-e2e-build-info.txt").write_text(
            "app=user\npackage=" + preflight.PACKAGE + "\n",
            encoding="utf-8",
        )
        return apk

    def test_known_hermes_gwp_asan_crash_fails_immediately_and_saves_logcat(self) -> None:
        logcat = "\n".join([
            "Process: " + preflight.PACKAGE + ", PID: 9001",
            "Fatal signal 11 (SIGSEGV)",
            "android_unsafe_frame_pointer_chase",
            "gwp_asan::AllocationMetadata::CallSiteInfo::RecordBacktrace",
            "gwp_asan::GuardedPoolAllocator::deallocate",
            "hoost_make_fcontext",
        ])
        with tempfile.TemporaryDirectory() as temp:
            evidence_dir = Path(temp)
            with self.assertRaisesRegex(
                preflight.PreflightFailure,
                "known Hermes/GWP-ASan frame-walker SIGSEGV",
            ):
                preflight.run_cold_start_preflight(
                    iterations=20,
                    hold_seconds=4,
                    evidence_dir=evidence_dir,
                    apk_path=self._staged_apk(evidence_dir),
                    adb=self._fake_adb(crash_log=logcat),
                    sleep=lambda _duration: None,
                )
            self.assertTrue((evidence_dir / "failure-logcat.txt").is_file())
            saved = json.loads((evidence_dir / "result.json").read_text())
            self.assertEqual(saved["result"], "failure")
            self.assertEqual(saved["failed_attempt"], 1)

    def test_known_hermes_gwp_asan_crash_before_first_pid_is_classified(self) -> None:
        logcat = "\\n".join([
            "Process: " + preflight.PACKAGE + ", PID: 9001",
            "Fatal signal 11 (SIGSEGV)",
            "android_unsafe_frame_pointer_chase",
            "gwp_asan::AllocationMetadata::CallSiteInfo::RecordBacktrace",
            "gwp_asan::GuardedPoolAllocator::deallocate",
            "hoost_make_fcontext",
        ])
        with tempfile.TemporaryDirectory() as temp:
            evidence_dir = Path(temp)
            with self.assertRaisesRegex(
                preflight.PreflightFailure,
                "known Hermes/GWP-ASan frame-walker SIGSEGV",
            ):
                preflight.run_cold_start_preflight(
                    iterations=1,
                    hold_seconds=4,
                    evidence_dir=evidence_dir,
                    apk_path=self._staged_apk(evidence_dir),
                    adb=self._fake_adb(crash_log=logcat, keep_process=False),
                    sleep=lambda _duration: None,
                )
            result = json.loads((evidence_dir / "result.json").read_text())
            self.assertEqual(result["failed_attempt"], 1)
            self.assertTrue(result["attempts"][0]["hermes_gwp_asan_frame_walker_crash"])
            self.assertTrue((evidence_dir / "failure-logcat.txt").is_file())

    def test_unrelated_system_sigsegv_before_pid_is_not_mislabeled_as_hermes(self) -> None:
        logcat = "\\n".join([
            "Process: com.android.systemui, PID: 7001",
            "Fatal signal 11 (SIGSEGV)",
            "android_unsafe_frame_pointer_chase",
        ])
        with tempfile.TemporaryDirectory() as temp:
            evidence_dir = Path(temp)
            with self.assertRaisesRegex(
                preflight.PreflightFailure,
                "Native User process did not become available",
            ):
                preflight.run_cold_start_preflight(
                    iterations=1,
                    hold_seconds=4,
                    evidence_dir=evidence_dir,
                    apk_path=self._staged_apk(evidence_dir),
                    adb=self._fake_adb(crash_log=logcat, keep_process=False),
                    sleep=lambda _duration: None,
                )
            result = json.loads((evidence_dir / "result.json").read_text())
            self.assertFalse(result["attempts"][0]["hermes_gwp_asan_frame_walker_crash"])

    def test_generic_process_death_also_fails_not_skips(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(
                preflight.PreflightFailure,
                "Native User process did not become available",
            ):
                preflight.run_cold_start_preflight(
                    iterations=1,
                    hold_seconds=4,
                    evidence_dir=Path(temp),
                    apk_path=self._staged_apk(Path(temp)),
                    adb=self._fake_adb(keep_process=False),
                    sleep=lambda _duration: None,
                )

    def test_requires_root_so_sampling_is_not_silently_unverified(self) -> None:
        def fake_adb(*args, **kwargs):
            if args == ("root",):
                return "adbd cannot run as root in production builds"
            if args == ("wait-for-device",):
                return ""
            if args == ("shell", "id", "-u"):
                return "2000"
            raise AssertionError("Sampling must stop before other ADB calls.")

        with self.assertRaisesRegex(preflight.PreflightFailure, "did not grant root"):
            preflight.run_cold_start_preflight(
                iterations=1,
                hold_seconds=4,
                adb=fake_adb,
                sleep=lambda _duration: None,
            )

    def test_iteration_and_hold_limits_are_bounded(self) -> None:
        with self.assertRaisesRegex(ValueError, "iterations must be between"):
            preflight.run_cold_start_preflight(iterations=0)
        with self.assertRaisesRegex(ValueError, "hold_seconds must be between"):
            preflight.run_cold_start_preflight(iterations=1, hold_seconds=1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
