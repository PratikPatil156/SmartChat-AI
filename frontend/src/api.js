const API_BASE = '/api';
const TOKEN_STORAGE_KEY = 'smartchat-auth-token';

let unauthorizedHandler = null;

export function setUnauthorizedHandler(fn) {
  unauthorizedHandler = fn;
}

export function getAuthToken() {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY) || '';
  } catch {
    return '';
  }
}

export function setAuthToken(token) {
  try {
    if (token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

async function apiFetch(url, options = {}) {
  const token = getAuthToken();
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  const res = await fetch(url, { ...options, headers });
  if (res.status === 401 && unauthorizedHandler && !url.includes('/auth/')) {
    unauthorizedHandler();
  }
  return res;
}

async function extractErrorMessage(res, fallback) {
  try {
    const data = await res.json();
    return data.detail || data.message || fallback;
  } catch {
    return fallback;
  }
}

async function postAuthJson(path, body, fallback) {
  const res = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const err = new Error(await extractErrorMessage(res, fallback));
    err.status = res.status;
    throw err;
  }
  return res.json();
}

export function registerUser({ name, email, password }) {
  return postAuthJson('/auth/register', { name, email, password }, 'Registration failed');
}

export function verifyOtp({ email, otp }) {
  return postAuthJson('/auth/verify-otp', { email, otp }, 'Invalid verification code');
}

export function resendOtp({ email }) {
  return postAuthJson('/auth/resend-otp', { email }, 'Could not resend verification code');
}

export function loginUser({ email, password }) {
  return postAuthJson('/auth/login', { email, password }, 'Invalid email or password');
}

export function forgotPassword({ email }) {
  return postAuthJson('/auth/forgot-password', { email }, 'Could not send password reset code');
}

export function resetPassword({ email, otp, new_password }) {
  return postAuthJson('/auth/reset-password', { email, otp, new_password }, 'Could not reset password');
}

export async function fetchCurrentUser() {
  const res = await apiFetch(`${API_BASE}/auth/me`);
  if (!res.ok) {
    throw new Error(await extractErrorMessage(res, 'Session expired'));
  }
  return res.json();
}

export async function fetchTools() {
  const res = await apiFetch(`${API_BASE}/tools`);
  if (!res.ok) throw new Error('Failed to load tools');
  return res.json();
}

export async function fetchToolsStatus() {
  const res = await apiFetch(`${API_BASE}/tools/status`);
  if (!res.ok) throw new Error('Failed to fetch tools status');
  return res.json();
}

export async function selectToolsSelection(enabledMcpServers, enabledLocalTools) {
  const res = await apiFetch(`${API_BASE}/tools/select`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      enabled_mcp_servers: enabledMcpServers,
      enabled_local_tools: enabledLocalTools,
    }),
  });
  if (!res.ok) throw new Error('Failed to update tool settings');
  return res.json();
}

export async function fetchThreads() {
  const res = await apiFetch(`${API_BASE}/threads`);
  if (!res.ok) throw new Error('Failed to load conversations');
  return res.json();
}

export async function createThread() {
  const res = await apiFetch(`${API_BASE}/threads`, { method: 'POST' });
  if (!res.ok) throw new Error('Failed to create conversation');
  return res.json();
}

export async function fetchThreadDetail(threadId) {
  const res = await apiFetch(`${API_BASE}/threads/${encodeURIComponent(threadId)}`);
  if (!res.ok) throw new Error('Failed to load thread messages');
  return res.json();
}

export async function deleteThread(threadId) {
  const res = await apiFetch(`${API_BASE}/threads/${encodeURIComponent(threadId)}`, {
    method: 'DELETE',
  });
  if (!res.ok) throw new Error('Failed to delete conversation');
  return res.json();
}

export async function pinThread(threadId, pinned) {
  const res = await apiFetch(
    `${API_BASE}/threads/${encodeURIComponent(threadId)}/pin`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pinned: Boolean(pinned) }),
    }
  );
  if (!res.ok) throw new Error('Failed to update pin state');
  return res.json();
}

export async function renameThread(threadId, title) {
  const res = await apiFetch(
    `${API_BASE}/threads/${encodeURIComponent(threadId)}/title`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title }),
    }
  );
  if (!res.ok) throw new Error('Failed to rename conversation');
  return res.json();
}

export async function transcribeAudio(audioBlob, filename = 'recording.webm') {
  const formData = new FormData();
  formData.append('audio', audioBlob, filename);
  const res = await apiFetch(`${API_BASE}/audio/transcribe`, {
    method: 'POST',
    body: formData,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || 'Speech transcription failed');
  }
  return data;
}

async function _consumeSseResponse(res, onEvent) {
  if (!res.ok) {
    throw new Error(await extractErrorMessage(res, 'Chat request failed'));
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const parts = buffer.split('\n\n');
    buffer = parts.pop() || '';

    for (const part of parts) {
      const lines = part.split('\n');
      for (const line of lines) {
        if (line.startsWith('data: ')) {
          const raw = line.slice(6).trim();
          if (!raw) continue;
          try {
            onEvent(JSON.parse(raw));
          } catch {
            // ignore malformed JSON chunk
          }
        }
      }
    }
  }

  if (buffer.trim().startsWith('data: ')) {
    try {
      onEvent(JSON.parse(buffer.trim().slice(6)));
    } catch {
      // ignore trailing malformed chunk
    }
  }
}

export async function streamChat(
  {
    threadId,
    message,
    enabledMcpServers,
    enabledLocalTools,
    files = [],
    signal,
  },
  onEvent
) {
  const formData = new FormData();
  formData.append('thread_id', threadId);
  formData.append('message', message);
  formData.append('enabled_mcp_servers', JSON.stringify(enabledMcpServers || []));
  if (Array.isArray(enabledLocalTools)) {
    formData.append('enabled_local_tools', JSON.stringify(enabledLocalTools));
  }
  for (const file of files) {
    formData.append('files', file);
  }

  const res = await apiFetch(`${API_BASE}/chat/stream`, {
    method: 'POST',
    body: formData,
    signal,
  });

  await _consumeSseResponse(res, onEvent);
}

export async function regenerateChat(
  { threadId, enabledMcpServers, enabledLocalTools, signal },
  onEvent
) {
  const res = await apiFetch(`${API_BASE}/chat/regenerate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      thread_id: threadId,
      enabled_mcp_servers: enabledMcpServers || [],
      enabled_local_tools: enabledLocalTools,
    }),
    signal,
  });

  await _consumeSseResponse(res, onEvent);
}

export async function editChatTurn(
  { threadId, userTurnIndex, message, enabledMcpServers, enabledLocalTools, signal },
  onEvent
) {
  const res = await apiFetch(`${API_BASE}/chat/edit`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      thread_id: threadId,
      user_turn_index: userTurnIndex,
      message,
      enabled_mcp_servers: enabledMcpServers || [],
      enabled_local_tools: enabledLocalTools,
    }),
    signal,
  });

  await _consumeSseResponse(res, onEvent);
}
