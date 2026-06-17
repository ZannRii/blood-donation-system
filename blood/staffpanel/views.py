from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import F, Q
from django.http import JsonResponse
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST
from urllib.parse import urlencode

from accounts.models import RoleChangeRequest, User
from donors.models import (
    Appointment,
    AppointmentLocation,
    BloodStock,
    DonorProfile,
    Donation,
    HospitalBloodStock,
)
from donors.notifications import send_account_deactivation_email, send_appointment_status_email
from requests_app.models import BloodRequest, RequesterVerification
from requests_app.notifications import send_request_status_email

from .decorators import staff_required
from .forms import StaffDonorProfileForm, StaffUserCreateForm, StaffUserForm
from .models import AdminNotification
from .notifications import notify_admins, notify_user

NRC_REJECT_REASONS = {
    'FRONT_BLUR': _("Front NRC image is unclear. Please upload a clear photo."),
    'BACK_BLUR': _("Back NRC image is unclear. Please upload a clear photo."),
    'NUMBER_MISMATCH': _("NRC number does not match the uploaded images."),
    'NAME_MISMATCH': _("Name on NRC does not match account information."),
    'INVALID': _("NRC format appears invalid."),
    'DUPLICATE': _("This NRC is already linked to another account."),
    'OTHER': _("Other NRC verification issue. Please contact support."),
}

REQUESTER_REJECT_REASONS = {
    'DOC_BLUR': _("Proof image is unclear."),
    'MISMATCH': _("Details do not match proof."),
    'INVALID_CASE': _("Invalid case reference."),
    'PHONE_INVALID': _("Invalid emergency phone."),
    'OTHER': _("Other verification issue."),
}


def _ensure_hospital_stock_rows():
    locations = AppointmentLocation.objects.filter(is_active=True)
    groups = [code for code, _label in DonorProfile.BloodGroup.choices]
    for location in locations:
        for group in groups:
            HospitalBloodStock.objects.get_or_create(
                location=location,
                blood_group=group
            )


def _serialize_notification(item):
    return {
        'id': item.id,
        'title': item.title,
        'category': item.get_category_display(),
        'message': item.message,
        'link': item.link,
        'read_url': reverse('notification_read', kwargs={'notification_id': item.id}),
        'is_read': item.is_read,
        'created_at': timezone.localtime(item.created_at).strftime('%Y-%m-%d %H:%M'),
    }


def _has_three_consecutive_no_shows(donor):
    recent_outcomes = list(
        Appointment.objects.filter(
            donor=donor,
            status__in=['COMPLETED', 'NO_SHOW']
        ).order_by(
            '-appointment_date',
            '-appointment_time'
        ).values_list('status', flat=True)[:3]
    )
    return len(recent_outcomes) == 3 and all(status == 'NO_SHOW' for status in recent_outcomes)


@staff_required
def staff_dashboard(request):
    _ensure_hospital_stock_rows()
    for code, _label in DonorProfile.BloodGroup.choices:
        BloodStock.objects.get_or_create(blood_group=code)

    context = {
        'users_total': User.objects.count(),
        'donors_total': User.objects.filter(role__in=['DONOR', 'BOTH']).count(),
        'requesters_total': User.objects.filter(role__in=['REQUESTER', 'BOTH']).count(),
        'pending_verifications': User.objects.filter(
            is_staff=False,
            is_nrc_verified=False,
            nrc_verification_status=User.NRCStatus.PENDING
        ).exclude(
            nrc_front_image=''
        ).exclude(
            nrc_back_image=''
        ).count(),
        'open_requests': BloodRequest.objects.filter(
            status=BloodRequest.Status.OPEN
        ).count(),
        'pending_requester_verifications': RequesterVerification.objects.filter(
            status=RequesterVerification.Status.PENDING
        ).count(),
        'pending_role_change_requests': RoleChangeRequest.objects.filter(
            status=RoleChangeRequest.Status.PENDING,
            requested_role='BOTH',
        ).count(),
        'pending_appointments': Appointment.objects.filter(
            status='PENDING'
        ).count(),
        'stock_low': HospitalBloodStock.objects.filter(
            location__is_active=True,
            units__lte=5
        ).count(),
    }
    return render(request, 'staffpanel/dashboard.html', context)


