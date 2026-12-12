from __future__ import annotations

import pytest
from pydantic import ValidationError

from sentinels.security.rate_limit import SlidingWindowRateLimiter
from sentinels.security.sanitizer import sanitize_llm_output, sanitize_text
from sentinels.security.validation import EventSubmission


def test_sanitizer_strips_active_content() -> None:
    r = sanitize_text(
        "<script>alert(1)</script>Borrower <b>late</b> &lt;img src=x onerror=1&gt; javascript:x"
    )
    assert "<" not in r.text and "script" not in r.text.lower()
    assert "javascript:" not in r.text
    assert {"active_content_removed", "html_tags_removed"} <= set(r.changes)


def test_sanitizer_removes_invisible_and_truncates() -> None:
    r = sanitize_text("a\u200bb\x07c" + "x" * 50, max_length=10)
    assert r.text.startswith("abc") and len(r.text) == 10
    assert "truncated" in r.changes


def test_llm_output_markdown_images_removed() -> None:
    assert "http" not in sanitize_llm_output("ok ![x](http://evil/x.png)")


BASE = {"customer_id": "CUST-XYZ-001", "event_type": "early_warning", "details": "x" * 30}


def test_valid_submission() -> None:
    assert EventSubmission.model_validate(BASE).event_type == "early_warning"


@pytest.mark.parametrize(
    "patch",
    [
        {"event_type": "it_incident"},
        {"customer_id": "cust; drop table"},
        {"details": "too short"},
        {"details": "x" * 8001},
        {"unexpected": "field"},
        {"details": "nul byte \x00 inside the text payload"},
        {"metadata": {"a": {"b": {"c": {"d": 1}}}}},
        {"metadata": {"bad key": 1}},
        {"metadata": {f"k{i}": i for i in range(40)}},
    ],
)
def test_invalid_submissions_rejected(patch: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        EventSubmission.model_validate({**BASE, **patch})


def test_rate_limiter_window() -> None:
    rl = SlidingWindowRateLimiter(window_seconds=60)
    assert all(rl.hit("k", 3, now=t)[0] for t in (0, 1, 2))
    allowed, retry = rl.hit("k", 3, now=3)
    assert not allowed and retry > 0
    assert rl.hit("k", 3, now=61)[0]
    assert rl.hit("other", 3, now=3)[0]
