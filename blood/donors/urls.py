from django.urls import path
from .views import (
    book_appointment,
    cancel_appointment,
    donor_appointments,
    donor_profile,
    donation_history,
    reschedule_appointment,
)

urlpatterns = [
    path('profile/', donor_profile, name='donor_profile'),
    path('appointment/book/', book_appointment, name='book_appointment'),
    path('appointments/', donor_appointments, name='donor_appointments'),
    path('donations/', donation_history, name='donation_history'),
    path('appointments/<int:appointment_id>/cancel/', cancel_appointment, name='cancel_appointment'),
    path('appointments/<int:appointment_id>/reschedule/', reschedule_appointment, name='reschedule_appointment'),
]
