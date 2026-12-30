"""The staff site at /admin: topics, badges, moderators, and a view of everything else."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import Answer, AnswerFeedback, AnswerRequest, Category, Notification, Question, Reply, Report, Tag, User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    ordering = ["-created_at"]
    list_display = [
        "email",
        "name",
        "verification_type",
        "verification_label",
        "is_moderator",
        "is_active",
        "created_at",
    ]
    list_filter = ["verification_type", "is_moderator", "is_staff", "is_active"]
    search_fields = ["email", "name"]
    readonly_fields = ["created_at", "last_login", "google_sub"]
    fieldsets = [
        (None, {"fields": ["email", "password"]}),
        ("Profile", {"fields": ["name", "bio", "website", "photo"]}),
        ("Badge", {"fields": ["verification_type", "verification_label"]}),
        ("Rights", {"fields": ["is_moderator", "is_staff", "is_superuser", "is_active"]}),
        ("Other", {"fields": ["google_sub", "created_at", "last_login"]}),
    ]
    add_fieldsets = [(None, {"classes": ["wide"], "fields": ["email", "name", "password1", "password2"]})]


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "name_rw", "name_fr", "position"]
    list_editable = ["name_rw", "name_fr", "position"]
    exclude = ["followers"]


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ["title", "author", "category", "language", "hidden", "created_at"]
    list_filter = ["hidden", "language", "category"]
    search_fields = ["title", "body"]
    raw_id_fields = ["author", "accepted_answer", "duplicate_of"]
    exclude = ["followers", "me_too"]


@admin.register(Answer)
class AnswerAdmin(admin.ModelAdmin):
    list_display = ["__str__", "author", "district", "hidden", "created_at"]
    list_filter = ["hidden", "district"]
    search_fields = ["body"]
    raw_id_fields = ["author", "question"]


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ["reason", "target_type", "reporter", "resolved_action", "created_at"]
    list_filter = ["resolved_action", "reason"]
    raw_id_fields = ["question", "answer", "reporter", "resolved_by"]


admin.site.register([Tag, Reply, Notification, AnswerFeedback, AnswerRequest])
admin.site.site_header = "Baza Rwanda"
admin.site.site_title = "Baza Rwanda"