@staff_required
def requester_verification_queue(request):
    if request.method == 'POST':
        verification_id = request.POST.get('verification_id')
        action = request.POST.get('action')
        verification = get_object_or_404(
            RequesterVerification.objects.select_related('user'),
            id=verification_id
        )

        if action == 'verify':
            verification.status = RequesterVerification.Status.VERIFIED
            verification.rejection_reason = ''
            verification.reviewed_at = timezone.now()
            verification.reviewed_by = request.user
            verification.save(update_fields=['status', 'rejection_reason', 'reviewed_at', 'reviewed_by'])
            notify_user(
                user=verification.user,
                title=_("Requester verification verified"),
                message=_("Your requester verification is approved by admin."),
                category=AdminNotification.Category.VERIFICATION,
                url_name='create_request',
            )
            messages.success(request, _("Requester verification approved."))
        elif action in {'reject', 'cancel'}:
            reason_code = request.POST.get('reject_reason_code', 'OTHER')
            reason_detail = (request.POST.get('reject_reason_detail', '') or '').strip()
            reason = REQUESTER_REJECT_REASONS.get(reason_code, REQUESTER_REJECT_REASONS['OTHER'])
            if reason_detail:
                reason = _("%(reason)s Details: %(detail)s") % {
                    'reason': reason,
                    'detail': reason_detail,
                }
            verification.status = RequesterVerification.Status.REJECTED
            verification.rejection_reason = reason
            verification.reviewed_at = timezone.now()
            verification.reviewed_by = request.user
            verification.save(update_fields=['status', 'rejection_reason', 'reviewed_at', 'reviewed_by'])
            notify_user(
                user=verification.user,
                title=_("Requester verification rejected"),
                message=reason,
                category=AdminNotification.Category.VERIFICATION,
                url_name='requester_verification',
            )
            messages.success(request, _("Requester verification cancelled with reason shown to user."))
        else:
            messages.error(request, _("Invalid action."))

        return redirect('requester_verification_queue')

    verifications = RequesterVerification.objects.select_related(
        'user',
        'hospital_location',
    ).filter(
        status=RequesterVerification.Status.PENDING
    ).order_by('-submitted_at', '-updated_at')
    return render(
        request,
        'staffpanel/requester_verification_queue.html',
        {
            'verifications': verifications,
            'reject_reasons': REQUESTER_REJECT_REASONS,
        }
    )


@staff_required
def role_change_queue(request):
    if request.method == 'POST':
        request_id = request.POST.get('request_id')
        action = request.POST.get('action')
        admin_note = (request.POST.get('admin_note') or '').strip()
        role_request = get_object_or_404(
            RoleChangeRequest.objects.select_related('user'),
            id=request_id
        )
        if role_request.status != RoleChangeRequest.Status.PENDING:
            messages.error(request, _("This role change request is already processed."))
            return redirect('role_change_queue')

        if action == 'approve':
            with transaction.atomic():
                role_request.status = RoleChangeRequest.Status.APPROVED
                role_request.admin_note = admin_note
                role_request.reviewed_at = timezone.now()
                role_request.reviewed_by = request.user
                role_request.save(update_fields=['status', 'admin_note', 'reviewed_at', 'reviewed_by'])

                member = role_request.user
                member.role = 'BOTH'
                member.save(update_fields=['role'])
                DonorProfile.objects.get_or_create(user=member)

            notify_user(
                user=role_request.user,
                title=_("Dual role approved"),
                message=_("Admin approved your role change. You can now use both donor and requester features."),
                category=AdminNotification.Category.SYSTEM,
                url_name='home',
            )
            messages.success(request, _("Dual role request approved."))
        elif action == 'reject':
            role_request.status = RoleChangeRequest.Status.REJECTED
            role_request.admin_note = admin_note or _("Rejected by admin.")
            role_request.reviewed_at = timezone.now()
            role_request.reviewed_by = request.user
            role_request.save(update_fields=['status', 'admin_note', 'reviewed_at', 'reviewed_by'])
            notify_user(
                user=role_request.user,
                title=_("Dual role request rejected"),
                message=role_request.admin_note,
                category=AdminNotification.Category.SYSTEM,
                url_name='request_dual_role',
            )
            messages.success(request, _("Dual role request rejected."))
        else:
            messages.error(request, _("Invalid action."))

        return redirect('role_change_queue')

    pending_requests = RoleChangeRequest.objects.select_related('user').filter(
        status=RoleChangeRequest.Status.PENDING,
        requested_role='BOTH',
    ).order_by('-created_at')
    recent_requests = RoleChangeRequest.objects.select_related('user', 'reviewed_by').exclude(
        status=RoleChangeRequest.Status.PENDING,
    ).order_by('-reviewed_at', '-created_at')[:20]
    return render(
        request,
        'staffpanel/role_change_queue.html',
        {
            'pending_requests': pending_requests,
            'recent_requests': recent_requests,
        }
    )


