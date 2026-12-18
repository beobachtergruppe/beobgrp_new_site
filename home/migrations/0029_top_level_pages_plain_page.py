from django.db import migrations

TOP_LEVEL_SLUGS = ("archiv", "mülleimer")


def convert_top_level_homepages_to_pages(apps, schema_editor):
    """Make the Archiv and Mülleimer pages plain pages so that events can be moved under them.

    The pages were created as HomePage, whose subpage_types do not allow events, so Wagtail
    refuses every move into them, even for superusers. Their IDs, children, and revisions are kept.
    """
    db = schema_editor.connection.alias
    Page = apps.get_model("wagtailcore", "Page")
    Site = apps.get_model("wagtailcore", "Site")
    Revision = apps.get_model("wagtailcore", "Revision")
    ContentType = apps.get_model("contenttypes", "ContentType")

    homepage_type = ContentType.objects.using(db).filter(app_label="home", model="homepage").first()
    if homepage_type is None:
        return
    pages = Page.objects.using(db).filter(
        depth=2,
        slug__in=TOP_LEVEL_SLUGS,
        content_type=homepage_type,
    )
    # A site root must stay a HomePage, so it is never converted.
    site_root_ids = Site.objects.using(db).values_list("root_page_id", flat=True)
    page_ids = list(pages.exclude(pk__in=site_root_ids).values_list("pk", flat=True))
    if not page_ids:
        return

    page_type, _ = ContentType.objects.using(db).get_or_create(app_label="wagtailcore", model="page")
    placeholders = ", ".join(["%s"] * len(page_ids))
    schema_editor.execute(f"DELETE FROM home_homepage WHERE page_ptr_id IN ({placeholders})", page_ids)
    Page.objects.using(db).filter(pk__in=page_ids).update(content_type=page_type)
    Revision.objects.using(db).filter(
        content_type=homepage_type,
        object_id__in=[str(pk) for pk in page_ids],
    ).update(content_type=page_type)


class Migration(migrations.Migration):

    dependencies = [
        ("home", "0028_top_level_archive_and_trash"),
        ("wagtailcore", "0098_apitoken"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [
        migrations.RunPython(convert_top_level_homepages_to_pages, migrations.RunPython.noop),
    ]
