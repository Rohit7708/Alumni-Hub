/*
 * AlumniHub chat client: one WebSocket per browser tab (/ws/chat/).
 *
 * Loaded once in <head>, so it survives page swaps. Pages subscribe with
 * AlumniChat.on(type, fn) (returns an unsubscribe function) and send with
 * AlumniChat.sendMessage / typing / read.
 *
 * - Reconnects with exponential backoff; stops if the session ended (close code 4001).
 * - Messages sent while offline wait in an outbox and are re-sent on reconnect;
 *   each carries a client id, so the server ignores duplicates.
 * - Heartbeat every 25 s keeps presence ("Online") accurate.
 */
(() => {
  if (window.AlumniChat) return;

  const listeners = {};
  const pending = new Map();           // client_id -> message payload not yet acknowledged
  let socket = null;
  let retryDelay = 1000;
  let heartbeat = null;
  let signedOut = false;

  function emit(type, data) {
    for (const fn of (listeners[type] || []).slice()) {
      try { fn(data); } catch (err) { console.error(err); }
    }
  }

  function on(type, fn) {
    (listeners[type] = listeners[type] || []).push(fn);
    return () => { listeners[type] = (listeners[type] || []).filter(f => f !== fn); };
  }

  function sendRaw(obj) {
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify(obj));
      return true;
    }
    return false;
  }

  function newClientId() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return Date.now().toString(36) + Math.random().toString(36).slice(2, 12);
  }

  function connect() {
    if (signedOut) return;
    const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
    socket = new WebSocket(`${scheme}://${location.host}/ws/chat/`);

    socket.onopen = () => {
      retryDelay = 1000;
      emit('status', 'online');
      for (const payload of pending.values()) sendRaw(payload);   // flush the outbox
      clearInterval(heartbeat);
      heartbeat = setInterval(() => sendRaw({ type: 'ping' }), 25000);
    };

    socket.onmessage = (event) => {
      let data;
      try { data = JSON.parse(event.data); } catch (err) { return; }
      if ((data.type === 'ack' || data.type === 'error') && data.client_id) pending.delete(data.client_id);
      emit(data.type, data);
    };

    socket.onclose = (event) => {
      clearInterval(heartbeat);
      if (event.code === 4001) {          // not signed in / session ended
        signedOut = true;
        emit('status', 'signed-out');
        return;
      }
      emit('status', 'offline');
      setTimeout(connect, retryDelay + Math.random() * 500);
      retryDelay = Math.min(retryDelay * 2, 30000);
    };
  }

  function sendMessage(conversation, text) {
    const client_id = newClientId();
    const payload = { type: 'message', conversation, text, client_id };
    pending.set(client_id, payload);
    sendRaw(payload);                     // if offline, it goes out on reconnect
    return client_id;
  }

  // ---------- Times shown in the viewer's own timezone ----------

  function formatTime(ms, withDate) {
    const d = new Date(Number(ms));
    if (!ms || isNaN(d)) return '';
    const today = new Date();
    const sameDay = d.toDateString() === today.toDateString();
    const time = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    if (sameDay && !withDate) return time;
    const date = d.toLocaleDateString([], { day: 'numeric', month: 'short',
      year: d.getFullYear() === today.getFullYear() ? undefined : 'numeric' });
    return withDate ? `${date}, ${time}` : date;
  }

  function formatTimes(root) {
    root.querySelectorAll('time[data-ts]').forEach(el => {
      el.textContent = formatTime(el.dataset.ts, el.hasAttribute('data-with-date'));
      el.dateTime = new Date(Number(el.dataset.ts)).toISOString();
    });
  }

  // ---------- Sidebar "Messages" badge ----------

  function bumpBadge() {
    // A data attribute, not an id: htmx carries attributes of same-id elements across page swaps
    const link = document.querySelector('[data-nav="messages"]');
    if (!link) return;
    let badge = link.querySelector('.badge');
    if (!badge) {
      badge = document.createElement('span');
      badge.className = 'badge';
      badge.textContent = '0';
      link.append(badge);
    }
    badge.textContent = String(Number(badge.textContent || 0) + 1);
  }

  on('message', (data) => {
    const m = data.message;
    if (!m || m.sender === document.body.dataset.uid) return;
    const open = document.querySelector(`[data-open-conversation="${m.conversation}"]`);
    if (open && document.visibilityState === 'visible') return;   // you're looking at it
    bumpBadge();
  });

  on('status', (state) => {
    if (state === 'signed-out') window.location.assign('/login/');
  });

  window.AlumniChat = {
    on,
    sendMessage,
    typing: (conversation, isTyping) => sendRaw({ type: 'typing', conversation, is_typing: !!isTyping }),
    read: (conversation) => sendRaw({ type: 'read', conversation }),
    isOpen: () => !!socket && socket.readyState === WebSocket.OPEN,
    formatTime,
    formatTimes,
  };

  document.addEventListener('DOMContentLoaded', () => { formatTimes(document); connect(); });
  document.addEventListener('htmx:afterSwap', () => formatTimes(document));
})();