@login_required
def admin_notifications(request):
    notifications = AdminNotification.objects.filter(
        recipient=request.user
    ).order_by('-created_at')
    return render(
        request,
        'staffpanel/notifications.html',
        {
            'notifications': notifications,
            'notifications_back_url': 'staff_dashboard' if request.user.is_staff else 'home',
        }
    )


@login_required
def admin_notifications_feed(request):
    scope = request.GET.get('scope', 'recent')
    limit = 60 if scope == 'all' else 6
    queryset = AdminNotification.objects.filter(
        recipient=request.user
    ).order_by('-created_at')
    items = [_serialize_notification(item) for item in queryset[:limit]]
    unread_count = queryset.filter(is_read=False).count()
    return JsonResponse({
        'items': items,
        'unread_count': unread_count,
    })


@login_required
@require_POST
def admin_notification_read(request, notification_id):
    notification = get_object_or_404(
        AdminNotification,
        id=notification_id,
        recipient=request.user
    )
    notification.mark_read()
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'ok': True,
            'notification_id': notification.id,
            'unread_count': AdminNotification.objects.filter(
                recipient=request.user,
                is_read=False
            ).count()
        })
    next_url = request.POST.get('next') or notification.link or 'notifications'
    return redirect(next_url)


@login_required
@require_POST
def admin_notifications_read_all(request):
    AdminNotification.objects.filter(
        recipient=request.user,
        is_read=False
    ).update(
        is_read=True,
        read_at=timezone.now()
    )
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({'ok': True, 'unread_count': 0})
    next_url = request.POST.get('next') or 'notifications'
    return redirect(next_url)


@login_required
@require_POST
def admin_notifications_clear_all(request):
    deleted_count, _deleted_breakdown = AdminNotification.objects.filter(
        recipient=request.user
    ).delete()
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'ok': True,
            'deleted_count': deleted_count,
            'unread_count': 0,
        })
    next_url = request.POST.get('next') or 'notifications'
    return redirect(next_url)


@staff_required
def verification_queue(request):
    if request.method == 'POST':
        user_id = request.POST.get('user_id')
        action = request.POST.get('action')
        user = get_object_or_404(User, id=user_id, is_staff=False)

        if not user.has_nrc_documents:
            messages.error(request, _("NRC front/back images are required before review."))
            return redirect('verification_queue')

        if action == 'verify':
            user.is_nrc_verified = True
            user.nrc_verification_status = User.NRCStatus.VERIFIED
            user.nrc_rejection_reason = ''
            user.save(update_fields=['is_nrc_verified', 'nrc_verification_status', 'nrc_rejection_reason'])
            notify_user(
                user=user,
                title=_("NRC verified"),
                message=_("Your NRC has been verified by admin."),
                category=AdminNotification.Category.VERIFICATION,
                url_name='home',
            )
            messages.success(request, _("NRC verified successfully."))
        elif action in {'reject', 'cancel'}:
            reason_code = request.POST.get('reject_reason_code', 'OTHER')
            reason_detail = (request.POST.get('reject_reason_detail', '') or '').strip()
            reason = NRC_REJECT_REASONS.get(reason_code, NRC_REJECT_REASONS['OTHER'])
            if reason_detail:
                reason = _("%(reason)s Details: %(detail)s") % {
                    'reason': reason,
                    'detail': reason_detail,
                }
            user.is_nrc_verified = False
            user.nrc_verification_status = User.NRCStatus.REJECTED
            user.nrc_rejection_reason = reason
            user.save(update_fields=['is_nrc_verified', 'nrc_verification_status', 'nrc_rejection_reason'])
            notify_user(
                user=user,
                title=_("NRC rejected"),
                message=reason,
                category=AdminNotification.Category.VERIFICATION,
                url_name='nrc_verification',
            )
            messages.success(request, _("NRC verification cancelled with reason shown to user."))
        elif action == 'unverify':
            user.is_nrc_verified = False
            user.nrc_verification_status = User.NRCStatus.PENDING
            user.nrc_rejection_reason = ''
            user.save(update_fields=['is_nrc_verified', 'nrc_verification_status', 'nrc_rejection_reason'])
            notify_user(
                user=user,
                title=_("NRC moved back to pending"),
                message=_("Your NRC verification was reset to pending. Please contact admin if needed."),
                category=AdminNotification.Category.VERIFICATION,
                url_name='nrc_verification',
            )
            messages.success(request, _("NRC verification removed."))
        else:
            messages.error(request, _("Invalid action."))

        return redirect('verification_queue')

    users = User.objects.filter(
        is_staff=False,
        is_nrc_verified=False,
        nrc_verification_status=User.NRCStatus.PENDING,
    ).exclude(
        nrc_front_image=''
    ).exclude(
        nrc_back_image=''
    ).order_by('-nrc_submitted_at', '-created_at')
    return render(
        request,
        'staffpanel/verification_queue.html',
        {
            'users': users,
            'reject_reasons': NRC_REJECT_REASONS,
        }
    )


