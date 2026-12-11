"""Display formats shared by receipts, e-mails and agent reports: naira and Nigeria time (12-hour)."""

from datetime import UTC, datetime

from app.core.formatting import digits, naira, wat_date, wat_datetime


def test_naira():
    assert naira(1_700_000) == "₦17,000.00"
    assert naira(5) == "₦0.05"
    assert naira(-250_000) == "-₦2,500.00"


def test_nigeria_time_is_utc_plus_one_on_a_12_hour_clock():
    assert wat_datetime(datetime(2026, 12, 10, 16, 29, tzinfo=UTC)) == "10 Dec 2026, 5:29 PM WAT"
    assert wat_datetime("2026-12-10T23:30:00+00:00") == "11 Dec 2026, 12:30 AM WAT"  # crosses midnight
    assert wat_datetime("2026-06-01T11:05:00") == "1 Jun 2026, 12:05 PM WAT"  # naive values are UTC; no DST
    assert wat_date("2026-12-31T23:59:00+00:00") == "1 Jan 2027"


def test_reference_digits_keep_their_length():
    for _ in range(200):
        d = digits(10)
        assert len(d) == 10 and d.isdigit() and d[0] != "0"
