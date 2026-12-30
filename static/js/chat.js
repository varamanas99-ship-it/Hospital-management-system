(() => {
    const messages = document.getElementById('chat-messages');
    const status = document.getElementById('chat-status');
    const form = document.getElementById('chat-form');
    const input = document.getElementById('chat-input');
    const sendButton = document.getElementById('chat-send');
    if (!messages || !status || !form || !input || !sendButton) return;

    const currentUserId = Number(messages.dataset.currentUserId);
    const socketPath = messages.dataset.socketPath;
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const socketUrl = `${protocol}//${window.location.host}${socketPath}`;
    let socket;
    let reconnectDelay = 1000;
    let reconnectTimer;

    const scrollToLatest = () => {
        messages.scrollTop = messages.scrollHeight;
    };

    const appendMessage = (message) => {
        const emptyState = document.getElementById('chat-empty-state');
        if (emptyState) emptyState.remove();

        const row = document.createElement('div');
        row.className = `chat-message-row${Number(message.sender_id) === currentUserId ? ' chat-message-own' : ''}`;

        const bubble = document.createElement('div');
        bubble.className = 'chat-message-bubble';

        const sender = document.createElement('div');
        sender.className = 'small fw-semibold';
        sender.textContent = message.sender_name;

        const content = document.createElement('div');
        content.className = 'chat-message-content';
        content.textContent = message.content;

        const time = document.createElement('time');
        time.className = 'chat-message-time';
        time.dateTime = message.created_at;
        time.textContent = new Date(message.created_at).toLocaleString();

        bubble.append(sender, content, time);
        row.appendChild(bubble);
        messages.appendChild(row);
        scrollToLatest();
    };

    const connect = () => {
        socket = new WebSocket(socketUrl);
        socket.addEventListener('open', () => {
            reconnectDelay = 1000;
            status.textContent = 'Connected — messages appear live.';
            sendButton.disabled = false;
        });
        socket.addEventListener('message', (event) => {
            const message = JSON.parse(event.data);
            if (message.type === 'message') appendMessage(message);
            else if (message.type === 'error') status.textContent = message.message;
        });
        socket.addEventListener('close', (event) => {
            sendButton.disabled = true;
            if (event.code === 4401 || event.code === 4403) {
                status.textContent = 'You are not allowed to access this chat. Please sign in with the linked account.';
                return;
            }
            status.textContent = 'Disconnected. Reconnecting…';
            reconnectTimer = window.setTimeout(connect, reconnectDelay);
            reconnectDelay = Math.min(reconnectDelay * 2, 15000);
        });
        socket.addEventListener('error', () => {
            status.textContent = 'Chat connection error. Reconnecting…';
            socket.close();
        });
    };

    form.addEventListener('submit', (event) => {
        event.preventDefault();
        const message = input.value.trim();
        if (!message || !socket || socket.readyState !== WebSocket.OPEN) {
            status.textContent = 'Chat is reconnecting. Please wait before sending.';
            return;
        }
        socket.send(JSON.stringify({ message }));
        input.value = '';
        input.focus();
    });

    window.addEventListener('beforeunload', () => {
        window.clearTimeout(reconnectTimer);
        if (socket && socket.readyState === WebSocket.OPEN) socket.close();
    });

    scrollToLatest();
    connect();
})();