@staff_required
def appointment_queue(request):
    if request.method == 'POST':
        appointment_id = request.POST.get('appointment_id')
        action = request.POST.get('action')
        donated_units_raw = (request.POST.get('donated_units') or '').strip()
        next_query = (request.POST.get('q') or '').strip()
        next_status = (request.POST.get('status') or '').strip()
        appointment = get_object_or_404(Appointment, id=appointment_id)
        previous_status = appointment.status

        if action in ['APPROVED', 'REJECTED', 'COMPLETED', 'NO_SHOW']:
            update_fields = ['status']
            success_message = ("Appointment updated.")
            if action == 'COMPLETED':
                try:
                    donated_units = int(donated_units_raw or '1')
                except ValueError:
                    messages.error(request, _("Donation units must be a number."))
                    return redirect('appointment_queue')

                if donated_units < 1 or donated_units > 5:
                    messages.error(request, _("Donation units must be between 1 and 5."))
                    return redirect('appointment_queue')

                if not appointment.donor.blood_group:
                    messages.error(request, _("Donor blood group is missing. Update donor profile first."))
                    return redirect('appointment_queue')

                appointment.donated_units = donated_units
                update_fields.append('donated_units')
                if previous_status == 'COMPLETED':
                    try:
                        with transaction.atomic():
                            donation = Donation.objects.select_for_update().filter(
                                appointment=appointment
                            ).first()
                            if donation:
                                delta = donated_units - donation.units
                                if delta != 0:
                                    stock, stock_created = BloodStock.objects.select_for_update().get_or_create(
                                        blood_group=donation.blood_group
                                    )
                                    del stock_created
                                    if stock.units + delta < 0:
                                        raise ValueError(
                                            _("Cannot reduce units because central stock would become negative.")
                                        )

                                    hospital_stock = None
                                    if appointment.location:
                                        hospital_stock, hospital_stock_created = HospitalBloodStock.objects.select_for_update().get_or_create(
                                            location=appointment.location,
                                            blood_group=donation.blood_group
                                        )
                                        del hospital_stock_created
                                        if hospital_stock.units + delta < 0:
                                            raise ValueError(
                                                _("Cannot reduce units because selected hospital stock would become negative.")
                                            )

                                    Donation.objects.filter(pk=donation.pk).update(units=donated_units)
                                    BloodStock.objects.filter(pk=stock.pk).update(units=F('units') + delta)
                                    if hospital_stock:
                                        HospitalBloodStock.objects.filter(pk=hospital_stock.pk).update(
                                            units=F('units') + delta
                                        )
                            else:
                                Donation.objects.create(
                                    donor=appointment.donor,
                                    appointment=appointment,
                                    blood_group=appointment.donor.blood_group,
                                    units=donated_units,
                                )

                            appointment.status = action
                            appointment.save(update_fields=update_fields)
                    except ValueError as error:
                        messages.error(request, str(error))
                        return redirect('appointment_queue')

                    success_message = _("Donated units updated and synced to history/stock.")
                else:
                    appointment.status = action
                    appointment.save(update_fields=update_fields)
            else:
                appointment.status = action
                appointment.save(update_fields=update_fields)

            messages.success(request, success_message)
            send_appointment_status_email(appointment)

            status_text = appointment.get_status_display()
            if action == 'COMPLETED':
                status_text = _("%(status)s (%(units)s unit(s))") % {
                    'status': appointment.get_status_display(),
                    'units': appointment.donated_units,
                }
            notify_user(
                user=appointment.donor.user,
                title=_("Appointment status updated"),
                message=_("Your appointment on %(date)s at %(time)s is now %(status)s.") % {
                    'date': appointment.appointment_date.strftime('%Y-%m-%d'),
                    'time': appointment.appointment_time.strftime('%I:%M %p'),
                    'status': status_text,
                },
                category=AdminNotification.Category.APPOINTMENT,
                url_name='donor_appointments',
            )

            if action == 'NO_SHOW' and _has_three_consecutive_no_shows(appointment.donor):
                donor_user = appointment.donor.user
                if donor_user.is_active:
                    donor_user.is_active = False
                    donor_user.deactivation_reason = _(
                        "Your account was auto-deactivated after 3 consecutive no-show appointments. "
                        "Please contact system admin to reactivate your account."
                    )
                    donor_user.save(update_fields=['is_active', 'deactivation_reason'])
                    notify_user(
                        user=donor_user,
                        title=_("Account temporarily deactivated"),
                        message=donor_user.deactivation_reason,
                        category=AdminNotification.Category.SYSTEM,
                        url_name='home',
                    )
                    send_account_deactivation_email(
                        donor_user,
                        donor_user.deactivation_reason,
                    )
                    notify_admins(
                        title=_("Donor auto-deactivated"),
                        message=_("%(email)s reached 3 consecutive no-show appointments and was auto-deactivated.") % {
                            'email': donor_user.email,
                        },
                        category=AdminNotification.Category.APPOINTMENT,
                        url_name='user_detail',
                        url_kwargs={'user_id': donor_user.id},
                    )
                    messages.warning(
                        request,
                        _("Donor reached 3 consecutive no-shows and was auto-deactivated."),
                    )
        else:
            messages.error(request, _("Invalid status update."))

        params = {}
        if next_query:
            params['q'] = next_query
        if next_status:
            params['status'] = next_status
        redirect_url = reverse('appointment_queue')
        if params:
            redirect_url = f"{redirect_url}?{urlencode(params)}"
        return redirect(redirect_url)

    search_query = (request.GET.get('q') or '').strip()
    status_filter = (request.GET.get('status') or '').strip().upper()
    valid_statuses = [choice[0] for choice in Appointment.STATUS_CHOICES]
    appointments_qs = Appointment.objects.select_related('donor__user', 'location')
    if search_query:
        appointments_qs = appointments_qs.filter(
            Q(donor__user__email__icontains=search_query)
            | Q(donor__user__preferred_name__icontains=search_query)
            | Q(location__name__icontains=search_query)
            | Q(location__city__icontains=search_query)
            | Q(status__icontains=search_query)
        )
    if status_filter in valid_statuses:
        appointments_qs = appointments_qs.filter(status=status_filter)
    appointments = appointments_qs.order_by('-appointment_date', '-appointment_time')
    return render(
        request,
        'staffpanel/appointment_queue.html',
        {
            'appointments': appointments,
            'search_query': search_query,
            'status_filter': status_filter,
            'status_choices': Appointment.STATUS_CHOICES,
        }
    )


