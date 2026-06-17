from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.db.models import Sum
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.translation import gettext_lazy as _
from django.shortcuts import render, redirect

from staffpanel.notifications import notify_admins, notify_user

from .forms import AppointmentForm, DonorProfileForm
from .models import Appointment, AppointmentLocation, Donation
from .scheduling import (
    SERVICE_END,
    SERVICE_START,
    LUNCH_END,
    LUNCH_START,
    PROCESSING_MINUTES,
    find_next_available_date,
    get_available_slots_for_date,
    get_slot_statuses_for_date,
)


@login_required
def book_appointment(request):

    user = request.user

    # 1. Role check
    if not user.is_donor:
        messages.error(request, _("Only donors can book appointments."))
        return redirect('home')

    if not user.is_active:
        messages.error(
            request,
            user.deactivation_reason or _("Your account is deactivated. Please contact system admin.")
        )
        return redirect('logout')

    # 2. Email verification check
    if not user.is_email_verified:
        messages.error(request, _("Please verify your email before booking."))
        return redirect('home')

    # 3. NRC verification check
    if not user.is_nrc_verified:
        if not user.has_nrc_documents:
            messages.error(request, _("Please upload your NRC front and back images first."))
            return redirect('nrc_verification')
        if user.nrc_verification_status == user.NRCStatus.REJECTED:
            messages.error(
                request,
                _("Your NRC verification was rejected: %(reason)s") % {
                    'reason': user.nrc_rejection_reason or _("Please contact admin.")
                }
            )
            return redirect('nrc_verification')
        else:
            messages.error(request, _("Your NRC verification is pending."))
        return redirect('home')

    donor_profile = user.donor_profile

    # 4. Eligibility check
    if not donor_profile.is_eligible():
        messages.error(
            request,
            _("You are not eligible to donate yet. Check weight or last donation date.")
        )
        return redirect('home')

    if not donor_profile.blood_group:
        messages.error(
            request,
            _("Please update your blood group before booking.")
        )
        return redirect('donor_profile')

    if Appointment.objects.filter(
        donor=donor_profile,
        appointment_date__gte=timezone.now().date(),
        status__in=['PENDING', 'APPROVED']
    ).exists():
        messages.error(
            request,
            _("You already have an upcoming appointment.")
        )
        return redirect('donor_appointments')

    selected_date = None
    selected_location_id = None
    if request.method == 'POST':
        selected_location_id = request.POST.get('location')
    if not selected_location_id:
        selected_location_id = request.GET.get('location')

    selected_location = None
    if selected_location_id:
        selected_location = AppointmentLocation.objects.filter(
            id=selected_location_id,
            is_active=True
        ).first()
    if not selected_location:
        selected_location = AppointmentLocation.objects.filter(is_active=True).first()
    if not selected_location:
        messages.error(request, _("No appointment locations available."))
        return redirect('home')

    if request.method == 'POST':
        selected_date = parse_date(request.POST.get('appointment_date', ''))
    if not selected_date:
        selected_date = parse_date(request.GET.get('date', ''))
    if not selected_date:
        selected_date = timezone.localdate()

    slot_statuses = get_slot_statuses_for_date(selected_date, location=selected_location)
    available_times = [slot['time'] for slot in slot_statuses if slot['status'] == 'available']

    if request.method == 'POST':
        form = AppointmentForm(request.POST, available_times=available_times)
        if form.is_valid():
            appointment = form.save(commit=False)
            appointment.donor = donor_profile

            try:
                appointment.save()
            except IntegrityError:
                messages.error(
                    request,
                    _("You already have an appointment at this time.")
                )
            else:
                location_name = appointment.location.name if appointment.location else _("TBD")
                notify_admins(
                    title=_("New appointment pending approval"),
                    message=_("%(email)s booked %(date)s at %(time)s (%(location)s).") % {
                        'email': request.user.email,
                        'date': appointment.appointment_date.strftime('%Y-%m-%d'),
                        'time': appointment.appointment_time.strftime('%I:%M %p'),
                        'location': location_name,
                    },
                    category='APPOINTMENT',
                    url_name='appointment_queue',
                )
                messages.success(
                    request,
                    _("Appointment booked successfully. Await admin approval.")
                )
                notify_user(
                    user=request.user,
                    title=_("Appointment booked"),
                    message=_("Your appointment is booked and waiting for admin approval."),
                    category='APPOINTMENT',
                    url_name='donor_appointments',
                )
                return redirect('donor_appointments')

    else:
        form = AppointmentForm(
            initial={
                'appointment_date': selected_date,
                'location': selected_location,
            },
            available_times=available_times
        )

    today = timezone.localdate()
    next_available_date = None
    next_available_slots = []
    if not available_times:
        next_available_date = find_next_available_date(
            selected_date + timedelta(days=1),
            location=selected_location
        )
        if next_available_date:
            next_available_slots = get_available_slots_for_date(
                next_available_date,
                location=selected_location,
                exclude_past=False
            )

    context = {
        'form': form,
        'today': today,
        'selected_date': selected_date,
        'selected_location': selected_location,
        'slot_statuses': slot_statuses,
        'available_times': available_times,
        'next_available_date': next_available_date,
        'next_available_slots': next_available_slots,
        'service_start': SERVICE_START,
        'service_end': SERVICE_END,
        'lunch_start': LUNCH_START,
        'lunch_end': LUNCH_END,
        'processing_minutes': PROCESSING_MINUTES,
    }

    return render(request, 'donors/book_appointment.html', context)


