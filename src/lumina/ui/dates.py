"""Dates in words for people, in English as the rest of the app.

Not with strftime's %a, %A, %b or %B: creating the QApplication calls setlocale, and from
then on those follow the user's LC_TIME.
"""

_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def day_text(day):
    """ "Friday 16 October 2026", for a date or a datetime."""
    return f"{_DAYS[day.weekday()]} {day.day} {_MONTHS[day.month - 1]} {day.year}"


def when_text(when, joiner=", "):
    """ "Friday 16 October 2026, 09:30"."""
    return f"{day_text(when)}{joiner}{when:%H:%M}"
