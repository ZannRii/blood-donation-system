from django.urls import path

from .views import (
    requester_verification,
    create_request,
    my_requests,
    open_requests,
    update_request_status,
    pledge_request,
    cancel_pledge,
)

urlpatterns = [
    path('requests/verification/', requester_verification, name='requester_verification'),
    path('requests/new/', create_request, name='create_request'),
    path('requests/mine/', my_requests, name='my_requests'),
    path('requests/open/', open_requests, name='open_requests'),
    path('requests/<int:request_id>/pledge/', pledge_request, name='pledge_request'),
    path('requests/<int:request_id>/pledge/cancel/', cancel_pledge, name='cancel_pledge'),
    path(
        'requests/<int:request_id>/status/<str:status>/',
        update_request_status,
        name='update_request_status'
    ),
]
