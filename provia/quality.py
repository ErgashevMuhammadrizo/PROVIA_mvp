from collections import Counter

from .academic import cited_entries


def check_document(content):
    sources = content.get("sources", [])
    used = set()
    passages = Counter()
    missing = invalid = 0
    for entry in cited_entries(content):
        refs = entry["refs"]
        if not refs:
            missing += 1
        for ref in refs:
            if type(ref) is int and 1 <= ref <= len(sources):
                used.add(ref)
            else:
                invalid += 1
        if isinstance(entry.get("text"), str):
            normalized = " ".join(entry["text"].casefold().split())
            if normalized:
                passages[normalized] += 1
    return {
        "quality_repeated": sum(count - 1 for count in passages.values()),
        "quality_missing": missing,
        "quality_invalid": invalid,
        "quality_unused": len(sources) - len(used),
    }
