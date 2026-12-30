from django.db import migrations

TOP_LEVEL_PAGES = (
    ("Archiv", "archiv"),
    ("Mülleimer", "mülleimer"),
)


def create_top_level_pages(apps, schema_editor):
    # Treebeard's tree methods are not available on historical models, so the real Page class is used.
    from wagtail.models import Page

    root = Page.get_first_root_node()
    for title, slug in TOP_LEVEL_PAGES:
        if root.get_children().filter(slug=slug).exists():
            continue
        # Take the root's locale: Locale.get_default() depends on the language setting, not on the tree.
        root.add_child(instance=Page(title=title, slug=slug, locale=root.locale))


class Migration(migrations.Migration):
    dependencies = [
        ("home", "0027_singleevent_duration_minutes"),
        ("wagtailcore", "0098_apitoken"),
        # Page.save() updates the search index, so its tables must exist first.
        ("wagtailsearch", "0010_add_text_fields"),
    ]

    operations = [
        # Reversing keeps the pages: they may already contain archived or deleted events.
        migrations.RunPython(create_top_level_pages, migrations.RunPython.noop),
    ]
