from .models import Plan


def seed(plan_model=Plan):
    for code, price, quota, access in (("free", 0, 1, 0), ("pro", 59000, 5, 1), ("vip", 119000, 15, 2)):
        label = "Free" if code == "free" else code.upper()
        plan_model.objects.get_or_create(code=code, defaults={
            "name_uz": label, "name_ru": label, "name_en": label, "price": price,
            "quota": quota, "access": access, "days": 30,
        })
