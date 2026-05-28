"""
Recurrence logic for chore calendar occurrences.
Single source of truth for when a chore applies on a given date.
"""
from datetime import datetime, timedelta


def month_bounds(month_str):
    """Return (month_start, month_end_exclusive) as YYYY-MM-DD strings."""
    year, month = month_str.split('-')
    m = int(month)
    if not (1 <= m <= 12):
        raise ValueError(f'Invalid month: {month_str}')
    month_start = f"{year}-{month}-01"
    if m == 12:
        month_end = f"{int(year) + 1}-01-01"
    else:
        month_end = f"{year}-{m + 1:02d}-01"
    return month_start, month_end


def chore_applies_on_date(chore, date_str, skip_dates=None):
    """Return True if a chore should appear on the given YYYY-MM-DD date."""
    if skip_dates and date_str in skip_dates:
        return False
    start = chore['start_date']
    end = chore['end_date']
    if date_str < start or date_str > end:
        return False

    recurrence = chore.get('recurrence')
    if not recurrence:
        return True

    target = datetime.strptime(date_str, '%Y-%m-%d').date()
    anchor = datetime.strptime(start, '%Y-%m-%d').date()

    if recurrence == 'daily':
        return True
    if recurrence == 'weekly':
        return target.weekday() == anchor.weekday()
    if recurrence == 'monthly':
        return target.day == anchor.day
    return True


def occurrence_index_for_date(chore, date_str):
    """Return the 0-based occurrence index of date_str within the chore's occurrences.

    Returns -1 if date_str is not an occurrence date.
    """
    start = chore['start_date']
    end = chore['end_date']
    range_start = datetime.strptime(start, '%Y-%m-%d').date()
    range_end = datetime.strptime(end, '%Y-%m-%d').date()
    target = datetime.strptime(date_str, '%Y-%m-%d').date()

    if target < range_start or target > range_end:
        return -1

    index = 0
    current = range_start
    while current <= range_end:
        d = current.strftime('%Y-%m-%d')
        if chore_applies_on_date(chore, d):
            if current == target:
                return index
            index += 1
        current += timedelta(days=1)
    return -1


def dates_for_chore_in_month(chore, month_str, skip_dates=None):
    """Return sorted YYYY-MM-DD dates in month_str where chore applies."""
    month_start, month_end = month_bounds(month_str)
    range_start = max(chore['start_date'], month_start)
    range_end_exclusive = month_end
    if range_start >= range_end_exclusive:
        return []

    end_inclusive = chore['end_date']
    last_day = datetime.strptime(range_end_exclusive, '%Y-%m-%d').date() - timedelta(days=1)
    range_end = min(end_inclusive, last_day.strftime('%Y-%m-%d'))

    dates = []
    current = datetime.strptime(range_start, '%Y-%m-%d').date()
    end = datetime.strptime(range_end, '%Y-%m-%d').date()
    while current <= end:
        date_str = current.strftime('%Y-%m-%d')
        if chore_applies_on_date(chore, date_str, skip_dates=skip_dates):
            dates.append(date_str)
        current += timedelta(days=1)
    return dates
