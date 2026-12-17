#!/usr/bin/env python3
"""Unit tests for mobile API audit acceptance of authenticated refresh retries."""
from __future__ import annotations

import unittest

from mobile_e2e_audit_contracts import authenticated_request_sequence_succeeded

BOOKINGS = "/api/mobile/v1/accommodation/bookings"
REFRESH = "/api/mobile/v1/auth/refresh"


class AuthenticatedRefreshAuditTests(unittest.TestCase):
    def test_accepts_initial_200_then_expiry_refresh_and_successful_retry(self) -> None:
        records = [
            (200, "GET", BOOKINGS, 100.0),
            (401, "GET", BOOKINGS, 200.0),
            (200, "GET", "/api/mobile/v1/accommodation/properties", 200.01),
            (200, "POST", REFRESH, 200.1),
            (200, "GET", BOOKINGS, 200.2),
        ]
        self.assertTrue(authenticated_request_sequence_succeeded(records, "GET", BOOKINGS))

    def test_rejects_401_without_a_refresh(self) -> None:
        records = [(401, "GET", BOOKINGS, 100.0)]
        self.assertFalse(authenticated_request_sequence_succeeded(records, "GET", BOOKINGS))

    def test_rejects_failed_refresh(self) -> None:
        records = [
            (401, "GET", BOOKINGS, 100.0),
            (401, "POST", REFRESH, 100.1),
            (200, "GET", BOOKINGS, 100.2),
        ]
        self.assertFalse(authenticated_request_sequence_succeeded(records, "GET", BOOKINGS))

    def test_rejects_missing_retry_after_successful_refresh(self) -> None:
        records = [
            (401, "GET", BOOKINGS, 100.0),
            (200, "POST", REFRESH, 100.1),
        ]
        self.assertFalse(authenticated_request_sequence_succeeded(records, "GET", BOOKINGS))

    def test_rejects_retry_that_fails_again(self) -> None:
        records = [
            (401, "GET", BOOKINGS, 100.0),
            (200, "POST", REFRESH, 100.1),
            (401, "GET", BOOKINGS, 100.2),
        ]
        self.assertFalse(authenticated_request_sequence_succeeded(records, "GET", BOOKINGS))

    def test_rejects_unrelated_non_200_response(self) -> None:
        records = [(500, "GET", BOOKINGS, 100.0)]
        self.assertFalse(authenticated_request_sequence_succeeded(records, "GET", BOOKINGS))

    def test_rejects_refresh_outside_the_bounded_window(self) -> None:
        records = [
            (401, "GET", BOOKINGS, 100.0),
            (200, "POST", REFRESH, 131.0),
            (200, "GET", BOOKINGS, 131.1),
        ]
        self.assertFalse(authenticated_request_sequence_succeeded(records, "GET", BOOKINGS))


if __name__ == "__main__":
    unittest.main(verbosity=2)
