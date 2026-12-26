from django.contrib.auth.views import LogoutView
from django.urls import path

from kudos import views

urlpatterns = [
    path("login", views.Login.as_view(template_name="login.html")),
    path("logout", LogoutView.as_view()),
]

urlpatterns += [
    path("", views.dashboard),
    path("api/moderation/<int:pk>", views.api, {"resource": "moderation"}),
    *[
        path("api/" + name, views.api, {"resource": name})
        for name in ("colleagues", "kudos", "moderation")
    ],
]
