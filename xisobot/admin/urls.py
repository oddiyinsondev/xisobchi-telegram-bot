from django.contrib.auth.views import LogoutView
from django.urls import path

from . import subscription, views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("login/", views.Login.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("setup/", views.setup, name="setup"),
    path("subscribers/", views.subscribers, name="subscribers"),
    path("subscribers/<int:pk>/", views.person, name="person"),
    path("payments/", subscription.payments, name="payments"),
    path("broadcasts/", views.broadcasts, name="broadcasts"),
    path("broadcasts/new/", views.edit, name="broadcast_new"),
    path("broadcasts/<int:pk>/", views.broadcast, name="broadcast"),
    path("broadcasts/<int:pk>/edit/", views.edit, name="broadcast_edit"),
    path("broadcasts/<int:pk>/progress/", views.progress, name="broadcast_progress"),
    path("broadcasts/<int:pk>/photo/", views.photo, name="broadcast_photo"),
    path("broadcasts/<int:pk>/<str:action>/", views.act, name="broadcast_act"),
]
