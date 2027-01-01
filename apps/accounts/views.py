from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import LoginView, LogoutView
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from .forms import (
    APITokenForm,
    ProfileForm,
    StyledAuthenticationForm,
    StyledPasswordChangeForm,
    StyledSetPasswordForm,
    UserCreateForm,
    UserUpdateForm,
)
from .models import APIToken, User
from .permissions import has_permission, permission_required


class CustomLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = StyledAuthenticationForm
    redirect_authenticated_user = True


class CustomLogoutView(LogoutView):
    next_page = reverse_lazy("accounts:login")


@login_required
def profile_view(request):
    profile_form = ProfileForm(instance=request.user)
    pw_form = StyledPasswordChangeForm(request.user)
    if request.method == "POST":
        if "update_profile" in request.POST:
            profile_form = ProfileForm(request.POST, instance=request.user)
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, "Profile updated.")
                return redirect("accounts:profile")
        elif "change_password" in request.POST:
            pw_form = StyledPasswordChangeForm(request.user, request.POST)
            if pw_form.is_valid():
                user = pw_form.save()
                update_session_auth_hash(request, user)
                messages.success(request, "Password changed successfully.")
                return redirect("accounts:profile")
    return render(
        request,
        "accounts/profile.html",
        {"profile_form": profile_form, "pw_form": pw_form},
    )


@permission_required("users.manage")
def user_list_view(request):
    users = User.objects.all().order_by("role", "username")
    return render(request, "accounts/user_list.html", {"users": users})


def _build_invite_url(request, user: User) -> str:
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    return request.build_absolute_uri(reverse("accounts:set_password_invite", args=[uidb64, token]))


def _queue_invite_email(request, user: User) -> str:
    from apps.notifications.tasks import send_user_invite_email_task

    invite_url = _build_invite_url(request, user)
    send_user_invite_email_task.delay(
        user_id=user.pk,
        invite_url=invite_url,
        invited_by_id=request.user.pk,
    )
    return invite_url


@permission_required("users.manage")
def user_create_view(request):
    form = UserCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        invite_url = _queue_invite_email(request, user)
        messages.success(
            request,
            f"User '{user.username}' created and invite email queued to {user.email}. Invite link: {invite_url}",
        )
        return redirect("accounts:user_list")
    return render(
        request,
        "accounts/user_form.html",
        {
            "form": form,
            "title": "Invite New User",
            "is_invite": True,
        },
    )


@permission_required("users.manage")
def user_resend_invite_view(request, pk):
    user_obj = get_object_or_404(User, pk=pk)
    if request.method == "POST":
        if not user_obj.email:
            messages.error(request, f"User '{user_obj.username}' has no email address.")
        else:
            invite_url = _queue_invite_email(request, user_obj)
            messages.success(
                request,
                f"Invite link re-sent to {user_obj.email}. Invite link: {invite_url}",
            )
    return redirect("accounts:user_list")


def set_password_invite_view(request, uidb64: str, token: str):
    """Public signed link where an invited user sets their password."""
    user_obj = None
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user_obj = User.objects.filter(pk=uid, is_active=True).first()
    except Exception:
        user_obj = None

    valid_link = bool(user_obj and default_token_generator.check_token(user_obj, token))
    if not valid_link:
        return render(
            request,
            "accounts/set_password_invite.html",
            {"valid_link": False},
            status=400,
        )

    form = StyledSetPasswordForm(user_obj, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your password has been set. You can now sign in!")
        return redirect("accounts:login")

    return render(
        request,
        "accounts/set_password_invite.html",
        {"valid_link": True, "form": form, "invited_user": user_obj},
    )


@permission_required("users.manage")
def user_edit_view(request, pk):
    user_obj = get_object_or_404(User, pk=pk)
    form = UserUpdateForm(request.POST or None, instance=user_obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"User '{user_obj.username}' updated.")
        return redirect("accounts:user_list")
    return render(
        request,
        "accounts/user_form.html",
        {"form": form, "title": f"Edit User — {user_obj.username}", "user_obj": user_obj},
    )


@permission_required("users.manage")
def user_toggle_active_view(request, pk):
    user_obj = get_object_or_404(User, pk=pk)
    if request.method == "POST":
        if user_obj.pk == request.user.pk:
            messages.error(request, "You cannot deactivate your own account.")
            return redirect("accounts:user_list")
        user_obj.is_active = not user_obj.is_active
        user_obj.save(update_fields=["is_active"])
        state = "activated" if user_obj.is_active else "deactivated"
        messages.success(request, f"User '{user_obj.username}' {state}.")
    return redirect("accounts:user_list")


@permission_required("users.manage")
def user_delete_view(request, pk):
    user_obj = get_object_or_404(User, pk=pk)
    if request.method == "POST":
        if user_obj.pk == request.user.pk:
            messages.error(request, "You cannot delete your own account.")
            return redirect("accounts:user_list")
        username = user_obj.username
        try:
            user_obj.delete()
            messages.success(request, f"User '{username}' deleted.")
        except ProtectedError:
            if user_obj.is_active:
                user_obj.is_active = False
                user_obj.save(update_fields=["is_active"])
                messages.warning(
                    request,
                    f"User '{username}' has linked records (clients, invoices, or payments), so their account was deactivated instead.",
                )
            else:
                messages.warning(
                    request,
                    f"User '{username}' has linked records (clients, invoices, or payments), so they cannot be permanently deleted and remain inactive.",
                )
    return redirect("accounts:user_list")


@login_required
def token_list_view(request):
    can_manage_all = has_permission(request.user, "tokens.manage_all")
    tokens = APIToken.objects.select_related("user").all() if can_manage_all else request.user.api_tokens.all()
    form = APITokenForm()
    new_raw_token = None
    if request.method == "POST":
        form = APITokenForm(request.POST)
        if form.is_valid():
            _, new_raw_token = APIToken.generate(
                user=request.user,
                name=form.cleaned_data["name"],
                expires_at=form.cleaned_data.get("expires_at"),
            )
            messages.success(request, "MCP API token created. Copy it now — it will not be shown again.")
            form = APITokenForm()
            tokens = APIToken.objects.select_related("user").all() if can_manage_all else request.user.api_tokens.all()
    return render(
        request,
        "accounts/token_list.html",
        {
            "tokens": tokens,
            "form": form,
            "new_raw_token": new_raw_token,
            "can_manage_all": can_manage_all,
            "mcp_url": request.build_absolute_uri("/api/mcp"),
        },
    )


@login_required
def token_revoke_view(request, pk):
    if has_permission(request.user, "tokens.manage_all"):
        token = get_object_or_404(APIToken, pk=pk)
    else:
        token = get_object_or_404(APIToken, pk=pk, user=request.user)
    if request.method == "POST":
        token.is_active = False
        token.save(update_fields=["is_active"])
        messages.success(request, f"Token '{token.name}' revoked.")
    return redirect("accounts:token_list")