@staff_required
def request_queue(request):
    _ensure_hospital_stock_rows()
    if request.method == 'POST':
        request_id = request.POST.get('request_id')
        action = request.POST.get('action')
        blood_request = get_object_or_404(BloodRequest, id=request_id)

        if action == BloodRequest.Status.FULFILLED:
            stock_id = request.POST.get('stock_id')
            if not stock_id:
                messages.error(request, _("Select a hospital stock source before fulfilling."))
                return redirect('request_queue')
            try:
                with transaction.atomic():
                    hospital_stock = HospitalBloodStock.objects.select_for_update().select_related('location').get(
                        id=stock_id,
                        blood_group=blood_request.blood_group,
                        location__is_active=True
                    )
                    if hospital_stock.units < blood_request.units:
                        messages.error(
                            request,
                            _("Not enough stock at %(hospital)s. Available: %(available)s unit(s).") % {
                                'hospital': hospital_stock.location.name,
                                'available': hospital_stock.units,
                            }
                        )
                        return redirect('request_queue')

                    HospitalBloodStock.objects.filter(pk=hospital_stock.pk).update(
                        units=F('units') - blood_request.units
                    )
                    hospital_stock.refresh_from_db(fields=['units'])

                    blood_request.status = BloodRequest.Status.FULFILLED
                    blood_request.fulfilled_from_location = hospital_stock.location
                    blood_request.fulfilled_at = timezone.now()
                    blood_request.fulfillment_note = _(
                        "Fulfilled from %(hospital)s (%(city)s). Remaining %(group)s stock: %(units)s unit(s)."
                    ) % {
                        'hospital': hospital_stock.location.name,
                        'city': hospital_stock.location.city,
                        'group': blood_request.blood_group,
                        'units': hospital_stock.units,
                    }
                    blood_request.save(
                        update_fields=[
                            'status',
                            'fulfilled_from_location',
                            'fulfilled_at',
                            'fulfillment_note',
                        ]
                    )
            except HospitalBloodStock.DoesNotExist:
                messages.error(request, _("Selected stock source is not available."))
                return redirect('request_queue')

            send_request_status_email(blood_request)
            notify_user(
                user=blood_request.requester,
                title=_("Request fulfilled"),
                message=blood_request.fulfillment_note or _("Your blood request was fulfilled by admin."),
                category=AdminNotification.Category.REQUEST,
                url_name='my_requests',
            )
            messages.success(request, _("Request fulfilled and requester notified."))
        elif action == BloodRequest.Status.CANCELLED:
            blood_request.status = BloodRequest.Status.CANCELLED
            blood_request.fulfilled_from_location = None
            blood_request.fulfilled_at = None
            blood_request.fulfillment_note = _("Cancelled by admin.")
            blood_request.save(
                update_fields=['status', 'fulfilled_from_location', 'fulfilled_at', 'fulfillment_note']
            )
            send_request_status_email(blood_request)
            notify_user(
                user=blood_request.requester,
                title=_("Request cancelled by admin"),
                message=_("Your request for %(patient)s (%(group)s) was cancelled by admin.") % {
                    'patient': blood_request.patient_name,
                    'group': blood_request.blood_group,
                },
                category=AdminNotification.Category.REQUEST,
                url_name='my_requests',
            )
            messages.success(request, _("Request cancelled and requester notified."))
        elif action == BloodRequest.Status.OPEN:
            if not blood_request.doctor_instruction_image:
                messages.error(request, _("Doctor instruction form image is required before verification."))
                return redirect('request_queue')
            blood_request.status = BloodRequest.Status.OPEN
            blood_request.fulfilled_from_location = None
            blood_request.fulfilled_at = None
            blood_request.fulfillment_note = ''
            blood_request.save(
                update_fields=['status', 'fulfilled_from_location', 'fulfilled_at', 'fulfillment_note']
            )
            notify_user(
                user=blood_request.requester,
                title=_("Request verified and opened"),
                message=_("Admin verified your request for %(patient)s (%(group)s). It is now visible to hospitals and donors.") % {
                    'patient': blood_request.patient_name,
                    'group': blood_request.blood_group,
                },
                category=AdminNotification.Category.REQUEST,
                url_name='my_requests',
            )
            messages.success(request, _("Request moved to OPEN."))
        else:
            messages.error(request, _("Invalid status update."))

        return redirect('request_queue')

    requests = list(
        BloodRequest.objects.select_related('requester', 'hospital_location', 'fulfilled_from_location')
    )
    for request_item in requests:
        request_item.stock_options = list(
            HospitalBloodStock.objects.select_related('location').filter(
                location__is_active=True,
                blood_group=request_item.blood_group,
                units__gt=0
            ).order_by('-units', 'location__name')
        )
    return render(request, 'staffpanel/request_queue.html', {'requests': requests})


