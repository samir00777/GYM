from django.contrib.auth.mixins import AccessMixin
from django.core.exceptions import PermissionDenied


class RoleRequiredMixin(AccessMixin):
    """Lets in only logged-in users whose role is in allowed_roles."""

    allowed_roles = ()

    def dispatch(self, request, *args, **kwargs):
        if (
            not request.user.is_authenticated
            or request.user.role not in self.allowed_roles
        ):
            return self.handle_no_permission()
        return super().dispatch(request, *args, **kwargs)

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            raise PermissionDenied("Your account cannot open this page.")
        return super().handle_no_permission()


class MemberRequiredMixin(RoleRequiredMixin):
    allowed_roles = ("MEMBER",)


class TrainerRequiredMixin(RoleRequiredMixin):
    allowed_roles = ("TRAINER",)


class StaffRequiredMixin(RoleRequiredMixin):
    allowed_roles = ("FRONT_DESK", "BRANCH_MANAGER", "ADMIN")


class BranchScopedMixin:
    """Limits a staff list to the user's home branch. Admins see every branch."""

    branch_field = "branch"

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if user.role == "ADMIN":
            return queryset
        if user.home_branch_id is None:
            return queryset.none()
        return queryset.filter(**{self.branch_field: user.home_branch_id})


class HTMXTemplateMixin:
    """Returns partial_template_name for HTMX requests, the full page otherwise."""

    partial_template_name = None

    def get_template_names(self):
        if self.partial_template_name and self.request.headers.get("HX-Request"):
            return [self.partial_template_name]
        return super().get_template_names()
