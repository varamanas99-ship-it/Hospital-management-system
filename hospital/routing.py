from django.urls import path

from .consumers import AdminPatientChatConsumer, PatientDoctorChatConsumer


websocket_urlpatterns = [
    path('ws/chat/<int:conversation_id>/', PatientDoctorChatConsumer.as_asgi()),
    path('ws/admin-chat/<int:conversation_id>/', AdminPatientChatConsumer.as_asgi()),
]
