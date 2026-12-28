from django import forms
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.db import IntegrityError, transaction

from .i18n import tr
from .models import User
from .roles import read_profile


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "username")
        widgets = {
            "first_name": forms.TextInput(attrs={"autocomplete": "given-name"}),
            "last_name": forms.TextInput(attrs={"autocomplete": "family-name"}),
            "username": forms.TextInput(attrs={"autocomplete": "username", "autocapitalize": "none"}),
        }

    def __init__(self, *args, language, **kwargs):
        super().__init__(*args, **kwargs)
        self.language = language
        for name, label in (("first_name", "first"), ("last_name", "last"), ("username", "username")):
            self.fields[name].label = tr(label, language)
            self.fields[name].help_text = ""
        self.fields["username"].error_messages["unique"] = tr("username_taken", language)
        self.extra = {}

    def clean(self):
        data = super().clean()
        if "role" in self.data:
            values = self.data.copy()
            if self.instance.institution:  # The panel cannot be switched once the profile is filled in.
                values["role"] = self.instance.role
            self.extra, complete = read_profile(values)
            if not complete:
                raise forms.ValidationError(tr("profile_incomplete", self.language))
        return data


def password_form(user, data, language, profile=None):
    form_class = PasswordChangeForm if user.has_usable_password() else SetPasswordForm
    if profile is not None and profile.is_valid():
        user = profile.instance
    form = form_class(user, data=data, use_required_attribute=not user.has_usable_password())
    for field, key in (("old_password", "current_password"), ("new_password1", "new_password"),
                       ("new_password2", "confirm_password")):
        if field in form.fields:
            form.fields[field].label = tr(key, language)
    return form


def save_profile(profile, credentials):
    try:
        with transaction.atomic():
            user = profile.instance
            if credentials is not None:
                current = User.objects.select_for_update().get(pk=user.pk)
                if current.password != user.password:
                    credentials.add_error(None, tr("password_changed_elsewhere", profile.language))
                    return None
                credentials.save(commit=False)
                user.save(update_fields=[*profile.Meta.fields, "password"])
            else:
                user.save(update_fields=profile.Meta.fields)
            if profile.extra:
                for name, value in profile.extra.items():
                    setattr(user, name, value)
                user.save(update_fields=list(profile.extra))
    except IntegrityError:
        profile.add_error("username", profile.fields["username"].error_messages["unique"])
        return None
    return user
