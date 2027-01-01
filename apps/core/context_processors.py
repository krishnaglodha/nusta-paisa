from apps.accounts.permissions import PERMISSIONS
from apps.core.models import CompanySettings


def company_context(request):
    try:
        company = CompanySettings.load()
    except Exception:
        company = None

    perms = {}
    if getattr(request, "user", None) and request.user.is_authenticated:
        user = request.user
        for key, allowed in PERMISSIONS.items():
            # Django templates use dot-friendly dict keys without dots via underscore
            perms[key.replace(".", "_")] = user.is_superuser or user.role in allowed

    return {
        "company_settings": company,
        "perms_map": perms,
    }
