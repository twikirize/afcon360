"""Regression tests for public URL configuration helpers."""

import pytest

from app.utils.url import is_placeholder_public_base


@pytest.mark.parametrize(
    "value",
    [
        "",
        "   ",
        "https://your-domain.com",
        "your-domain.com:5000",
        "https://api.your-domain.com/health",
        "https://example.com",
        "https://cdn.example.org/assets",
        "https://example.com./",
        "http://localhost:5000",
        "http://127.0.0.1:5000",
        "http://[::1]:5000",
        "REPLACE_WITH_PUBLIC_URL",
    ],
)
def test_placeholder_public_base_recognises_placeholder_hosts(value):
    assert is_placeholder_public_base(value) is True


@pytest.mark.parametrize(
    "value",
    [
        "https://your-domain.com.attacker.test",
        "https://not-your-domain.com",
        "https://example.com.attacker.test",
        "https://notexample.org",
        "https://attacker.test/path/your-domain.com",
        "https://attacker.test/?next=example.com",
        "https://my-production-domain.co.ug",
    ],
)
def test_placeholder_public_base_does_not_match_substrings(value):
    assert is_placeholder_public_base(value) is False

