"""Read event start times as Europe/Berlin wall-clock times.

The site used TIME_ZONE = "UTC", so an editor who typed 20:00 stored the instant
20:00 UTC. This migration keeps that wall-clock time and stores it as Europe/Berlin
instead: 20:00 Berlin is 18:00 UTC in summer. Page revisions hold the same value,
so they are converted too.

Wall-clock times that do not exist in Berlin (spring gap) or occur twice (autumn
overlap) use the earlier offset. They are logged so they can be checked.
"""

import json
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from django.db import migrations
from django.utils.dateparse import parse_datetime

logger = logging.getLogger(__name__)

BERLIN = ZoneInfo("Europe/Berlin")


def utc_wall_clock_to_berlin(instant: datetime) -> tuple[datetime, str | None]:
    """Return the Berlin instant with the same wall-clock time as the UTC ``instant``.

    The second value describes a wall-clock time that is missing or ambiguous in Berlin.
    """
    wall = instant.astimezone(timezone.utc).replace(tzinfo=None)
    earlier = wall.replace(tzinfo=BERLIN, fold=0)
    later = wall.replace(tzinfo=BERLIN, fold=1)
    if earlier.astimezone(timezone.utc).astimezone(BERLIN).replace(tzinfo=None) != wall:
        return earlier, "does not exist in Europe/Berlin"
    if earlier.utcoffset() != later.utcoffset():
        return earlier, "occurs twice in Europe/Berlin"
    return earlier, None


def berlin_wall_clock_to_utc(instant: datetime) -> tuple[datetime, str | None]:
    """Reverse of ``utc_wall_clock_to_berlin``: keep the Berlin wall-clock as UTC."""
    wall = instant.astimezone(BERLIN).replace(tzinfo=None)
    return wall.replace(tzinfo=timezone.utc), None


def _as_aware_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _convert_start_times(apps, db, convert):
    SingleEvent = apps.get_model("home", "SingleEvent")
    for pk, start_time in SingleEvent.objects.using(db).values_list("pk", "start_time"):
        new_start, problem = convert(_as_aware_utc(start_time))
        if problem:
            logger.warning(
                "SingleEvent %s start time %s %s; stored as %s",
                pk,
                start_time.isoformat(),
                problem,
                new_start.isoformat(),
            )
        SingleEvent.objects.using(db).filter(pk=pk).update(start_time=new_start)


def _convert_revisions(apps, db, convert):
    Revision = apps.get_model("wagtailcore", "Revision")
    revisions = Revision.objects.using(db).filter(content_type__app_label="home", content_type__model="singleevent")
    for revision in revisions.only("pk", "content").iterator():
        content = revision.content
        value = content.get("start_time")
        if not value:
            continue
        instant = parse_datetime(value)
        if instant is None:
            logger.warning("Revision %s has an unreadable start_time %r", revision.pk, value)
            continue
        new_start, _ = convert(_as_aware_utc(instant))
        content["start_time"] = new_start.isoformat()
        Revision.objects.using(db).filter(pk=revision.pk).update(content=content)


def _forwards(apps, schema_editor):
    db = schema_editor.connection.alias
    _convert_start_times(apps, db, utc_wall_clock_to_berlin)
    _convert_revisions(apps, db, utc_wall_clock_to_berlin)


def _backwards(apps, schema_editor):
    db = schema_editor.connection.alias
    _convert_start_times(apps, db, berlin_wall_clock_to_utc)
    _convert_revisions(apps, db, berlin_wall_clock_to_utc)


class Migration(migrations.Migration):
    dependencies = [
        ("home", "0026_alter_eventpage_sidebar_icon_and_more"),
        ("wagtailcore", "0098_apitoken"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [
        migrations.RunPython(_forwards, _backwards),
    ]
