from django.contrib import admin
from django.urls import path, re_path
from django.conf import settings
from django.http import FileResponse, Http404
from django.views.static import serve

from studio import views


def spa(_request):
    index = settings.FRONTEND_DIST / "index.html"
    if not index.exists():
        raise Http404("frontend build missing")
    return FileResponse(index.open("rb"), content_type="text/html")


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health", views.health),
    path("api/auth/csrf", views.csrf),
    path("api/auth/personas", views.personas),
    path("api/auth/login", views.login_view),
    path("api/auth/logout", views.logout_view),
    path("api/auth/me", views.me),
    path("api/inbox", views.inbox),
    path("api/decisions", views.decisions),
    path("api/decisions/<str:code>", views.decision_detail),
    path("api/decisions/<str:code>/compare", views.decision_compare),
    path("api/decisions/<str:code>/record", views.decision_record),
    path("api/decisions/<str:code>/revise", views.decision_revise),
    path("api/decisions/<str:code>/follow-up", views.decision_follow_up),
    path("api/decisions/<str:code>/export", views.decision_export),
    path("api/works", views.works),
    path("api/works/<str:code>", views.work_detail),
    path("api/works/<str:code>/run", views.work_run),
    path("api/works/<str:code>/evaluate", views.work_evaluate),
    path("api/capabilities", views.capabilities),
    path("api/capabilities/<str:code>/confirm", views.capability_confirm),
    path("api/sites", views.sites),
    path("api/sites/<str:code>", views.site_detail),
    path("api/sites/<str:code>/observe", views.site_observe),
    path("api/sites/<str:code>/revoke", views.site_revoke),
    path("api/search", views.search),
    path("api/audit", views.audit_list),
    path("api/queue", views.queue_preview),
    path("api/forbidden/<str:action>", views.forbidden),
    path("api/decisions/<str:code>/import", views.decision_import),
    path("api/decisions/<str:code>/economics", views.decision_economics),
    path("api/decisions/<str:code>/investigate", views.decision_investigate),
    path("api/tools", views.tools),
    path("api/g1", views.g1),
    path("api/connectors", views.connectors),
    path("api/connectors/<str:code>/read", views.connector_read),
    path("api/outbox", views.outbox),
    path("api/backups", views.backups),
    path("api/backups/<str:code>/restore", views.backup_restore),
    path("api/observations", views.observations_as_of),
    path("api/drills", views.independence_drill),
]

if settings.FRONTEND_DIST.exists():
    urlpatterns += [
        re_path(r"^assets/(?P<path>.*)$", serve, {"document_root": settings.FRONTEND_DIST / "assets"}),
        re_path(r"^favicon.svg$", serve, {"document_root": settings.FRONTEND_DIST, "path": "favicon.svg"}),
        re_path(r"^(?!api/|admin/).*$", spa),
    ]
