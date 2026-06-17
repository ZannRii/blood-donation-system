from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .forms import AdminUserCreationForm, CustomUserChangeForm
from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    model = User
    add_form = AdminUserCreationForm
    form = CustomUserChangeForm

    list_display = (
        'email',
        'preferred_name',
        'role',
        'nrc_number',
        'gender',
        'is_email_verified',
        'is_nrc_verified',
        'is_active',
        'is_staff',
    )

    list_filter = ('role', 'is_email_verified', 'is_nrc_verified', 'is_active')

    search_fields = ('email', 'nrc_number')

    ordering = ('email',)

    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Personal Info', {'fields': ('nrc_number', 'role', 'preferred_name', 'gender')}),
        ('Permissions', {
            'fields': (
                'is_active',
                'is_staff',
                'is_superuser',
                'is_email_verified',
                'is_nrc_verified',
                'groups',
                'user_permissions',
            )
        }),
        ('Important dates', {'fields': ('last_login',)}),
    )

    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': (
                'email',
                'nrc_number',
                'role',
                'password1',
                'password2',
            ),
        }),
    )
