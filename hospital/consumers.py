from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.db.models import Q
from django.utils import timezone

from .models import (
    AdminPatientChatMessage,
    AdminPatientConversation,
    ChatMessage,
    PatientDoctorConversation,
    User,
)


class PatientDoctorChatConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope['user']
        if not user.is_authenticated or user.role not in (User.ROLE_PATIENT, User.ROLE_DOCTOR):
            await self.close(code=4401)
            return

        self.conversation_id = self.scope['url_route']['kwargs']['conversation_id']
        if not await self.can_access_conversation(user.pk):
            await self.close(code=4403)
            return

        self.group_name = f'patient_doctor_chat_{self.conversation_id}'
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        if hasattr(self, 'group_name'):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def receive_json(self, content, **kwargs):
        if not isinstance(content, dict):
            await self.send_json({'type': 'error', 'message': 'Invalid message format.'})
            return

        text = content.get('message')
        if not isinstance(text, str) or not text.strip():
            await self.send_json({'type': 'error', 'message': 'Message cannot be empty.'})
            return
        if len(text) > 2000:
            await self.send_json({'type': 'error', 'message': 'Message cannot exceed 2000 characters.'})
            return

        message = await self.save_message(text.strip(), self.scope['user'].pk)
        await self.channel_layer.group_send(
            self.group_name,
            {'type': 'chat_message', 'message': message},
        )

    async def chat_message(self, event):
        await self.send_json(event['message'])

    @database_sync_to_async
    def can_access_conversation(self, user_id):
        return PatientDoctorConversation.objects.filter(pk=self.conversation_id).filter(
            Q(patient__user_id=user_id) | Q(doctor__user_id=user_id)
        ).exists()

    @database_sync_to_async
    def save_message(self, text, user_id):
        message = ChatMessage.objects.create(
            conversation_id=self.conversation_id,
            sender_id=user_id,
            content=text,
        )
        PatientDoctorConversation.objects.filter(pk=self.conversation_id).update(
            updated_at=timezone.now(),
        )
        sender = User.objects.get(pk=user_id)
        return {
            'type': 'message',
            'id': message.pk,
            'sender_id': user_id,
            'sender_name': sender.get_display_name(),
            'content': message.content,
            'created_at': timezone.localtime(message.created_at).isoformat(),
        }


class AdminPatientChatConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope['user']
        if not user.is_authenticated or user.role not in (User.ROLE_PATIENT, User.ROLE_ADMIN):
            await self.close(code=4401)
            return

        self.conversation_id = self.scope['url_route']['kwargs']['conversation_id']
        if not await self.can_access_conversation(user.pk):
            await self.close(code=4403)
            return

        self.group_name = f'admin_patient_chat_{self.conversation_id}'
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        if hasattr(self, 'group_name'):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def receive_json(self, content, **kwargs):
        if not isinstance(content, dict):
            await self.send_json({'type': 'error', 'message': 'Invalid message format.'})
            return

        text = content.get('message')
        if not isinstance(text, str) or not text.strip():
            await self.send_json({'type': 'error', 'message': 'Message cannot be empty.'})
            return
        if len(text) > 2000:
            await self.send_json({'type': 'error', 'message': 'Message cannot exceed 2000 characters.'})
            return

        message = await self.save_message(text.strip(), self.scope['user'].pk)
        await self.channel_layer.group_send(
            self.group_name,
            {'type': 'chat_message', 'message': message},
        )

    async def chat_message(self, event):
        await self.send_json(event['message'])

    @database_sync_to_async
    def can_access_conversation(self, user_id):
        return AdminPatientConversation.objects.filter(pk=self.conversation_id).filter(
            Q(patient__user_id=user_id) | Q(admin_id=user_id)
        ).exists()

    @database_sync_to_async
    def save_message(self, text, user_id):
        message = AdminPatientChatMessage.objects.create(
            conversation_id=self.conversation_id,
            sender_id=user_id,
            content=text,
        )
        AdminPatientConversation.objects.filter(pk=self.conversation_id).update(
            updated_at=timezone.now(),
        )
        sender = User.objects.get(pk=user_id)
        return {
            'type': 'message',
            'id': message.pk,
            'sender_id': user_id,
            'sender_name': sender.get_display_name(),
            'content': message.content,
            'created_at': timezone.localtime(message.created_at).isoformat(),
        }
