import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Menu, Moon, Sun } from 'lucide-react';
import Sidebar from './components/Sidebar';
import ChatMessage from './components/ChatMessage';
import ChatInput from './components/ChatInput';
import ToolsPage from './components/ToolsPage';
import AuthPage from './components/AuthPage';
import LandingPage from './components/LandingPage';
import {
  createThread,
  deleteThread,
  editChatTurn,
  fetchCurrentUser,
  fetchThreadDetail,
  fetchThreads,
  fetchTools,
  fetchToolsStatus,
  getAuthToken,
  pinThread,
  regenerateChat,
  renameThread,
  selectToolsSelection,
  setAuthToken,
  setUnauthorizedHandler,
  streamChat,
} from './api';

const QUICK_PROMPTS = [
  'Search the web for the latest AI news',
  'Calculate (145 * 24) + 320',
  'What is the current time in Tokyo and London?',
  'Summarize an uploaded PDF, code file, or image',
];

const THEME_STORAGE_KEY = 'smartchat-theme';
const LOCAL_TOOLS_STORAGE_KEY = 'smartchat-local-tools';
const MCP_SERVERS_STORAGE_KEY = 'smartchat-mcp-servers';

function stripMarkdownForSpeech(markdown) {
  if (!markdown) return '';
  return markdown
    .replace(/```[\s\S]*?```/g, ' Code block. ')
    .replace(/<br\s*\/?>/gi, ' ')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/[*_~>]+/g, ' ')
    .replace(/\|/g, ' ')
    .replace(/^\s*[-+]\s+/gm, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function splitSpeechChunks(text, maxLen = 220) {
  const sentences = text.match(/[^.!?\n।]+[.!?\n।]?/g) || [text];
  const chunks = [];
  let current = '';

  for (const rawPart of sentences) {
    const part = rawPart.trim();
    if (!part) continue;
    if ((current + ' ' + part).trim().length <= maxLen) {
      current = (current ? current + ' ' : '') + part;
    } else {
      if (current) chunks.push(current);
      if (part.length <= maxLen) {
        current = part;
      } else {
        for (let i = 0; i < part.length; i += maxLen) {
          chunks.push(part.slice(i, i + maxLen));
        }
        current = '';
      }
    }
  }
  if (current) chunks.push(current);
  return chunks;
}

export default function App() {
  const [user, setUser] = useState(null);
  const [authChecking, setAuthChecking] = useState(true);
  const [unauthView, setUnauthView] = useState('landing'); // 'landing' | 'auth'
  const [authInitialMode, setAuthInitialMode] = useState('login'); // 'login' | 'register'
  const [threads, setThreads] = useState([]);
  const [currentThreadId, setCurrentThreadId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [activeView, setActiveView] = useState('chat'); // 'chat' | 'tools'

  const [localTools, setLocalTools] = useState([]);
  const [mcpCatalog, setMcpCatalog] = useState({});
  const [enabledLocal, setEnabledLocal] = useState([]);
  const [enabledMcp, setEnabledMcp] = useState([]);
  const [mcpStatus, setMcpStatus] = useState({});
  const [connectingMcpKey, setConnectingMcpKey] = useState(null);
  const [supportedExtensions, setSupportedExtensions] = useState([]);

  const [isStreaming, setIsStreaming] = useState(false);
  const [isInitializing, setIsInitializing] = useState(true);
  const [initError, setInitError] = useState('');
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [speakingMsgKey, setSpeakingMsgKey] = useState(null);
  const [theme, setTheme] = useState(() => {
    try {
      return localStorage.getItem(THEME_STORAGE_KEY) === 'dark' ? 'dark' : 'light';
    } catch {
      return 'light';
    }
  });

  const scrollContainerRef = useRef(null);
  const abortControllerRef = useRef(null);
  const activeAssistantIdRef = useRef(null);
  const speechSessionRef = useRef(0);

  const stopSpeaking = useCallback(() => {
    speechSessionRef.current += 1;
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
    setSpeakingMsgKey(null);
  }, []);

  useEffect(() => {
    return () => {
      speechSessionRef.current += 1;
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
    try {
      localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // ignore storage errors
    }
  }, [theme]);

  const toggleTheme = () => {
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));
  };

  useEffect(() => {
    if (activeView !== 'chat') return;
    const el = scrollContainerRef.current;
    if (!el) return;
    el.scrollTo({
      top: el.scrollHeight,
      behavior: isStreaming ? 'auto' : 'smooth',
    });
  }, [messages, isStreaming, activeView]);

  const init = useCallback(async () => {
    setIsInitializing(true);
    setInitError('');
    try {
      const [toolsData, threadsData] = await Promise.all([
        fetchTools(),
        fetchThreads(),
      ]);

      const allLocal = toolsData.local_tools || [];
      const catalog = toolsData.mcp_catalog || {};
      const defaultLocal = toolsData.default_local_tools || allLocal.map((t) => t.name);
      const defaultMcp = toolsData.default_mcp_servers || [];

      let initialLocal = defaultLocal;
      let initialMcp = defaultMcp;
      try {
        const savedLocal = localStorage.getItem(LOCAL_TOOLS_STORAGE_KEY);
        if (savedLocal) {
          const parsed = JSON.parse(savedLocal);
          if (Array.isArray(parsed)) {
            initialLocal = parsed.filter((n) => defaultLocal.includes(n));
          }
        }
        const savedMcp = localStorage.getItem(MCP_SERVERS_STORAGE_KEY);
        if (savedMcp) {
          const parsed = JSON.parse(savedMcp);
          if (Array.isArray(parsed)) {
            initialMcp = parsed.filter((k) => k in catalog);
          }
        }
      } catch {
        // fallback to server defaults
      }

      setLocalTools(allLocal);
      setMcpCatalog(catalog);
      setEnabledLocal(initialLocal);
      setEnabledMcp(initialMcp);
      setMcpStatus(toolsData.mcp_status || {});
      setSupportedExtensions(toolsData.supported_extensions || []);

      const existingThreads = threadsData.threads || [];
      const emptyDraft = existingThreads.find((t) => t.title === 'Start Chat');

      if (emptyDraft) {
        const detail = await fetchThreadDetail(emptyDraft.thread_id);
        if ((detail.messages || []).length === 0) {
          setThreads(existingThreads);
          setCurrentThreadId(emptyDraft.thread_id);
          setMessages([]);
          return;
        }
      }

      const created = await createThread();
      setThreads([created, ...existingThreads]);
      setCurrentThreadId(created.thread_id);
      setMessages([]);
    } catch (err) {
      console.error('Initialization error:', err);
      setInitError(err.message || 'Unable to connect to SmartChat AI backend.');
    } finally {
      setIsInitializing(false);
    }
  }, []);

  const handleLogout = useCallback(() => {
    abortControllerRef.current?.abort();
    stopSpeaking();
    setAuthToken('');
    setUser(null);
    setThreads([]);
    setCurrentThreadId(null);
    setMessages([]);
    setActiveView('chat');
    setIsStreaming(false);
    setSidebarOpen(false);
    setUnauthView('landing');
  }, [stopSpeaking]);

  useEffect(() => {
    setUnauthorizedHandler(handleLogout);
    return () => setUnauthorizedHandler(null);
  }, [handleLogout]);

  useEffect(() => {
    let cancelled = false;
    async function verifySession() {
      const token = getAuthToken();
      if (!token) {
        if (!cancelled) setAuthChecking(false);
        return;
      }
      try {
        const res = await fetchCurrentUser();
        if (!cancelled) {
          setUser(res.user || null);
          if (res.user) {
            await init();
          }
        }
      } catch {
        setAuthToken('');
        if (!cancelled) setUser(null);
      } finally {
        if (!cancelled) setAuthChecking(false);
      }
    }
    verifySession();
    return () => {
      cancelled = true;
    };
  }, [init]);

  const handleAuthSuccess = async (authData) => {
    setAuthToken(authData.access_token);
    setUser(authData.user);
    setThreads([]);
    setCurrentThreadId(null);
    setMessages([]);
    setActiveView('chat');
    await init();
  };

  const handleToggleSpeak = (msgKey, rawMarkdown) => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
      return;
    }

    if (speakingMsgKey === msgKey) {
      stopSpeaking();
      return;
    }

    stopSpeaking();
    const cleanText = stripMarkdownForSpeech(rawMarkdown);
    if (!cleanText) return;

    const sessionId = ++speechSessionRef.current;
    const isHindi = /[\u0900-\u097F]/.test(cleanText);
    const targetLang = isHindi ? 'hi-IN' : 'en-IN';
    const voices = window.speechSynthesis.getVoices();
    const matchedVoice =
      voices.find((v) => v.lang.toLowerCase().startsWith(isHindi ? 'hi' : 'en-in')) ||
      voices.find((v) => v.lang.toLowerCase().startsWith(isHindi ? 'hi' : 'en')) ||
      null;

    const chunks = splitSpeechChunks(cleanText);
    if (chunks.length === 0) return;

    setSpeakingMsgKey(msgKey);

    let chunkIdx = 0;
    const speakNext = () => {
      if (speechSessionRef.current !== sessionId || chunkIdx >= chunks.length) {
        if (speechSessionRef.current === sessionId) {
          setSpeakingMsgKey(null);
        }
        return;
      }

      const utterance = new SpeechSynthesisUtterance(chunks[chunkIdx]);
      utterance.lang = matchedVoice?.lang || targetLang;
      if (matchedVoice) utterance.voice = matchedVoice;
      utterance.rate = 1.0;

      utterance.onend = () => {
        chunkIdx += 1;
        speakNext();
      };
      utterance.onerror = () => {
        if (speechSessionRef.current === sessionId) {
          setSpeakingMsgKey(null);
        }
      };

      window.speechSynthesis.speak(utterance);
    };

    speakNext();
  };

  const handleSelectThread = async (threadId) => {
    if (isStreaming) return;
    setActiveView('chat');
    if (threadId === currentThreadId) return;
    stopSpeaking();
    try {
      setCurrentThreadId(threadId);
      const detail = await fetchThreadDetail(threadId);
      setMessages(detail.messages || []);
    } catch (err) {
      console.error('Failed to load thread:', err);
    }
  };

  const handleNewChat = async () => {
    if (isStreaming) return;
    setActiveView('chat');
    stopSpeaking();
    try {
      if (messages.length === 0 && currentThreadId) {
        return;
      }
      const existingEmpty = threads.find((t) => t.title === 'Start Chat');
      if (existingEmpty) {
        const detail = await fetchThreadDetail(existingEmpty.thread_id);
        if ((detail.messages || []).length === 0) {
          setCurrentThreadId(existingEmpty.thread_id);
          setMessages([]);
          return;
        }
      }

      const created = await createThread();
      setThreads((prev) => [created, ...prev]);
      setCurrentThreadId(created.thread_id);
      setMessages([]);
    } catch (err) {
      console.error('Failed to create new chat:', err);
    }
  };

  const handleDeleteThread = async (threadId) => {
    if (isStreaming) return;
    stopSpeaking();
    try {
      await deleteThread(threadId);
      const remaining = threads.filter((t) => t.thread_id !== threadId);

      if (remaining.length > 0) {
        setThreads(remaining);
        const nextId = remaining[0].thread_id;
        setCurrentThreadId(nextId);
        const detail = await fetchThreadDetail(nextId);
        setMessages(detail.messages || []);
      } else {
        const created = await createThread();
        setThreads([created]);
        setCurrentThreadId(created.thread_id);
        setMessages([]);
      }
    } catch (err) {
      console.error('Failed to delete thread:', err);
    }
  };

  // Poll MCP connection status while any MCP server (e.g. Canva OAuth) is connecting
  useEffect(() => {
    const anyConnecting =
      Boolean(connectingMcpKey) ||
      Object.values(mcpStatus || {}).some((s) => Boolean(s?.connecting));
    if (!anyConnecting) return;

    const interval = setInterval(async () => {
      try {
        const res = await fetchToolsStatus();
        const statusMap = res.mcp_status || {};
        setMcpStatus(statusMap);

        const stillConnecting = Object.values(statusMap).some((s) =>
          Boolean(s?.connecting)
        );
        if (!stillConnecting) {
          setConnectingMcpKey(null);
          setEnabledMcp((prev) => {
            const verified = prev.filter((k) => statusMap[k]?.ok !== false);
            try {
              localStorage.setItem(
                MCP_SERVERS_STORAGE_KEY,
                JSON.stringify(verified)
              );
            } catch {
              // ignore storage errors
            }
            return verified;
          });
        }
      } catch (err) {
        console.error('Status poll failed:', err);
      }
    }, 1200);

    return () => clearInterval(interval);
  }, [connectingMcpKey, mcpStatus]);

  const syncTools = async (nextMcp, nextLocal, toggledMcpKey = null) => {
    if (toggledMcpKey) setConnectingMcpKey(toggledMcpKey);
    try {
      const res = await selectToolsSelection(nextMcp, nextLocal);
      const statusMap = res.mcp_status || {};
      setMcpStatus(statusMap);

      const stillConnecting = Object.values(statusMap).some((s) =>
        Boolean(s?.connecting)
      );
      if (!stillConnecting) {
        setConnectingMcpKey(null);
        const verifiedMcp = nextMcp.filter((k) => statusMap[k]?.ok !== false);
        if (verifiedMcp.length !== nextMcp.length) {
          setEnabledMcp(verifiedMcp);
        }
        try {
          localStorage.setItem(
            MCP_SERVERS_STORAGE_KEY,
            JSON.stringify(verifiedMcp)
          );
          localStorage.setItem(
            LOCAL_TOOLS_STORAGE_KEY,
            JSON.stringify(nextLocal)
          );
        } catch {
          // ignore storage errors
        }
      } else {
        try {
          localStorage.setItem(
            LOCAL_TOOLS_STORAGE_KEY,
            JSON.stringify(nextLocal)
          );
        } catch {
          // ignore storage errors
        }
      }
    } catch (err) {
      console.error('Failed to update tools selection:', err);
      setConnectingMcpKey(null);
    }
  };

  const handleToggleMcp = (serverKey) => {
    const turningOn = !enabledMcp.includes(serverKey);
    const nextMcp = turningOn
      ? [...enabledMcp, serverKey]
      : enabledMcp.filter((k) => k !== serverKey);
    setEnabledMcp(nextMcp);
    if (!turningOn && connectingMcpKey === serverKey) {
      setConnectingMcpKey(null);
    }
    syncTools(nextMcp, enabledLocal, turningOn ? serverKey : null);
  };

  const handleToggleLocal = (toolName) => {
    const nextLocal = enabledLocal.includes(toolName)
      ? enabledLocal.filter((n) => n !== toolName)
      : [...enabledLocal, toolName];
    setEnabledLocal(nextLocal);
    syncTools(enabledMcp, nextLocal, null);
  };

  const handlePinThread = async (threadId, nextPinned) => {
    setThreads((prev) =>
      prev.map((t) =>
        t.thread_id === threadId ? { ...t, pinned: Boolean(nextPinned) } : t
      )
    );
    try {
      await pinThread(threadId, nextPinned);
    } catch (err) {
      console.error('Failed to update pin status:', err);
      setThreads((prev) =>
        prev.map((t) =>
          t.thread_id === threadId ? { ...t, pinned: !nextPinned } : t
        )
      );
    }
  };

  const handleRenameThread = async (threadId, newTitle) => {
    const prevTitle = threads.find((t) => t.thread_id === threadId)?.title;
    setThreads((prev) =>
      prev.map((t) =>
        t.thread_id === threadId ? { ...t, title: newTitle } : t
      )
    );
    try {
      const saved = await renameThread(threadId, newTitle);
      setThreads((prev) =>
        prev.map((t) =>
          t.thread_id === threadId ? { ...t, title: saved.title } : t
        )
      );
    } catch (err) {
      console.error('Failed to rename thread:', err);
      if (prevTitle) {
        setThreads((prev) =>
          prev.map((t) =>
            t.thread_id === threadId ? { ...t, title: prevTitle } : t
          )
        );
      }
    }
  };

  const applySseEvent = (event, assistantMsgId, userMsgId = null) => {
    if (event.type === 'user_preview' && userMsgId) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === userMsgId
            ? {
                ...m,
                content: event.content || m.content,
                attached_files: event.attached_files || [],
                images: event.images || [],
              }
            : m
        )
      );
    } else if (event.type === 'status') {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId ? { ...m, statusText: event.text } : m
        )
      );
    } else if (event.type === 'warning') {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId
            ? { ...m, warnings: [...(m.warnings || []), event.message] }
            : m
        )
      );
    } else if (event.type === 'tool_start') {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId
            ? {
                ...m,
                statusText: '',
                tools: [
                  ...(m.tools || []),
                  {
                    id: event.id,
                    name: event.name,
                    label: event.label || `Using ${event.name}...`,
                    status: 'running',
                  },
                ],
              }
            : m
        )
      );
    } else if (event.type === 'tool_end') {
      setMessages((prev) =>
        prev.map((m) => {
          if (m.id !== assistantMsgId) return m;
          const tools = [...(m.tools || [])];
          let idx = tools.findIndex((t) => t.id === event.id);
          if (idx === -1) {
            idx = tools.findLastIndex(
              (t) => t.name === event.name && t.status === 'running'
            );
          }
          if (idx !== -1) {
            tools[idx] = {
              ...tools[idx],
              status: 'done',
              label: event.label || tools[idx].label,
            };
          }
          return { ...m, tools };
        })
      );
    } else if (event.type === 'token') {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId
            ? {
                ...m,
                statusText: '',
                content: (m.content || '') + (event.content || ''),
              }
            : m
        )
      );
    } else if (event.type === 'title') {
      setThreads((prev) =>
        prev.map((t) =>
          t.thread_id === event.thread_id ? { ...t, title: event.title } : t
        )
      );
    } else if (event.type === 'error') {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId
            ? {
                ...m,
                statusText: '',
                isStreaming: false,
                error: event.message,
                isRateLimit: Boolean(event.is_rate_limit),
              }
            : m
        )
      );
    } else if (event.type === 'done') {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId
            ? { ...m, statusText: '', isStreaming: false }
            : m
        )
      );
    }
  };

  const handleStopGeneration = () => {
    abortControllerRef.current?.abort();
    const targetId = activeAssistantIdRef.current;
    if (targetId) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === targetId
            ? {
                ...m,
                statusText: '',
                isStreaming: false,
                tools: (m.tools || []).map((t) =>
                  t.status === 'running' ? { ...t, status: 'done' } : t
                ),
              }
            : m
        )
      );
    }
    setIsStreaming(false);
    abortControllerRef.current = null;
    activeAssistantIdRef.current = null;
  };

  const handleSendMessage = async (text, files = []) => {
    if (isStreaming || !currentThreadId) return;
    const trimmed = text.trim();
    if (!trimmed && files.length === 0) return;

    setActiveView('chat');
    stopSpeaking();

    const effectiveText =
      trimmed ||
      (files.length > 0 ? 'Please analyze and summarize the attached file(s).' : '');

    const userMsgId = `user-${Date.now()}`;
    const assistantMsgId = `assistant-${Date.now()}`;

    const optimisticUser = {
      id: userMsgId,
      role: 'user',
      content: effectiveText,
      attached_files: files.map((f) => f.name),
      images: [],
    };

    const optimisticAssistant = {
      id: assistantMsgId,
      role: 'assistant',
      content: '',
      tools: [],
      warnings: [],
      statusText: files.length > 0 ? 'Reading attached file(s)...' : '',
      isStreaming: true,
      error: null,
      isRateLimit: false,
    };

    setMessages((prev) => [...prev, optimisticUser, optimisticAssistant]);
    setIsStreaming(true);
    activeAssistantIdRef.current = assistantMsgId;

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      await streamChat(
        {
          threadId: currentThreadId,
          message: effectiveText,
          enabledMcpServers: enabledMcp,
          enabledLocalTools: enabledLocal,
          files,
          signal: controller.signal,
        },
        (event) => applySseEvent(event, assistantMsgId, userMsgId)
      );
    } catch (err) {
      if (err.name !== 'AbortError') {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId
              ? {
                  ...m,
                  statusText: '',
                  isStreaming: false,
                  error: err.message || 'Connection error with SmartChat AI backend.',
                }
              : m
          )
        );
      }
    } finally {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId
            ? { ...m, statusText: '', isStreaming: false }
            : m
        )
      );
      setIsStreaming(false);
      abortControllerRef.current = null;
      activeAssistantIdRef.current = null;
    }
  };

  const handleRegenerate = async () => {
    if (isStreaming || !currentThreadId || messages.length === 0) return;
    stopSpeaking();

    const assistantMsgId = `assistant-${Date.now()}`;
    const freshAssistant = {
      id: assistantMsgId,
      role: 'assistant',
      content: '',
      tools: [],
      warnings: [],
      statusText: '',
      isStreaming: true,
      error: null,
      isRateLimit: false,
    };

    setMessages((prev) => {
      const next = [...prev];
      if (next.length > 0 && next[next.length - 1].role === 'assistant') {
        next.pop();
      }
      next.push(freshAssistant);
      return next;
    });

    setIsStreaming(true);
    activeAssistantIdRef.current = assistantMsgId;

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      await regenerateChat(
        {
          threadId: currentThreadId,
          enabledMcpServers: enabledMcp,
          enabledLocalTools: enabledLocal,
          signal: controller.signal,
        },
        (event) => applySseEvent(event, assistantMsgId)
      );
    } catch (err) {
      if (err.name !== 'AbortError') {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId
              ? {
                  ...m,
                  statusText: '',
                  isStreaming: false,
                  error: err.message || 'Failed to regenerate response.',
                }
              : m
          )
        );
      }
    } finally {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId
            ? { ...m, statusText: '', isStreaming: false }
            : m
        )
      );
      setIsStreaming(false);
      abortControllerRef.current = null;
      activeAssistantIdRef.current = null;
    }
  };

  const handleEditQuestion = async (messageIndex, newText) => {
    if (isStreaming || !currentThreadId) return;
    stopSpeaking();

    let userTurnIndex = 0;
    for (let i = 0; i < messageIndex; i++) {
      if (messages[i]?.role === 'user') {
        userTurnIndex += 1;
      }
    }

    const assistantMsgId = `assistant-${Date.now()}`;
    const freshAssistant = {
      id: assistantMsgId,
      role: 'assistant',
      content: '',
      tools: [],
      warnings: [],
      statusText: '',
      isStreaming: true,
      error: null,
      isRateLimit: false,
    };

    setMessages((prev) => {
      const prefix = prev.slice(0, messageIndex);
      const targetUser = prev[messageIndex];
      return [...prefix, { ...targetUser, content: newText }, freshAssistant];
    });

    setIsStreaming(true);
    activeAssistantIdRef.current = assistantMsgId;

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      await editChatTurn(
        {
          threadId: currentThreadId,
          userTurnIndex,
          message: newText,
          enabledMcpServers: enabledMcp,
          enabledLocalTools: enabledLocal,
          signal: controller.signal,
        },
        (event) => applySseEvent(event, assistantMsgId)
      );
    } catch (err) {
      if (err.name !== 'AbortError') {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId
              ? {
                  ...m,
                  statusText: '',
                  isStreaming: false,
                  error: err.message || 'Failed to edit and resend question.',
                }
              : m
          )
        );
      }
    } finally {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId
            ? { ...m, statusText: '', isStreaming: false }
            : m
        )
      );
      setIsStreaming(false);
      abortControllerRef.current = null;
      activeAssistantIdRef.current = null;
    }
  };

  let lastAssistantIndex = -1;
  for (let i = messages.length - 1; i >= 0; i--) {
    if (messages[i].role === 'assistant') {
      lastAssistantIndex = i;
      break;
    }
  }

  if (authChecking) {
    return (
      <div className="flex h-screen w-full items-center justify-center bg-white text-sm text-slate-400 dark:bg-[#0b0f17]">
        Loading SmartChat AI...
      </div>
    );
  }

  if (!user) {
    if (unauthView === 'landing') {
      return (
        <LandingPage
          onOpenAuth={(targetMode = 'register') => {
            setAuthInitialMode(targetMode);
            setUnauthView('auth');
          }}
          theme={theme}
          onToggleTheme={toggleTheme}
        />
      );
    }

    return (
      <AuthPage
        initialMode={authInitialMode}
        onBackToHome={() => setUnauthView('landing')}
        onAuthSuccess={handleAuthSuccess}
        theme={theme}
        onToggleTheme={toggleTheme}
      />
    );
  }

  return (
    <div className="flex h-screen w-full overflow-hidden bg-white text-black dark:bg-[#0b0f17] dark:text-slate-100">
      {/* Sidebar */}
      <Sidebar
        user={user}
        onLogout={handleLogout}
        threads={threads}
        currentThreadId={currentThreadId}
        onNewChat={handleNewChat}
        onSelectThread={handleSelectThread}
        onDeleteThread={handleDeleteThread}
        onPinThread={handlePinThread}
        onRenameThread={handleRenameThread}
        activeView={activeView}
        onOpenChat={() => setActiveView('chat')}
        onOpenTools={() => setActiveView('tools')}
        activeToolsCount={enabledLocal.length + enabledMcp.length}
        isOpen={sidebarOpen}
        onCloseMobile={() => setSidebarOpen(false)}
        isStreaming={isStreaming}
        theme={theme}
        onToggleTheme={toggleTheme}
      />

      {/* Main Content Area (Chat or ChatGPT-style Tools Directory) */}
      <main className="flex min-w-0 flex-1 flex-col bg-white dark:bg-[#0b0f17]">
        {/* Mobile Top Bar */}
        <header className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3 dark:border-slate-800 dark:bg-[#0b0f17] md:hidden">
          <button
            type="button"
            onClick={() => setSidebarOpen(true)}
            className="cursor-pointer rounded-lg p-1.5 text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
            aria-label="Open menu"
          >
            <Menu className="h-5 w-5" />
          </button>

          <div className="flex items-center gap-2">
            <div
              className="flex h-7 w-7 items-center justify-center rounded-lg text-sm"
              style={{
                background: 'linear-gradient(135deg, #a78bfa 0%, #6d28d9 100%)',
              }}
            >
              🧠
            </div>
            <span className="font-heading text-lg font-bold text-black dark:text-white">
              SmartChat AI
            </span>
          </div>

          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle dark or light theme"
            className="cursor-pointer rounded-lg p-1.5 text-slate-700 hover:bg-slate-100 dark:text-amber-300 dark:hover:bg-slate-800"
          >
            {theme === 'dark' ? (
              <Sun className="h-5 w-5" />
            ) : (
              <Moon className="h-5 w-5" />
            )}
          </button>
        </header>

        {activeView === 'tools' ? (
          <ToolsPage
            localTools={localTools}
            mcpCatalog={mcpCatalog}
            enabledLocal={enabledLocal}
            enabledMcp={enabledMcp}
            mcpStatus={mcpStatus}
            connectingMcpKey={connectingMcpKey}
            onToggleLocal={handleToggleLocal}
            onToggleMcp={handleToggleMcp}
            onBackToChat={() => setActiveView('chat')}
          />
        ) : (
          <>
            {/* Scrollable Message Area */}
            <div ref={scrollContainerRef} className="flex-1 overflow-y-auto">
              {isInitializing ? (
                <div className="flex h-full items-center justify-center text-sm text-slate-400">
                  Loading SmartChat AI...
                </div>
              ) : initError ? (
                <div className="flex h-full flex-col items-center justify-center gap-3 px-4 text-center">
                  <p className="text-sm text-red-600 dark:text-red-400">
                    ❌ {initError}
                  </p>
                  <button
                    type="button"
                    onClick={init}
                    className="cursor-pointer rounded-xl bg-black px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 dark:bg-white dark:text-black dark:hover:bg-slate-200"
                  >
                    Retry Connection
                  </button>
                </div>
              ) : messages.length === 0 ? (
                <div className="mx-auto flex h-full max-w-3xl flex-col items-center justify-center px-4 py-10 text-center">
                  <div
                    className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl text-3xl shadow-md"
                    style={{
                      background:
                        'linear-gradient(135deg, #a78bfa 0%, #6d28d9 100%)',
                    }}
                  >
                    🧠
                  </div>
                  <h1 className="font-heading text-2xl font-bold tracking-tight text-black dark:text-white sm:text-3xl">
                    SmartChat AI
                  </h1>
                  <p className="mt-2 max-w-md text-sm text-slate-500 dark:text-slate-400">
                    Ask questions, run calculations, search the web, inspect uploaded documents, or attach photos for analysis.
                  </p>

                  <div className="mt-7 grid w-full max-w-xl grid-cols-1 gap-2.5 sm:grid-cols-2">
                    {QUICK_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        onClick={() => handleSendMessage(prompt, [])}
                        className="cursor-pointer rounded-xl border border-slate-200 bg-slate-50/70 px-4 py-3 text-left text-[0.84rem] font-medium text-slate-700 transition hover:border-black hover:bg-white hover:text-black hover:shadow-xs dark:border-slate-800 dark:bg-slate-900/60 dark:text-slate-300 dark:hover:border-slate-500 dark:hover:bg-slate-800 dark:hover:text-white"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="mx-auto w-full max-w-5xl space-y-3 px-4 py-5 sm:px-8">
                  {messages.map((msg, idx) => {
                    const msgKey = msg.id || `msg-${idx}`;
                    return (
                      <ChatMessage
                        key={msgKey}
                        message={msg}
                        canRegenerate={!isStreaming && idx === lastAssistantIndex}
                        onRegenerate={handleRegenerate}
                        canEdit={!isStreaming && msg.role === 'user'}
                        onEditQuestion={(newText) =>
                          handleEditQuestion(idx, newText)
                        }
                        isSpeaking={speakingMsgKey === msgKey}
                        onToggleSpeak={() =>
                          handleToggleSpeak(msgKey, msg.content)
                        }
                      />
                    );
                  })}
                </div>
              )}
            </div>

            {/* Bottom Chat Input Bar */}
            <ChatInput
              onSend={handleSendMessage}
              onStop={handleStopGeneration}
              isStreaming={isStreaming}
              disabled={isInitializing || Boolean(initError)}
              supportedExtensions={supportedExtensions}
            />
          </>
        )}
      </main>
    </div>
  );
}
