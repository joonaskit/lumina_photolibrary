"""Dates in words: English as the rest of the app, whatever LC_TIME the desktop has."""

from datetime import date, datetime

from lumina.ui.dates import day_text, when_text


def test_a_day_in_words():
    assert day_text(date(2026, 10, 16)) == "Friday 16 October 2026"


def test_a_time_in_words_with_its_joiner():
    when = datetime(2026, 10, 16, 9, 30)

    assert when_text(when) == "Friday 16 October 2026, 09:30"
    assert when_text(when, " at ") == "Friday 16 October 2026 at 09:30"


def test_the_words_stay_english_whatever_the_time_locale(foreign_time_locale):
    day = date(2026, 3, 4)
    assert day.strftime("%A %B") != "Wednesday March"  # the locale is in effect

    assert day_text(day) == "Wednesday 4 March 2026"
