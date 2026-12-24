from django.contrib import admin
from django.contrib.admin.utils import (
    display_for_field,
    label_for_field,
    lookup_field,
)
from django.db.models import Field
from django.utils import timezone
from django.utils.html import strip_tags

from apps.administration.models import ReportExport
from apps.administration.services import export_queryset_csv, log_action


def _cell(model_admin, name):
    """A function that reads one column of the list for one record."""

    def read(record):
        field, _, value = lookup_field(name, record, model_admin)
        if isinstance(field, Field) and field.choices:
            return display_for_field(value, field, "")
        if isinstance(value, bool):
            return "Yes" if value else "No"
        # Numbers and dates stay what they are, so a spreadsheet can count with them.
        return strip_tags(value) if isinstance(value, str) else value

    return read


@admin.action(description="Export the chosen rows as CSV", permissions=["view"])
def export_csv(model_admin, request, queryset):
    """The columns that the list shows, no hidden fields. Each export is in the log."""
    model = model_admin.model
    columns = [
        (label_for_field(name, model, model_admin), _cell(model_admin, name))
        for name in model_admin.get_list_display(request)
        if name != "action_checkbox"
    ]
    table = str(model._meta.verbose_name_plural)
    count = queryset.count()
    export = ReportExport.objects.create(
        requested_by=request.user, report_type=model._meta.label[:40], params={}
    )
    changes = {"table": table, "rows": count}
    log_action("EXPORT", "ReportExport", export.pk, changes)
    name = f"gainzfit-{table.replace(' ', '-')}-{timezone.localdate():%Y-%m-%d}.csv"
    return export_queryset_csv(queryset, columns, name)