@staff_required
def stock_overview(request):
    _ensure_hospital_stock_rows()
    for code, _label in DonorProfile.BloodGroup.choices:
        BloodStock.objects.get_or_create(blood_group=code)

    hospitals = AppointmentLocation.objects.filter(is_active=True).order_by('name')
    selected_hospital_id = (request.GET.get('hospital') or '').strip()
    stock_query = (request.GET.get('q') or '').strip().upper().replace(' ', '')
    if stock_query.startswith('0'):
        # Accept common input like "0+" and normalize to blood group "O+".
        stock_query = f"O{stock_query[1:]}"
    if selected_hospital_id and not hospitals.filter(id=selected_hospital_id).exists():
        selected_hospital_id = ''
    selected_hospital = hospitals.filter(id=selected_hospital_id).first() if selected_hospital_id else None

    if request.method == 'POST':
        stock_id = request.POST.get('hospital_stock_id')
        units_value = request.POST.get('units')
        post_hospital = (request.POST.get('hospital') or '').strip()
        post_query = (request.POST.get('q') or '').strip()
        stock = get_object_or_404(
            HospitalBloodStock.objects.select_related('location'),
            id=stock_id
        )

        try:
            units = int(units_value)
        except (TypeError, ValueError):
            messages.error(request, _("Units must be a number."))
        else:
            if units < 0:
                messages.error(request, _("Units cannot be negative."))
            else:
                stock.units = units
                stock.save(update_fields=['units'])
                messages.success(request, _("Stock updated."))

        params = {}
        if post_hospital:
            params['hospital'] = post_hospital
        if post_query:
            params['q'] = post_query
        redirect_url = reverse('stock_overview')
        if params:
            redirect_url = f"{redirect_url}?{urlencode(params)}"
        return redirect(redirect_url)

    stocks = HospitalBloodStock.objects.none()
    if selected_hospital:
        stocks_qs = HospitalBloodStock.objects.select_related('location').filter(
            location=selected_hospital
        )
        if stock_query:
            stocks_qs = stocks_qs.filter(blood_group__icontains=stock_query)
        stocks = stocks_qs.order_by('blood_group')

    stock_search_results = HospitalBloodStock.objects.none()
    if stock_query:
        stock_search_results_qs = HospitalBloodStock.objects.select_related('location').filter(
            location__is_active=True,
            blood_group__icontains=stock_query
        )
        if selected_hospital:
            stock_search_results_qs = stock_search_results_qs.filter(location=selected_hospital)
        stock_search_results = stock_search_results_qs.order_by('location__name', 'blood_group')

    recent_donations_qs = Donation.objects.select_related(
        'donor__user',
        'appointment__location',
    )
    if selected_hospital:
        recent_donations_qs = recent_donations_qs.filter(appointment__location=selected_hospital)
    if stock_query:
        recent_donations_qs = recent_donations_qs.filter(blood_group__icontains=stock_query)
    recent_donations = recent_donations_qs.order_by('-donated_at')[:30]
    return render(
        request,
        'staffpanel/stock_overview.html',
        {
            'stocks': stocks,
            'recent_donations': recent_donations,
            'hospitals': hospitals,
            'selected_hospital': selected_hospital,
            'selected_hospital_id': selected_hospital_id,
            'stock_query': stock_query,
            'stock_search_results': stock_search_results,
        }
    )


