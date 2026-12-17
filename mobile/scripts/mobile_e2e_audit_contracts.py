"""Pure audit rules shared by disposable mobile E2E tests and unit tests."""
from __future__ import annotations

from collections.abc import Sequence

RequestRecord = tuple[int, str, str, float]
AUTH_REFRESH_PATH = "/api/mobile/v1/auth/refresh"


def authenticated_request_sequence_succeeded(
    records: Sequence[RequestRecord],
    method: str,
    path: str,
    *,
    max_refresh_seconds: float = 30.0,
) -> bool:
    """Accept 200s or a 401 recovered by a successful refresh and exact retry.

    An expired access token is a normal mobile-session state. It is only
    considered recovered when the backend records a successful refresh followed
    by a successful retry of this exact method/path. Unhandled 401s, rejected
    refreshes, missing retries, and all other non-200 responses remain failures.
    """
    target = [
        (index, record)
        for index, record in enumerate(records)
        if record[1] == method and record[2] == path
    ]
    cursor = 0
    while cursor < len(target):
        request_index, (status, _, _, request_time) = target[cursor]
        if status == 200:
            cursor += 1
            continue
        if status != 401:
            return False

        refresh = next(
            (
                (index, record)
                for index, record in enumerate(records[request_index + 1 :], request_index + 1)
                if record[0] == 200
                and record[1] == "POST"
                and record[2] == AUTH_REFRESH_PATH
                and 0 <= record[3] - request_time <= max_refresh_seconds
            ),
            None,
        )
        if refresh is None:
            return False
        refresh_index, refresh_record = refresh

        retry = next(
            (
                (index, record)
                for index, record in enumerate(records[refresh_index + 1 :], refresh_index + 1)
                if record[1] == method
                and record[2] == path
                and record[0] == 200
                and 0 <= record[3] - refresh_record[3] <= max_refresh_seconds
            ),
            None,
        )
        if retry is None:
            return False

        retry_index, retry_record = retry
        if (
            cursor + 1 >= len(target)
            or target[cursor + 1][0] != retry_index
            or target[cursor + 1][1][0] != 200
        ):
            return False
        cursor += 2

    return True
