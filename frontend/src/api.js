const API_BASE = '/api';

export async function fetchTools() {
  const res = await fetch(`${API_BASE}/tools`);
  if (!res.ok) throw new Error('Failed to load tools');
  return res.json();
}

export async function fetchToolsStatus() {
  const res = await fetch(`${API_BASE}/tools/status`);
  if (!res.ok) throw new Error('Failed to fetch tools status');
  return res.json();
}

export async function selectToolsSelection(enabledMcpServers, enabledLocalTools) {
  const res = await fetch(`${API_BASE}/tools/select`, {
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
  const res = await fetch(`${API_BASE}/threads`);
  if (!res.ok) throw new Error('Failed to load conversations');
  return res.json();
}

export async function createThread() {
  const res = await fetch(`${API_BASE}/threads`, { method: 'POST' });
  if (!res.ok) throw new Error('Failed to create conversation');
  return res.json();
}

export async function fetchThreadDetail(threadId) {
  const res = await fetch(`${API_BASE}/threads/${encodeURIComponent(threadId)}`);
  if (!res.ok) throw new Error('Failed to load thread messages');
  return res.json();
}

export async function deleteThread(threadId) {
  const res = await fetch(`${API_BASE}/threads/${encodeURIComponent(threadId)}`, {
    method: 'DELETE',
  });
  if (!res.ok) throw new Error('Failed to delete conversation');
  return res.json();
}

export async function pinThread(threadId, pinned) {
  const res = await fetch(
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
  const res = await fetch(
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
  const res = await fetch(`${API_BASE}/audio/transcribe`, {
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
    let errText = 'Chat request failed';
    try {
      const errJson = await res.json();
      errText = errJson.detail || errJson.message || errText;
    } catch {
      // ignore json parse error
    }
    throw new Error(errText);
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

/**
 * Sends a chat turn via multipart/form-data and parses Server-Sent Events (SSE).
 */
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

  const res = await fetch(`${API_BASE}/chat/stream`, {
    method: 'POST',
    body: formData,
    signal,
  });

  await _consumeSseResponse(res, onEvent);
}

/**
 * Regenerates the latest assistant response in a thread.
 */
export async function regenerateChat(
  { threadId, enabledMcpServers, enabledLocalTools, signal },
  onEvent
) {
  const res = await fetch(`${API_BASE}/chat/regenerate`, {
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

/**
 * Edits an earlier user question in-place and re-streams the answer from that point.
 */
export async function editChatTurn(
  { threadId, userTurnIndex, message, enabledMcpServers, enabledLocalTools, signal },
  onEvent
) {
  const res = await fetch(`${API_BASE}/chat/edit`, {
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
