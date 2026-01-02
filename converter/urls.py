from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('convert/', views.convert_view, name='convert'),
    path("download/<uuid:file_id>/", views.download_file, name="download_file"),
    path("status/<uuid:task_id>/", views.get_status, name="get_status"),
    path('playlist_extract/', views.playlist_extract, name='playlist_extract'),
]
