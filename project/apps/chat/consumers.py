import json
from channels.generic.websocket import AsyncWebsocketConsumer

class ChatConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.session_id = self.scope['url_route']['kwargs']['session_id']
        self.room_group_name = f'chat_{self.session_id}'

        # Join room group (room based on session_id)
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )

        await self.accept()

    async def disconnect(self, close_code):
        # Leave room group
        await self.channel_layer.group_discard(
            self.room_group_name,
            self.channel_name
        )

    # Receive message from WebSocket (sent by browser client)
    async def receive(self, text_data):
        # Currently, the client sends manual messages through HTTP POST to reuse 
        # Django's middleware, CSRF verification, and tenant validation logic.
        # So we do not need to process client-to-server messages over WebSocket.
        pass

    # Receive message from room group (broadcasted by webhook/Celery tasks)
    async def chat_message(self, event):
        message = event['message']

        # Send the message event downstream to the client browser
        await self.send(text_data=json.dumps({
            'type': 'chat_message',
            'message': message
        }))