@staff_required
def user_directory(request):
    role = request.GET.get('role', '')
    search_query = (request.GET.get('q') or '').strip()
    users = User.objects.all().order_by('-created_at')
    if role == 'DONOR':
        users = users.filter(role__in=['DONOR', 'BOTH'])
    elif role == 'REQUESTER':
        users = users.filter(role__in=['REQUESTER', 'BOTH'])
    elif role == 'ADMIN':
        users = users.filter(role='ADMIN')
    if search_query:
        users = users.filter(
            Q(email__icontains=search_query)
            | Q(preferred_name__icontains=search_query)
            | Q(nrc_number__icontains=search_query)
        )

    context = {
        'users': users,
        'active_role': role,
        'search_query': search_query,
        'users_total': User.objects.count(),
        'donors_total': User.objects.filter(role__in=['DONOR', 'BOTH']).count(),
        'requesters_total': User.objects.filter(role__in=['REQUESTER', 'BOTH']).count(),
        'admins_total': User.objects.filter(role='ADMIN').count(),
    }
    return render(request, 'staffpanel/user_directory.html', context)


@staff_required
def user_detail(request, user_id):
    user = get_object_or_404(User, id=user_id)
    donor_profile = getattr(user, 'donor_profile', None)
    requester_verification = getattr(user, 'requester_verification', None)
    donor_stats = None
    donor_eligible = None
    donor_appointments = []
    donor_donations = []
    if donor_profile:
        donor_appointments = list(
            Appointment.objects.filter(donor=donor_profile)
            .select_related('location')
            .order_by('-appointment_date', '-appointment_time')[:12]
        )
        donor_donations = list(
            Donation.objects.filter(donor=donor_profile)
            .select_related('appointment', 'appointment__location')
            .order_by('-donated_at')[:12]
        )
        donor_stats = {
            'appointments_total': Appointment.objects.filter(donor=donor_profile).count(),
            'donations_total': Donation.objects.filter(donor=donor_profile).count(),
        }
        donor_eligible = donor_profile.is_eligible()
    requester_requests = list(
        BloodRequest.objects.filter(requester=user).order_by('-created_at')[:12]
    )
    requester_stats = {
        'requests_total': BloodRequest.objects.filter(requester=user).count(),
        'open_total': BloodRequest.objects.filter(
            requester=user,
            status=BloodRequest.Status.OPEN
        ).count(),
        'fulfilled_total': BloodRequest.objects.filter(
            requester=user,
            status=BloodRequest.Status.FULFILLED
        ).count(),
        'cancelled_total': BloodRequest.objects.filter(
            requester=user,
            status=BloodRequest.Status.CANCELLED
        ).count(),
    }
    role_change_history = list(
        RoleChangeRequest.objects.filter(user=user).order_by('-created_at')[:8]
    )

    context = {
        'member': user,
        'donor_profile': donor_profile,
        'requester_verification': requester_verification,
        'donor_stats': donor_stats,
        'donor_eligible': donor_eligible,
        'donor_appointments': donor_appointments,
        'donor_donations': donor_donations,
        'requester_requests': requester_requests,
        'requester_stats': requester_stats,
        'role_change_history': role_change_history,
    }
    return render(request, 'staffpanel/user_detail.html', context)


