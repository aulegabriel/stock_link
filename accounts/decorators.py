from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def business_required(view_func):
    """User must be signed in and attached to a business."""

    @login_required
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if request.user.business_id is None:
            if request.user.is_superuser:
                messages.info(request, "Superusers manage all records from the Django admin.")
                return redirect("admin:index")
            messages.error(request, "Your account is not linked to a business yet.")
            return redirect("core:home")
        return view_func(request, *args, **kwargs)

    return wrapper


def admin_required(view_func):
    """Only the business administrator (owner) may use this page."""

    @business_required
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_business_admin:
            raise PermissionDenied("Only an administrator can do this.")
        return view_func(request, *args, **kwargs)

    return wrapper
