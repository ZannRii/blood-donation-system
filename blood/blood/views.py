from django.shortcuts import render, redirect
from django.utils import timezone

from accounts.models import User
from donors.models import Appointment, Donation
from requests_app.models import BloodRequest


def home(request):
    open_requests = BloodRequest.objects.filter(
        status=BloodRequest.Status.OPEN
    ).select_related('requester')[:6]

    if not request.user.is_authenticated:
        return render(request, 'home_public.html', {'open_requests': open_requests})

    user = request.user
    needs_email_verification = not user.is_email_verified
    needs_nrc_verification = not user.is_nrc_verified
    needs_nrc_submission = needs_nrc_verification and not user.has_nrc_documents
    nrc_rejected = user.nrc_verification_status == User.NRCStatus.REJECTED
    nrc_rejection_reason = user.nrc_rejection_reason

    if user.is_staff or user.role == 'ADMIN':
        return redirect('staff_dashboard')

    if user.is_donor:
        profile = getattr(user, 'donor_profile', None)
        is_eligible = False
        upcoming_appointments = []
        donation_history = []
        weight_ok = False
        last_donation_ok = True
        days_since_last = None
        next_eligible_date = None
        if profile:
            is_eligible = profile.is_eligible()
            upcoming_appointments = list(
                Appointment.objects.filter(
                    donor=profile,
                    appointment_date__gte=timezone.now().date(),
                    status__in=['PENDING', 'APPROVED']
                ).order_by('appointment_date', 'appointment_time')[:3]
            )
            donation_history = list(
                Donation.objects.filter(donor=profile)
                .order_by('-donated_at')[:5]
            )
            if profile.weight is not None:
                weight_ok = profile.weight >= 45
            days_since_last = profile.days_since_last_donation()
            if profile.last_donation_date:
                last_donation_ok = days_since_last is not None and days_since_last >= 90
            next_eligible_date = profile.next_eligible_date()

        context = {
            'open_requests': open_requests,
            'profile': profile,
            'is_eligible': is_eligible,
            'upcoming_appointments': upcoming_appointments,
            'donation_history': donation_history,
            'weight_ok': weight_ok,
            'last_donation_ok': last_donation_ok,
            'days_since_last': days_since_last,
            'next_eligible_date': next_eligible_date,
            'needs_email_verification': needs_email_verification,
            'needs_nrc_verification': needs_nrc_verification,
            'needs_nrc_submission': needs_nrc_submission,
            'nrc_rejected': nrc_rejected,
            'nrc_rejection_reason': nrc_rejection_reason,
        }
        return render(request, 'home_donor.html', context)

    if user.is_requester:
        requester_verification = getattr(user, 'requester_verification', None)
        requester_verification_submitted = bool(
            requester_verification and requester_verification.submitted_at
        )
        requester_verification_rejected = bool(
            requester_verification
            and requester_verification.status == 'REJECTED'
        )
        requester_verification_pending = bool(
            requester_verification
            and requester_verification.status == 'PENDING'
            and requester_verification_submitted
        )
        needs_requester_verification_submission = not requester_verification_submitted
        context = {
            'open_requests': open_requests,
            'my_open_requests': BloodRequest.objects.filter(
                requester=user,
                status=BloodRequest.Status.OPEN
            ).count(),
            'my_active_requests': BloodRequest.objects.filter(
                requester=user,
                status__in=[BloodRequest.Status.PENDING_REVIEW, BloodRequest.Status.OPEN]
            ).count(),
            'needs_email_verification': needs_email_verification,
            'needs_nrc_verification': needs_nrc_verification,
            'needs_nrc_submission': needs_nrc_submission,
            'nrc_rejected': nrc_rejected,
            'nrc_rejection_reason': nrc_rejection_reason,
            'needs_requester_verification_submission': needs_requester_verification_submission,
            'requester_verification_pending': requester_verification_pending,
            'requester_verification_rejected': requester_verification_rejected,
            'requester_rejection_reason': requester_verification.rejection_reason if requester_verification else '',
        }
        return render(request, 'home_requester.html', context)

    return render(request, 'home_public.html', {'open_requests': open_requests})
