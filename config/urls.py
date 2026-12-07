from django.contrib import admin
from django.urls import include, path, re_path

from baza import pages

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("baza.api.urls")),
    # Pages for link previews and search engines (baza/pages.py).
    path("questions/<int:question_id>", pages.question_page),
    path("questions/<int:question_id>/<slug:slug>", pages.question_page),
    # Any other address under /questions (such as /questions/ask) is the app itself, in
    # case the site's host sends those here too.
    re_path(r"^questions(?:/.*)?$", pages.app_page),
    path("sitemap.xml", pages.sitemap),
    path("robots.txt", pages.robots),
]
