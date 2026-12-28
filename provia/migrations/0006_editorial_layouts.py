from django.db import migrations


class Migration(migrations.Migration):
    # Templates were removed in 0010, so there is nothing left to seed here.
    dependencies = [("provia", "0005_generation_cancelled")]
    operations = []
