from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST

from donors.models import AppointmentLocation
from staffpanel.notifications import notify_admins, notify_user

from .forms import BloodRequestForm, RequesterVerificationForm
from .models import BloodRequest, RequesterVerification


@login_required
def requester_verification(request):
    if not request.user.is_requester:
        messages.error(request, _('Only requester accounts can access this page.'))
        return redirect('home')

    if request.user.is_staff or request.user.role == 'ADMIN':
        messages.error(request, _('This page is only for donor/requester users.'))
        return redirect('staff_dashboard')

    verification = RequesterVerification.objects.filter(user=request.user).first()

    if request.method == 'POST':
        form = RequesterVerificationForm(
            request.POST,
            request.FILES,
            instance=verification if verification else None,
        )
        if form.is_valid():
            verification = form.save(commit=False)
            verification.user = request.user
            verification.status = RequesterVerification.Status.PENDING
            verification.rejection_reason = ''
            verification.reviewed_at = None
            verification.reviewed_by = None
            verification.submitted_at = timezone.now()
            verification.save()
            notify_admins(
                title=_("Requester verification submitted"),
                message=_("%(email)s submitted requester verification documents for review.") % {
                    'email': request.user.email,
                },
                category='VERIFICATION',
                url_name='requester_verification_queue',
            )
            notify_user(
                user=request.user,
                title=_("Requester verification submitted"),
                message=_("Your requester verification is submitted and waiting for admin review."),
                category='VERIFICATION',
                url_name='requester_verification',
            )
            messages.success(request, _('Requester verification submitted. Admin will review soon.'))
            return redirect('home')
    else:
        form = RequesterVerificationForm(instance=verification)

    return render(
        request,
        'requests_app/requester_verification.html',
        {
            'form': form,
            'verification': verification,
        }
    )


@login_required
def create_request(request):
    if not request.user.is_requester:
        messages.error(request, _('Only requesters can create blood requests.'))
        return redirect('home')

    if not request.user.is_active:
        messages.error(
            request,
            request.user.deactivation_reason or _('Your account is deactivated. Please contact system admin.')
        )
        return redirect('logout')

    if not request.user.is_email_verified:
        messages.error(request, _('Please verify your email before creating a request.'))
        return redirect('home')

    if not request.user.is_nrc_verified:
        if not request.user.has_nrc_documents:
            messages.error(request, _('Please upload your NRC front and back images first.'))
            return redirect('nrc_verification')
        if request.user.nrc_verification_status == request.user.NRCStatus.REJECTED:
            messages.error(
                request,
                _('Your NRC verification was rejected: %(reason)s') % {
                    'reason': request.user.nrc_rejection_reason or _('Please contact admin.'),
                }
            )
            return redirect('nrc_verification')
        else:
            messages.error(request, _('Your NRC verification is pending.'))
        return redirect('home')

    requester_verification_obj = getattr(request.user, 'requester_verification', None)
    if not requester_verification_obj:
        messages.error(request, _('Please complete requester verification before creating a request.'))
        return redirect('requester_verification')
    if not requester_verification_obj.has_documents:
        messages.error(request, _('Please upload requester medical proof image first.'))
        return redirect('requester_verification')
    if requester_verification_obj.status == RequesterVerification.Status.REJECTED:
        messages.error(
            request,
            _('Requester verification was rejected: %(reason)s') % {
                'reason': requester_verification_obj.rejection_reason or _('Please contact admin.')
            }
        )
        return redirect('requester_verification')
    if requester_verification_obj.status != RequesterVerification.Status.VERIFIED:
        messages.error(request, _('Your requester verification is pending.'))
        return redirect('home')

    if BloodRequest.objects.filter(
        requester=request.user,
        status__in=[BloodRequest.Status.PENDING_REVIEW, BloodRequest.Status.OPEN]
    ).count() >= 3:
        messages.error(
            request,
            _('You already have 3 active requests. Please close one before creating another.')
        )
        return redirect('my_requests')

    if not AppointmentLocation.objects.filter(is_active=True).exists():
        messages.error(
            request,
            _('No hospitals are available now. Please ask admin to add hospitals first.')
        )
        return redirect('my_requests')

    if request.method == 'POST':
        form = BloodRequestForm(request.POST, request.FILES)
        if form.is_valid():
            blood_request = form.save(commit=False)
            blood_request.requester = request.user
            blood_request.status = BloodRequest.Status.PENDING_REVIEW
            blood_request.save()
            notify_admins(
                title=_("New blood request submitted"),
                message=_("%(email)s submitted request %(group)s for %(patient)s (%(units)s unit(s)) with doctor instruction image and is waiting admin verification.") % {
                    'email': request.user.email,
                    'group': blood_request.blood_group,
                    'patient': blood_request.patient_name,
                    'units': blood_request.units,
                },
                category='REQUEST',
                url_name='request_queue',
            )
            notify_user(
                user=request.user,
                title=_("Blood request submitted"),
                message=_("Your request for %(patient)s (%(group)s) is waiting for admin verification.") % {
                    'patient': blood_request.patient_name,
                    'group': blood_request.blood_group,
                },
                category='REQUEST',
                url_name='my_requests',
            )
            messages.success(request, _('Blood request submitted. Admin verification is required before going live.'))
            return redirect('my_requests')
    else:
        form = BloodRequestForm()

    return render(request, 'requests_app/create_request.html', {'form': form})


