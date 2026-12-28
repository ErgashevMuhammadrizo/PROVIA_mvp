"""Student and teacher panels: available work types and profile fields."""
ROLES = ("student", "teacher")
ORDER = {
    "student": ("presentation", "report", "independent", "quiz", "crossword"),
    "teacher": ("presentation", "quiz", "crossword", "report", "independent"),
}
# name: (maximum length, required)
FIELDS = {
    "student": {"institution": (200, True), "field_of_study": (150, True), "academic_level": (50, True),
                "course": (20, True), "group": (40, False)},
    "teacher": {"institution": (200, True), "subject_expertise": (150, True), "department": (150, False),
                "position": (100, False)},
}
LEVELS = ("school", "college", "bachelor", "master", "phd")


def is_teacher(user):
    return getattr(user, "role", "") == "teacher"


def work_types_for(user):
    from .academic import WORK_TYPES

    role = "teacher" if is_teacher(user) else "student"
    return {kind: WORK_TYPES[kind] for kind in ORDER[role]}


def read_profile(data):
    """Return (values, is_complete) for a submitted registration or profile form."""
    role = data.get("role", "").strip()
    if role not in ROLES:
        return {}, False
    values, complete = {"role": role}, True
    for name, (length, required) in FIELDS[role].items():
        value = data.get(name, "").strip()[:length]
        if name == "academic_level" and value not in LEVELS:
            value = ""
        complete = complete and bool(value or not required)
        values[name] = value
    for other in ROLES:  # Clear the other role's fields.
        for name in FIELDS[other]:
            values.setdefault(name, "")
    return values, complete


def audience(user):
    """Short context for the model so the text suits its author."""
    if is_teacher(user):
        return (f"Prepared by a teacher of {user.subject_expertise or 'this subject'} for classroom use. "
                "Explain clearly, at a level suited to their students.")
    parts = [user.field_of_study, user.academic_level, f"year {user.course}" if user.course else ""]
    detail = ", ".join(part for part in parts if part)
    return f"Prepared by a student ({detail}) as their own coursework." if detail else "Prepared by a student."