@login_required
def donor_profile(request):
    if not request.user.is_donor:
        messages.error(request, _("Only donors can access this page."))
        return redirect('home')
    if not request.user.is_active:
        messages.error(
            request,
            request.user.deactivation_reason or _("Your account is deactivated. Please contact system admin.")
        )
        return redirect('logout')

    profile = request.user.donor_profile

    if request.method == 'POST':
        form = DonorProfileForm(request.POST, instance=profile, user=request.user)
        if form.is_valid():
            form.save()
            if form.nrc_changed:
                messages.success(request, _("NRC updated. Please upload NRC front/back images again."))
                return redirect('nrc_verification')
            messages.success(request, _("Profile updated successfully."))
            return redirect('donor_profile')
    else:
        form = DonorProfileForm(instance=profile, user=request.user)

    return render(request, 'donors/profile.html', {'form': form})


@login_required
def donor_appointments(request):
    if not request.user.is_donor:
        messages.error(request, _("Only donors can access this page."))
        return redirect('home')
    if not request.user.is_active:
        messages.error(
            request,
            request.user.deactivation_reason or _("Your account is deactivated. Please contact system admin.")
        )
        return redirect('logout')

    profile = request.user.donor_profile
    appointments = Appointment.objects.filter(donor=profile)
    return render(
        request,
        'donors/appointments.html',
        {'appointments': appointments}
    )


@login_required
def reschedule_appointment(request, appointment_id):
    if not request.user.is_donor:
        messages.error(request, _("Only donors can access this page."))
        return redirect('home')
    if not request.user.is_active:
        messages.error(
            request,
            request.user.deactivation_reason or _("Your account is deactivated. Please contact system admin.")
        )
        return redirect('logout')

    profile = request.user.donor_profile
    appointment = Appointment.objects.filter(
        id=appointment_id,
        donor=profile
    ).first()

    if not appointment:
        messages.error(request, _("Appointment not found."))
        return redirect('donor_appointments')

    if appointment.status != 'NO_SHOW':
        messages.error(request, _("Only no-show appointments can be rescheduled."))
        return redirect('donor_appointments')

    messages.info(
        request,
        _("Please book a new appointment to reschedule.")
    )
    return redirect('book_appointment')


@login_required
def donation_history(request):
    if not request.user.is_donor:
        messages.error(request, _("Only donors can access this page."))
        return redirect('home')
    if not request.user.is_active:
        messages.error(
            request,
            request.user.deactivation_reason or _("Your account is deactivated. Please contact system admin.")
        )
        return redirect('logout')

    profile = request.user.donor_profile
    donations = Donation.objects.filter(donor=profile).select_related(
        'appointment',
        'appointment__location'
    ).order_by('-donated_at')

    date_from = parse_date(request.GET.get('date_from', ''))
    date_to = parse_date(request.GET.get('date_to', ''))
    location_id = request.GET.get('location', '')

    if date_from:
        donations = donations.filter(donated_at__date__gte=date_from)
    if date_to:
        donations = donations.filter(donated_at__date__lte=date_to)
    if location_id:
        donations = donations.filter(appointment__location_id=location_id)

    total_donations = donations.count()
    total_units = donations.aggregate(total=Sum('units'))['total'] or 0
    last_donation = donations.first()
    next_eligible_date = profile.next_eligible_date()
    locations = AppointmentLocation.objects.filter(is_active=True).order_by('name')

    context = {
        'donations': donations,
        'total_donations': total_donations,
        'total_units': total_units,
        'last_donation': last_donation,
        'next_eligible_date': next_eligible_date,
        'filters': {
            'date_from': date_from,
            'date_to': date_to,
            'location': location_id,
        },
        'locations': locations,
    }
    return render(request, 'donors/donation_history.html', context)


@login_required
def cancel_appointment(request, appointment_id):
    if not request.user.is_donor:
        messages.error(request, _("Only donors can access this page."))
        return redirect('home')
    if not request.user.is_active:
        messages.error(
            request,
            request.user.deactivation_reason or _("Your account is deactivated. Please contact system admin.")
        )
        return redirect('logout')

    profile = request.user.donor_profile
    appointment = Appointment.objects.filter(
        id=appointment_id,
        donor=profile
    ).first()

    if not appointment:
        messages.error(request, _("Appointment not found."))
        return redirect('donor_appointments')

    if appointment.status not in ['PENDING', 'APPROVED']:
        messages.error(request, _("Only pending or approved appointments can be cancelled."))
        return redirect('donor_appointments')

    appointment.status = 'CANCELLED'
    appointment.save(update_fields=['status'])
    location_name = appointment.location.name if appointment.location else _("TBD")
    notify_admins(
        title=_("Appointment cancelled by donor"),
        message=_("%(email)s cancelled %(date)s at %(time)s (%(location)s).") % {
            'email': request.user.email,
            'date': appointment.appointment_date.strftime('%Y-%m-%d'),
            'time': appointment.appointment_time.strftime('%I:%M %p'),
            'location': location_name,
        },
        category='APPOINTMENT',
        url_name='appointment_queue',
    )
    notify_user(
        user=request.user,
        title=_("Appointment cancelled"),
        message=_("Your appointment on %(date)s at %(time)s was cancelled.") % {
            'date': appointment.appointment_date.strftime('%Y-%m-%d'),
            'time': appointment.appointment_time.strftime('%I:%M %p'),
        },
        category='APPOINTMENT',
        url_name='donor_appointments',
    )
    messages.success(request, _("Appointment cancelled successfully."))
    return redirect('donor_appointments')
