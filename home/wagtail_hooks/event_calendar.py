from django.urls import path, reverse
from wagtail import hooks
from wagtail.admin.menu import MenuItem

from home.event_calendar import event_calendar, event_calendar_action, event_calendar_events


@hooks.register("register_admin_urls")
def register_event_calendar_urls():
    return [
        path("kalender/", event_calendar, name="event_calendar"),
        path("kalender/termine/", event_calendar_events, name="event_calendar_events"),
        path("kalender/termine/<int:pk>/<str:action>/", event_calendar_action, name="event_calendar_action"),
    ]


@hooks.register("register_admin_menu_item")
def register_event_calendar_menu_item():
    return MenuItem("Kalender", reverse("event_calendar"), icon_name="date", order=250)
