import React, { useEffect, useRef, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  LogOut,
  Moon,
  MoreHorizontal,
  Pencil,
  Pin,
  PinOff,
  Search,
  Sun,
  Trash2,
  Wrench,
  X,
} from 'lucide-react';

function getUserInitials(name, email) {
  const src = (name || email || 'U').trim();
  const parts = src.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }
  return src.slice(0, 2).toUpperCase();
}

export default function Sidebar({
  user,
  onLogout,
  threads,
  currentThreadId,
  onNewChat,
  onSelectThread,
  onDeleteThread,
  onPinThread,
  onRenameThread,
  activeView,
  onOpenChat,
  onOpenTools,
  activeToolsCount,
  isOpen,
  onCloseMobile,
  isStreaming,
  theme,
  onToggleTheme,
}) {
  const [pinnedExpanded, setPinnedExpanded] = useState(true);
  const [searchQuery, setSearchQuery] = useState('');
  const [menuState, setMenuState] = useState(null); // { threadId, pinned, title, top, left }
  const [editingId, setEditingId] = useState(null);
  const [editingTitle, setEditingTitle] = useState('');

  const menuRef = useRef(null);
  const renameInputRef = useRef(null);

  const normalizedQuery = searchQuery.trim().toLowerCase();
  const filteredThreads = normalizedQuery
    ? threads.filter((t) =>
        (t.title || 'Start Chat').toLowerCase().includes(normalizedQuery)
      )
    : threads;

  const pinnedThreads = filteredThreads.filter((t) => Boolean(t.pinned));
  const regularThreads = filteredThreads.filter((t) => !t.pinned);

  useEffect(() => {
    if (editingId && renameInputRef.current) {
      renameInputRef.current.focus();
      renameInputRef.current.select();
    }
  }, [editingId]);

  useEffect(() => {
    if (!menuState) return;

    const handlePointerDown = (e) => {
      if (menuRef.current && !menuRef.current.contains(e.target)) {
        setMenuState(null);
      }
    };

    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        setMenuState(null);
      }
    };

    const handleClose = () => setMenuState(null);

    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    window.addEventListener('resize', handleClose);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
      window.removeEventListener('resize', handleClose);
    };
  }, [menuState]);

  const handleOpenMenu = (e, thread) => {
    e.stopPropagation();
    if (menuState?.threadId === thread.thread_id) {
      setMenuState(null);
      return;
    }

    const rect = e.currentTarget.getBoundingClientRect();
    const menuWidth = 176;
    const menuHeight = 136;
    const left = Math.min(rect.right - 28, window.innerWidth - menuWidth - 12);
    const openUpwards = rect.bottom + menuHeight + 12 > window.innerHeight;
    const top = openUpwards ? rect.top - menuHeight - 6 : rect.bottom + 6;

    setMenuState({
      threadId: thread.thread_id,
      pinned: Boolean(thread.pinned),
      title: thread.title || 'Start Chat',
      top,
      left: Math.max(12, left),
    });
  };

  const commitRename = () => {
    if (!editingId) return;
    const trimmed = editingTitle.trim();
    const targetId = editingId;
    setEditingId(null);
    if (trimmed) {
      onRenameThread(targetId, trimmed);
    }
  };

  const renderThreadRow = (thread) => {
    const isActive =
      activeView === 'chat' && thread.thread_id === currentThreadId;
    const isMenuOpen = menuState?.threadId === thread.thread_id;
    const isEditing = editingId === thread.thread_id;
    const title = thread.title || 'Start Chat';

    return (
      <div
        key={thread.thread_id}
        onClick={() => {
          if (isEditing || (isStreaming && thread.thread_id !== currentThreadId)) return;
          setMenuState(null);
          onSelectThread(thread.thread_id);
          onCloseMobile?.();
        }}
        className={`group flex cursor-pointer items-center gap-1.5 rounded-xl px-2.5 py-1.5 transition ${
          isActive
            ? 'bg-white font-semibold text-black shadow-xs ring-1 ring-slate-200/90 dark:bg-slate-800 dark:text-white dark:ring-slate-700'
            : isMenuOpen
            ? 'bg-slate-200/60 text-black dark:bg-slate-800/80 dark:text-white'
            : 'text-slate-700 hover:bg-slate-200/50 dark:text-slate-300 dark:hover:bg-slate-800/50'
        }`}
      >
        {isEditing ? (
          <div
            className="flex min-w-0 flex-1 items-center gap-2"
            onClick={(e) => e.stopPropagation()}
          >
            <span className="shrink-0 text-sm">💬</span>
            <input
              ref={renameInputRef}
              type="text"
              value={editingTitle}
              maxLength={80}
              onChange={(e) => setEditingTitle(e.target.value)}
              onBlur={commitRename}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  commitRename();
                } else if (e.key === 'Escape') {
                  e.preventDefault();
                  setEditingId(null);
                }
              }}
              className="w-full rounded-md border border-black bg-white px-2 py-0.5 text-[0.86rem] font-normal text-black dark:border-slate-400 dark:bg-slate-900 dark:text-white"
            />
          </div>
        ) : (
          <>
            <div className="flex min-w-0 flex-1 items-center gap-2 text-left text-[0.88rem]" title={title}>
              <span className="shrink-0 text-sm">💬</span>
              <span className="truncate">{title}</span>
            </div>

            {thread.pinned && (
              <Pin className="h-3.5 w-3.5 shrink-0 rotate-45 text-slate-500 dark:text-slate-400" />
            )}

            <button
              type="button"
              disabled={isStreaming}
              onClick={(e) => handleOpenMenu(e, thread)}
              aria-label="Conversation options"
              title="Options"
              className={`flex h-7 w-7 shrink-0 cursor-pointer items-center justify-center rounded-lg text-slate-500 transition hover:bg-slate-200/80 hover:text-black disabled:cursor-not-allowed disabled:opacity-40 dark:text-slate-400 dark:hover:bg-slate-700 dark:hover:text-white ${
                isActive || isMenuOpen
                  ? 'opacity-100'
                  : 'opacity-100 md:opacity-0 md:group-hover:opacity-100'
              }`}
            >
              <MoreHorizontal className="h-4 w-4" />
            </button>
          </>
        )}
      </div>
    );
  };

  return (
    <>
      {isOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/40 backdrop-blur-[1px] md:hidden"
          onClick={onCloseMobile}
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-[280px] shrink-0 flex-col border-r border-slate-200 bg-[#f8f9fa] transition-transform duration-200 ease-out dark:border-slate-800 dark:bg-[#111827] md:static md:translate-x-0 ${
          isOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-full flex-col overflow-hidden px-3.5 py-4">
          {/* Header: SmartChat AI + Dark/Light Mode Toggle */}
          <div className="mb-4 flex items-center justify-between px-1">
            <button
              type="button"
              onClick={() => {
                setMenuState(null);
                onOpenChat();
                onCloseMobile?.();
              }}
              className="flex cursor-pointer items-center gap-2.5 text-left"
              title="Go to Chat"
            >
              <div
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] text-[1.15rem] shadow-xs"
                style={{
                  background: 'linear-gradient(135deg, #a78bfa 0%, #6d28d9 100%)',
                }}
              >
                🧠
              </div>
              <span className="font-heading text-[1.3rem] font-bold tracking-tight text-black dark:text-white">
                SmartChat AI
              </span>
            </button>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={onToggleTheme}
                title={
                  theme === 'dark' ? 'Switch to Light Mode' : 'Switch to Dark Mode'
                }
                aria-label="Toggle dark or light theme"
                className="flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-slate-200/80 bg-white text-slate-700 transition hover:border-black hover:text-black dark:border-slate-700 dark:bg-slate-800 dark:text-amber-300 dark:hover:border-slate-500 dark:hover:text-amber-200"
              >
                {theme === 'dark' ? (
                  <Sun className="h-4 w-4" />
                ) : (
                  <Moon className="h-4 w-4" />
                )}
              </button>

              <button
                type="button"
                onClick={onCloseMobile}
                className="cursor-pointer rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 hover:text-black dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-white md:hidden"
                aria-label="Close sidebar"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
          </div>

          {/* New Chat Button */}
          <button
            type="button"
            disabled={isStreaming}
            onClick={() => {
              setMenuState(null);
              onNewChat();
              onCloseMobile?.();
            }}
            className="mb-3.5 flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl border border-slate-200/90 bg-white px-3.5 py-2.5 text-sm font-medium text-slate-900 shadow-xs transition hover:border-black hover:bg-slate-50 active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800/90 dark:text-slate-100 dark:hover:border-slate-500 dark:hover:bg-slate-800"
          >
            <span>➕</span>
            <span>New Chat</span>
          </button>

          {/* 1-Click Chat / Tools Switcher */}
          <div className="mb-4 grid grid-cols-2 gap-1.5 rounded-xl border border-slate-200/80 bg-slate-200/50 p-1 dark:border-slate-800 dark:bg-slate-900/80">
            <button
              type="button"
              onClick={() => {
                setMenuState(null);
                onOpenChat();
                onCloseMobile?.();
              }}
              className={`flex cursor-pointer items-center justify-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[0.84rem] font-medium transition ${
                activeView === 'chat'
                  ? 'bg-white text-black shadow-xs dark:bg-slate-800 dark:text-white'
                  : 'text-slate-600 hover:text-black dark:text-slate-400 dark:hover:text-white'
              }`}
            >
              <span>💬</span>
              <span>Chat</span>
            </button>

            <button
              type="button"
              onClick={() => {
                setMenuState(null);
                onOpenTools();
                onCloseMobile?.();
              }}
              className={`flex cursor-pointer items-center justify-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[0.84rem] font-medium transition ${
                activeView === 'tools'
                  ? 'bg-white text-black shadow-xs dark:bg-slate-800 dark:text-white'
                  : 'text-slate-600 hover:text-black dark:text-slate-400 dark:hover:text-white'
              }`}
            >
              <Wrench className="h-3.5 w-3.5 text-violet-600 dark:text-violet-400" />
              <span>Tools</span>
              <span className="rounded-full bg-violet-100 px-1.5 py-0.5 text-[10px] font-semibold text-violet-700 dark:bg-violet-950/80 dark:text-violet-300">
                {activeToolsCount}
              </span>
            </button>
          </div>

          {/* Sidebar Chat Search */}
          <div className="mb-4 flex items-center gap-2.5 rounded-xl border border-slate-200/80 bg-white px-3 py-2.5 shadow-2xs transition focus-within:border-black dark:border-slate-800 dark:bg-slate-900/80 dark:focus-within:border-slate-400">
            <Search className="h-4 w-4 shrink-0 text-slate-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search chats..."
              aria-label="Search conversations"
              className="min-w-0 flex-1 bg-transparent text-sm text-slate-900 placeholder:text-slate-400 dark:text-slate-100 dark:placeholder:text-slate-500"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery('')}
                aria-label="Clear search"
                className="cursor-pointer rounded p-0.5 text-slate-400 hover:text-black dark:hover:text-white"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>

          {/* Scrollable Conversations Area (Pinned + My Conversations) */}
          <div
            onScroll={() => setMenuState(null)}
            className="flex-1 overflow-y-auto pt-1 pr-0.5"
          >
            {filteredThreads.length === 0 ? (
              <div className="px-2 py-6 text-center text-xs text-slate-400 dark:text-slate-500">
                No matching conversations
              </div>
            ) : (
              <>
                {pinnedThreads.length > 0 && (
                  <div className="mb-4">
                    <button
                      type="button"
                      onClick={() => setPinnedExpanded((prev) => !prev)}
                      className="mb-1.5 flex w-full cursor-pointer items-center gap-1 px-1 text-xs font-semibold tracking-wide text-slate-500 hover:text-black dark:text-slate-400 dark:hover:text-white"
                    >
                      <span>Pinned</span>
                      {pinnedExpanded ? (
                        <ChevronDown className="h-3.5 w-3.5" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5" />
                      )}
                    </button>
                    {pinnedExpanded && (
                      <div className="space-y-1">
                        {pinnedThreads.map(renderThreadRow)}
                      </div>
                    )}
                  </div>
                )}

                <div
                  className={`mb-2 px-1 text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 ${
                    pinnedThreads.length > 0 ? 'mt-2' : ''
                  }`}
                >
                  My Conversations
                </div>
                <div className="space-y-1">
                  {regularThreads.map(renderThreadRow)}
                </div>
              </>
            )}
          </div>

          {/* Bottom User Profile & Logout Footer */}
          {user && (
            <div className="mt-3 flex items-center justify-between gap-2 border-t border-slate-200/90 pt-3 dark:border-slate-800">
              <div className="flex min-w-0 items-center gap-2.5">
                <div
                  className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-xs font-bold text-white shadow-xs"
                  style={{
                    background: 'linear-gradient(135deg, #6d28d9 0%, #111827 100%)',
                  }}
                >
                  {getUserInitials(user.name, user.email)}
                </div>
                <div className="min-w-0">
                  <div className="truncate text-[0.85rem] font-semibold text-slate-900 dark:text-slate-100">
                    {user.name}
                  </div>
                  <div className="truncate text-[11px] text-slate-500 dark:text-slate-400">
                    {user.email}
                  </div>
                </div>
              </div>

              <button
                type="button"
                onClick={onLogout}
                disabled={isStreaming}
                title="Sign out"
                aria-label="Sign out"
                className="flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-transparent text-slate-500 transition hover:border-slate-200 hover:bg-white hover:text-red-600 disabled:cursor-not-allowed disabled:opacity-40 dark:text-slate-400 dark:hover:border-slate-700 dark:hover:bg-slate-800 dark:hover:text-red-400"
              >
                <LogOut className="h-4 w-4" />
              </button>
            </div>
          )}
        </div>
      </aside>

      {/* Floating ChatGPT-style "..." Popover Menu (Pin/Unpin, Rename, Delete) */}
      {menuState && (
        <div
          ref={menuRef}
          style={{ top: menuState.top, left: menuState.left }}
          className="fixed z-50 w-44 rounded-2xl border border-slate-200/90 bg-white p-1.5 shadow-xl dark:border-slate-700 dark:bg-slate-900"
        >
          <button
            type="button"
            onClick={() => {
              const { threadId, pinned } = menuState;
              setMenuState(null);
              onPinThread(threadId, !pinned);
            }}
            className="flex w-full cursor-pointer items-center gap-2.5 rounded-xl px-3 py-2 text-left text-sm font-medium text-slate-800 transition hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
          >
            {menuState.pinned ? (
              <>
                <PinOff className="h-4 w-4 text-slate-600 dark:text-slate-400" />
                <span>Unpin</span>
              </>
            ) : (
              <>
                <Pin className="h-4 w-4 text-slate-600 dark:text-slate-400" />
                <span>Pin</span>
              </>
            )}
          </button>

          <button
            type="button"
            onClick={() => {
              const { threadId, title } = menuState;
              setMenuState(null);
              setEditingId(threadId);
              setEditingTitle(title);
            }}
            className="flex w-full cursor-pointer items-center gap-2.5 rounded-xl px-3 py-2 text-left text-sm font-medium text-slate-800 transition hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
          >
            <Pencil className="h-4 w-4 text-slate-600 dark:text-slate-400" />
            <span>Rename</span>
          </button>

          <button
            type="button"
            onClick={() => {
              const { threadId } = menuState;
              setMenuState(null);
              onDeleteThread(threadId);
            }}
            className="flex w-full cursor-pointer items-center gap-2.5 rounded-xl px-3 py-2 text-left text-sm font-medium text-red-600 transition hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/50"
          >
            <Trash2 className="h-4 w-4" />
            <span>Delete</span>
          </button>
        </div>
      )}
    </>
  );
}