@staff_required
def user_create(request):
    if request.method == 'POST':
        user_form = StaffUserCreateForm(request.POST)
        donor_form = StaffDonorProfileForm(request.POST)
        if user_form.is_valid():
            role = user_form.cleaned_data.get('role')
            if role not in {'DONOR', 'BOTH'} or donor_form.is_valid():
                user = user_form.save(commit=False)
                user.set_password(user_form.cleaned_data['password1'])
                user.is_staff = role == 'ADMIN'
                user.save()
                if role in {'DONOR', 'BOTH'}:
                    donor_profile = getattr(user, 'donor_profile', None)
                    if not donor_profile:
                        donor_profile = DonorProfile(user=user)
                    donor_form = StaffDonorProfileForm(request.POST, instance=donor_profile)
                    if donor_form.is_valid():
                        donor_form.save()
                messages.success(request, _("User created successfully."))
                return redirect('user_detail', user_id=user.id)
    else:
        user_form = StaffUserCreateForm()
        donor_form = StaffDonorProfileForm()

    context = {
        'user_form': user_form,
        'donor_form': donor_form,
        'is_edit': False,
    }
    return render(request, 'staffpanel/user_form.html', context)


@staff_required
def user_edit(request, user_id):
    user = get_object_or_404(User, id=user_id)
    donor_profile = getattr(user, 'donor_profile', None)

    if request.method == 'POST':
        user_form = StaffUserForm(request.POST, instance=user)
        donor_form = StaffDonorProfileForm(request.POST, instance=donor_profile)
        if user_form.is_valid():
            role = user_form.cleaned_data.get('role')
            if role not in {'DONOR', 'BOTH'} or donor_form.is_valid():
                member = user_form.save(commit=False)
                member.is_staff = role == 'ADMIN'
                member.save()
                if member.is_active and member.deactivation_reason:
                    member.deactivation_reason = ''
                    member.save(update_fields=['deactivation_reason'])
                if role in {'DONOR', 'BOTH'}:
                    donor_profile, donor_profile_created = DonorProfile.objects.get_or_create(user=member)
                    del donor_profile_created
                    donor_form = StaffDonorProfileForm(request.POST, instance=donor_profile)
                    if donor_form.is_valid():
                        donor_form.save()
                messages.success(request, _("User updated successfully."))
                return redirect('user_detail', user_id=member.id)
    else:
        user_form = StaffUserForm(instance=user)
        donor_form = StaffDonorProfileForm(instance=donor_profile)

    context = {
        'user_form': user_form,
        'donor_form': donor_form,
        'is_edit': True,
        'member': user,
    }
    return render(request, 'staffpanel/user_form.html', context)


@staff_required
def user_delete_permanent(request, user_id):
    user = get_object_or_404(User, id=user_id)
    if request.method == 'POST':
        if request.user.id == user.id:
            messages.error(request, _("You cannot permanently delete your own account."))
            return redirect('user_detail', user_id=user.id)

        deleted_email = user.email
        user.delete()
        messages.success(
            request,
            _("User permanently deleted: %(email)s") % {'email': deleted_email}
        )
    return redirect('user_directory')
