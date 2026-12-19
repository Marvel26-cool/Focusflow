"""
URL configuration for screentime_project project.
"""
from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.http import HttpResponse
from django.views.static import serve


def service_worker(request):
    worker_path = settings.BASE_DIR / "static" / "pwa" / "service-worker.js"
    response = HttpResponse(
        worker_path.read_text(encoding="utf-8"),
        content_type="application/javascript"
    )
    response["Service-Worker-Allowed"] = "/"
    return response


urlpatterns = [
    path("service-worker.js", service_worker),
    path('django-admin/', admin.site.urls),
    path('accounts/', include('django.contrib.auth.urls')),
    path('', include('tracker.urls')),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

# Serve /media/ even when DEBUG=False (Render runs with DEBUG=False).
urlpatterns += [
    re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
]
