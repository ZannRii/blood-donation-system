from datetime import datetime, time, timedelta

from django.utils import timezone


SERVICE_START = time(9, 0)
SERVICE_END = time(16, 0)
LUNCH_START = time(12, 0)
LUNCH_END = time(13, 0)

SLOT_MINUTES = 60
PROCESSING_MINUTES = 60


def generate_daily_slots():
    slots = []
    current = datetime.combine(timezone.localdate(), SERVICE_START)
    end = datetime.combine(timezone.localdate(), SERVICE_END)

    while current + timedelta(minutes=PROCESSING_MINUTES) <= end:
        slot_time = current.time()
        if not (LUNCH_START <= slot_time < LUNCH_END):
            slots.append(slot_time)
        current += timedelta(minutes=SLOT_MINUTES)

    return slots


def format_slot_choices(slots):
    return [
        (slot.strftime('%H:%M'), slot.strftime('%I:%M %p'))
        for slot in slots
    ]


def get_slot_choices(slots=None):
    return format_slot_choices(slots or generate_daily_slots())


def get_available_slots_for_date(date, location=None, exclude_past=True):
    from .models import Appointment

    slots = generate_daily_slots()
    queryset = Appointment.objects.filter(appointment_date=date)
    if location is not None:
        queryset = queryset.filter(location=location)
    counts = {}
    for appt_time in queryset.exclude(status__in=['CANCELLED', 'REJECTED']).values_list('appointment_time', flat=True):
        counts[appt_time] = counts.get(appt_time, 0) + 1

    capacity = location.capacity_per_slot if location is not None else 1
    available = [slot for slot in slots if counts.get(slot, 0) < capacity]

    if exclude_past and date == timezone.localdate():
        now_time = timezone.localtime().time()
        available = [slot for slot in available if slot > now_time]

    return available


def get_slot_statuses_for_date(date, location=None):
    from .models import Appointment

    slots = generate_daily_slots()
    queryset = Appointment.objects.filter(appointment_date=date)
    if location is not None:
        queryset = queryset.filter(location=location)
    counts = {}
    for appt_time in queryset.exclude(status__in=['CANCELLED', 'REJECTED']).values_list('appointment_time', flat=True):
        counts[appt_time] = counts.get(appt_time, 0) + 1

    capacity = location.capacity_per_slot if location is not None else 1
    statuses = []
    now_time = None
    if date == timezone.localdate():
        now_time = timezone.localtime().time()

    for slot in slots:
        count = counts.get(slot, 0)
        remaining = max(capacity - count, 0)
        if count >= capacity:
            status = 'booked'
        elif now_time and slot <= now_time:
            status = 'past'
        else:
            status = 'available'
        fill_pct = int((count / capacity) * 100) if capacity else 100
        statuses.append({
            'time': slot,
            'status': status,
            'count': count,
            'remaining': remaining,
            'capacity': capacity,
            'fill_pct': fill_pct,
        })

    return statuses


def find_next_available_date(start_date, location=None, max_days=14):
    for offset in range(max_days):
        day = start_date + timedelta(days=offset)
        if get_available_slots_for_date(day, location=location):
            return day
    return None
