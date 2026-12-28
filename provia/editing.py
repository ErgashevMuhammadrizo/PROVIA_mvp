from copy import deepcopy

from django import forms
from django.db import transaction

from .academic import ESSAYS, SOURCE_MARK
from .i18n import tr
from .models import ProjectVersion, Thesis


EDITABLE_KINDS = {*ESSAYS, Thesis.Kind.PRESENTATION}


def editable_blocks(work):
    content = work.content
    if work.kind == Thesis.Kind.PRESENTATION:
        return [
            (slide["title"], slide["bullets"], 62, 128)
            for slide in content["slides"]
        ]
    sections = [(section["title"], section["paragraphs"], 110, 2400) for section in content["sections"]]
    return [
        (tr("introduction", work.language), content["introduction"], 0, 2400),
        *sections,
        (tr("conclusion", work.language), content["conclusion"], 0, 2400),
    ]


class BlockForm(forms.Form):
    revision = forms.CharField(widget=forms.HiddenInput, max_length=40)

    def __init__(self, *args, block, language, **kwargs):
        super().__init__(*args, **kwargs)
        self.language = language
        title, entries, title_limit, text_limit = block
        if title_limit:
            self.fields["title"] = forms.CharField(
                label=tr("edit_block_title", language), max_length=title_limit, initial=title,
            )
        for index, entry in enumerate(entries):
            refs = " ".join(f"[{ref}]" for ref in entry["refs"])
            self.fields[f"entry_{index}"] = forms.CharField(
                label=f'{tr("edit_text", language)} {index + 1} {refs}',
                max_length=text_limit, initial=entry["text"],
                widget=forms.Textarea(attrs={"rows": 3}),
            )

    def clean(self):
        data = super().clean()
        for key, text in data.items():
            if key != "revision" and SOURCE_MARK.search(text):
                self.add_error(key, tr("edit_reference_error", self.language))
        return data


@transaction.atomic
def save_block(work, index, data):
    locked = Thesis.objects.select_for_update().get(pk=work.pk, user=work.user, status=Thesis.State.READY)
    if data["revision"] != locked.changed.isoformat():
        return False
    previous = deepcopy(locked.content)
    _, entries, title_limit, _ = editable_blocks(locked)[index]
    if title_limit:
        if locked.kind == Thesis.Kind.PRESENTATION:
            target = locked.content["slides"][index]
        else:
            target = locked.content["sections"][index - 1]
        target["title"] = data["title"]
    for offset, entry in enumerate(entries):
        entry["text"] = data[f"entry_{offset}"]
    if locked.content != previous:
        ProjectVersion.objects.create(project=locked, content=previous)
        locked.save(update_fields=["content", "changed"])
    return True


@transaction.atomic
def restore_version(work, version_id, revision):
    locked = Thesis.objects.select_for_update().get(pk=work.pk, user=work.user, status=Thesis.State.READY)
    version = locked.versions.filter(pk=version_id).first()
    if version is None:
        return None
    if revision != locked.changed.isoformat():
        return False
    if locked.content != version.content:
        ProjectVersion.objects.create(project=locked, content=locked.content)
        locked.content = version.content
        locked.save(update_fields=["content", "changed"])
    return True