@login_required
def my_requests(request):
    if not request.user.is_requester:
        messages.error(request, _('Only requesters can view this page.'))
        return redirect('home')

    requests = BloodRequest.objects.filter(requester=request.user)
    return render(request, 'requests_app/my_requests.html', {'requests': requests})


@login_required
def open_requests(request):
    queryset = BloodRequest.objects.filter(
        status=BloodRequest.Status.OPEN
    ).select_related('requester')

    return render(
        request,
        'requests_app/open_requests.html',
        {
            'requests': queryset,
        }
    )


@login_required
@require_POST
def update_request_status(request, request_id, status):
    if not request.user.is_requester:
        messages.error(request, _('Only requesters can update requests.'))
        return redirect('home')

    blood_request = get_object_or_404(
        BloodRequest,
        id=request_id,
        requester=request.user
    )

    # Requesters can cancel their own request, but fulfillment must be confirmed by staff/admin.
    if status != BloodRequest.Status.CANCELLED:
        messages.error(request, _('Invalid status update.'))
        return redirect('my_requests')
    if blood_request.status not in {BloodRequest.Status.OPEN, BloodRequest.Status.PENDING_REVIEW}:
        messages.error(request, _('Only pending/open requests can be cancelled.'))
        return redirect('my_requests')

    blood_request.status = status
    blood_request.save(update_fields=['status'])
    notify_admins(
        title=_("Request cancelled by requester"),
        message=_("%(email)s cancelled request for %(patient)s (%(group)s).") % {
            'email': request.user.email,
            'patient': blood_request.patient_name,
            'group': blood_request.blood_group,
        },
        category='REQUEST',
        url_name='request_queue',
    )
    notify_user(
        user=request.user,
        title=_("Request cancelled"),
        message=_("Your request for %(patient)s (%(group)s) was cancelled.") % {
            'patient': blood_request.patient_name,
            'group': blood_request.blood_group,
        },
        category='REQUEST',
        url_name='my_requests',
    )
    messages.success(request, _('Request status updated.'))
    return redirect('my_requests')


@login_required
@require_POST
def pledge_request(request, request_id):
    del request_id
    messages.error(
        request,
        _('Direct donor-to-requester pledges are disabled. Please donate through approved hospital appointments only.')
    )
    return redirect('open_requests')


@login_required
@require_POST
def cancel_pledge(request, request_id):
    del request_id
    messages.error(
        request,
        _('Direct donor-to-requester pledges are disabled. Please donate through approved hospital appointments only.')
    )
    return redirect('open_requests')
