from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth import views as auth_views
from django.shortcuts import get_object_or_404, redirect, render

from .decorators import admin_required, business_required
from .forms import (
    AccountForm,
    LoginForm,
    RegisterForm,
    StaffCreateForm,
    StaffUpdateForm,
    StyledPasswordChangeForm,
)
from .models import User


class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


def register(request):
    if request.user.is_authenticated:
        return redirect("inventory:dashboard")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user, backend="accounts.backends.EmailOrUsernameBackend")
        messages.success(
            request,
            f"Welcome, {user.full_name}! Your business is set up. Start by adding a few products.",
        )
        return redirect("inventory:dashboard")
    return render(request, "accounts/register.html", {"form": form})


@business_required
def account(request):
    form = AccountForm(request.POST or None, instance=request.user)
    password_form = StyledPasswordChangeForm(request.user, prefix="pw")
    if request.method == "POST":
        if "change_password" in request.POST:
            password_form = StyledPasswordChangeForm(request.user, request.POST, prefix="pw")
            form = AccountForm(instance=request.user)
            if password_form.is_valid():
                user = password_form.save()
                update_session_auth_hash(request, user)
                messages.success(request, "Your password has been changed.")
                return redirect("accounts:account")
        elif form.is_valid():
            form.save()
            messages.success(request, "Your details have been updated.")
            return redirect("accounts:account")
    return render(request, "accounts/account.html", {"form": form, "password_form": password_form})


@admin_required
def staff_list(request):
    members = User.objects.filter(business=request.user.business).order_by("-is_active", "role", "full_name")
    return render(request, "accounts/staff_list.html", {"members": members})


@admin_required
def staff_create(request):
    form = StaffCreateForm(request.POST or None, initial={"role": User.Role.STAFF})
    if request.method == "POST" and form.is_valid():
        member = form.save(business=request.user.business)
        messages.success(request, f"{member.full_name} can now sign in with {member.email}.")
        return redirect("accounts:staff_list")
    return render(request, "accounts/staff_form.html", {"form": form, "title": "Add a user"})


@admin_required
def staff_edit(request, pk):
    member = get_object_or_404(User, pk=pk, business=request.user.business)
    form = StaffUpdateForm(request.POST or None, instance=member)
    if request.method == "POST" and form.is_valid():
        if member == request.user and (
            not form.cleaned_data["is_active"] or form.cleaned_data["role"] != User.Role.ADMIN
        ):
            messages.error(request, "You can't deactivate yourself or remove your own administrator role.")
        else:
            form.save()
            messages.success(request, f"{member.full_name}'s account has been updated.")
            return redirect("accounts:staff_list")
    return render(request, "accounts/staff_form.html", {"form": form, "title": f"Edit {member.full_name}", "member": member})
