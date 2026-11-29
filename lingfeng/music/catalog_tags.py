"""Project annotations for factory catalog entries with stable identifiers."""
import re


def unique_tags(labels):
    tags = {}
    for label in labels:
        label = label.strip()
        if label:
            tags.setdefault(label.casefold(), label)
    return list(tags.values())


def parse_tags(text):
    return unique_tags(re.split('[,，;；]', text))


def set_catalog_tags(project, catalog, key, labels):
    tags = unique_tags(labels)
    if tags:
        project.catalog_tags.setdefault(catalog, {})[key] = tags
    elif catalog in project.catalog_tags:
        rows = project.catalog_tags[catalog]
        rows.pop(key, None)
        if not rows:
            del project.catalog_tags[catalog]


def validate_catalog_tags(catalogs):
    if isinstance(catalogs, dict):
        valid = all(catalog in ('chords','rhythms','drums') and isinstance(rows, dict)
                    and all(isinstance(key, str) and key and isinstance(tags, list)
                            and all(isinstance(tag, str) and tag.strip() for tag in tags)
                            for key, tags in rows.items())
                    for catalog, rows in catalogs.items())
        if valid:
            return
    raise ValueError('工程目录标签无效。')
