from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.utils.functional import lazy
from django.utils.translation import get_language
from django import forms

from .i18n import tr
from .models import Notice, Plan, SiteConfig, Subscription, Thesis, Ticket, User

def has_provia_admin_access(request):
    return request.user.is_active and request.user.is_staff and request.user.is_superuser


admin.site.has_permission = has_provia_admin_access
admin.site.site_header = "PROVIA"
admin.site.site_title = "PROVIA"
admin.site.index_title = "PROVIA · Studio Control"
admin.site.site_url = "/control/"


@admin.register(User)
class Accounts(UserAdmin):
    list_display = ("username", "first_name", "last_name", "phone", "is_active", "is_staff", "demo")
    list_filter = (*UserAdmin.list_filter, "demo", "lang")
    search_fields = (*UserAdmin.search_fields, "phone", "telegram_id")
    fieldsets = (*UserAdmin.fieldsets, ("PROVIA", {"fields": ("phone", "telegram_id", "lang", "demo", "role", "institution",
        "field_of_study", "academic_level", "course", "group", "subject_expertise", "department", "position")}))
    readonly_fields = ("phone", "telegram_id", "demo")

    def has_delete_permission(self, request, obj=None):
        return False


class PlanForm(forms.ModelForm):
    def clean(self):
        data = super().clean()
        if self.instance.pk and self.instance.code == "free" and data.get("code") != "free":
            self.add_error("code", tr("admin_free_code", get_language()))
        if data.get("code") and data.get("price") is not None and (data["code"] == "free") != (data["price"] == 0):
            self.add_error("price", tr("admin_free_price", get_language()))
        return data


@admin.register(Plan)
class Plans(admin.ModelAdmin):
    form = PlanForm
    list_display = ("name_uz", "code", "price", "quota", "days", "active")
    list_filter = ("active",)
    search_fields = ("code", "name_uz", "name_ru", "name_en")
    actions = None

    def has_delete_permission(self, request, obj=None):
        return (not obj or obj.code != "free") and super().has_delete_permission(request, obj)


@admin.register(SiteConfig)
class Settings(admin.ModelAdmin):
    list_display = ("__str__", "provider", "signup_enabled", "generation_enabled", "sales_enabled")

    def has_add_permission(self, request):
        return not SiteConfig.objects.exists() and super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Thesis)
class Works(admin.ModelAdmin):
    list_display = ("topic", "user", "language", "local_status", "stage", "error", "archived", "created")
    list_filter = ("status", "language", "archived")
    search_fields = ("topic", "user__username", "user__phone")
    readonly_fields = tuple(f.name for f in Thesis._meta.fields if f.name != "archived")

    @admin.display(ordering="status", description=lazy(lambda: tr("status", get_language()), str)())
    def local_status(self, obj):
        return tr(obj.status, get_language())

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Ticket)
class Support(admin.ModelAdmin):
    list_display = ("subject", "user", "created")
    search_fields = ("subject", "body", "user__username")
    readonly_fields = ("user", "subject", "body", "created")

    def has_add_permission(self, request):
        return False


class ReadOnly(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Subscription)
class Subscriptions(ReadOnly):
    list_display = ("user", "order", "starts", "ends")
    search_fields = ("user__username", "user__phone")


@admin.register(Notice)
class Notices(ReadOnly):
    list_display = ("chat", "method", "attempts", "due", "sent")
    exclude = ("data",)
