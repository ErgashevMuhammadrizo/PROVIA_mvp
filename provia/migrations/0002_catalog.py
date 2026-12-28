from django.db import migrations

from provia.catalog import seed


def initial_catalog(apps, schema_editor):
    seed(apps.get_model("provia", "Plan"))
    apps.get_model("provia", "SiteConfig").objects.get_or_create(pk=1)


class Migration(migrations.Migration):
    dependencies = [("provia", "0001_initial")]
    operations = [migrations.RunPython(initial_catalog, migrations.RunPython.noop)]
