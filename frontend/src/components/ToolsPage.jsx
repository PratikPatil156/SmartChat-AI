import React, { useState } from 'react';
import {
  ArrowLeft,
  Calculator,
  Clock,
  ExternalLink,
  FileText,
  Loader2,
  Palette,
  Search,
  TrendingUp,
  Wrench,
  X,
} from 'lucide-react';

const LOCAL_TOOL_META = {
  duckduckgo_search: {
    title: 'Web search',
    subtitle: 'DuckDuckGo se live web aur today news search karein',
    Icon: Search,
    badgeClass:
      'bg-orange-100/90 text-orange-600 dark:bg-orange-950/60 dark:text-orange-400',
  },
  get_stock_price: {
    title: 'Stock price',
    subtitle: 'Live share market prices aur quotes dekhein',
    Icon: TrendingUp,
    badgeClass:
      'bg-emerald-100/90 text-emerald-600 dark:bg-emerald-950/60 dark:text-emerald-400',
  },
  calculator: {
    title: 'Calculator',
    subtitle: 'Fast mathematical calculations aur hisaab karein',
    Icon: Calculator,
    badgeClass:
      'bg-blue-100/90 text-blue-600 dark:bg-blue-950/60 dark:text-blue-400',
  },
  search_uploaded_documents: {
    title: 'My documents',
    subtitle: 'Uploaded PDF, code files aur images mein dhundein',
    Icon: FileText,
    badgeClass:
      'bg-violet-100/90 text-violet-600 dark:bg-violet-950/60 dark:text-violet-400',
  },
};

const MCP_VISUAL_META = {
  time: {
    Icon: Clock,
    badgeClass:
      'bg-pink-100/90 text-pink-600 dark:bg-pink-950/60 dark:text-pink-400',
  },
  canva: {
    Icon: Palette,
    badgeClass:
      'bg-cyan-100/90 text-cyan-600 dark:bg-cyan-950/60 dark:text-cyan-400',
  },
};

function cleanMcpLabel(label) {
  return String(label || '')
    .replace(/^[^\w\s]+\s*/, '')
    .trim();
}

function ToggleSwitch({ checked, disabled = false, onChange, label }) {
  return (
    <button
      type="button"
      role="switch"
      disabled={disabled}
      aria-checked={checked}
      aria-label={label}
      onClick={onChange}
      className={`relative inline-flex h-6 w-10 shrink-0 items-center rounded-full transition-colors duration-200 disabled:cursor-not-allowed disabled:opacity-60 ${
        checked
          ? 'cursor-pointer bg-violet-600 dark:bg-violet-500'
          : 'cursor-pointer bg-slate-300 dark:bg-slate-600'
      }`}
    >
      <span
        className={`inline-block h-4.5 w-4.5 transform rounded-full bg-white shadow-xs transition-transform duration-200 ${
          checked ? 'translate-x-4.5' : 'translate-x-1'
        }`}
      />
    </button>
  );
}

export default function ToolsPage({
  localTools,
  mcpCatalog,
  enabledLocal,
  enabledMcp,
  mcpStatus,
  connectingMcpKey,
  onToggleLocal,
  onToggleMcp,
  onBackToChat,
}) {
  const [searchQuery, setSearchQuery] = useState('');
  const [activeTab, setActiveTab] = useState('all'); // 'all' | 'local' | 'mcp'

  const q = searchQuery.trim().toLowerCase();
  const mcpEntries = Object.entries(mcpCatalog || {});

  const visibleLocalTools = localTools.filter((t) => {
    if (activeTab === 'mcp') return false;
    const meta = LOCAL_TOOL_META[t.name] || {
      title: t.name,
      subtitle: t.description,
    };
    if (!q) return true;
    return (
      meta.title.toLowerCase().includes(q) ||
      meta.subtitle.toLowerCase().includes(q) ||
      t.name.toLowerCase().includes(q)
    );
  });

  const visibleMcpEntries = mcpEntries.filter(([key, info]) => {
    if (activeTab === 'local') return false;
    if (!q) return true;
    const label = cleanMcpLabel(info.label);
    return (
      label.toLowerCase().includes(q) ||
      (info.description || '').toLowerCase().includes(q) ||
      key.toLowerCase().includes(q)
    );
  });

  const activeCount = enabledLocal.length + enabledMcp.length;

  return (
    <div className="flex-1 overflow-y-auto bg-white dark:bg-[#0b0f17]">
      <div className="mx-auto w-full max-w-5xl px-5 py-8 sm:px-10">
        {/* Top Bar: ChatGPT Plugins-style Heading + Search + Back Button */}
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-3">
              <h1 className="font-heading text-3xl font-bold tracking-tight text-black dark:text-white">
                Tools
              </h1>
              <span className="rounded-full bg-violet-100 px-3 py-0.5 text-xs font-semibold text-violet-700 dark:bg-violet-950/80 dark:text-violet-300">
                {activeCount} active
              </span>
            </div>
            <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
              Enable or disable local AI tools and connected MCP servers
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex flex-1 items-center gap-2 rounded-full border border-slate-200 bg-white px-3.5 py-2 shadow-2xs transition focus-within:border-black dark:border-slate-700 dark:bg-slate-900 dark:focus-within:border-white sm:w-64 sm:flex-initial">
              <Search className="h-4 w-4 shrink-0 text-slate-400" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search tools"
                aria-label="Search tools"
                className="min-w-0 flex-1 bg-transparent text-sm text-slate-900 placeholder:text-slate-400 dark:text-slate-100 dark:placeholder:text-slate-500"
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery('')}
                  aria-label="Clear tool search"
                  className="cursor-pointer rounded-full p-0.5 text-slate-400 hover:text-black dark:hover:text-white"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>

            <button
              type="button"
              onClick={onBackToChat}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-black px-4 py-2 text-xs font-semibold text-white transition hover:bg-slate-800 dark:bg-white dark:text-black dark:hover:bg-slate-200"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              <span>Back to Chat</span>
            </button>
          </div>
        </div>

        {/* Category Filter Tabs (ChatGPT Plugins | Skills style) */}
        <div className="mt-6 flex flex-wrap items-center gap-2">
          {[
            { id: 'all', label: 'All Tools' },
            { id: 'local', label: `Local Tools (${localTools.length})` },
            { id: 'mcp', label: `MCP Servers (${mcpEntries.length})` },
          ].map((tab) => {
            const isSelected = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`cursor-pointer rounded-full px-4 py-1.5 text-sm font-medium transition ${
                  isSelected
                    ? 'bg-slate-100 text-black shadow-2xs ring-1 ring-slate-200 dark:bg-slate-800 dark:text-white dark:ring-slate-700'
                    : 'text-slate-500 hover:bg-slate-50 hover:text-black dark:text-slate-400 dark:hover:bg-slate-900 dark:hover:text-white'
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        {/* Empty Search State */}
        {visibleLocalTools.length === 0 && visibleMcpEntries.length === 0 ? (
          <div className="mt-12 rounded-2xl border border-dashed border-slate-200 py-12 text-center text-sm text-slate-400 dark:border-slate-800 dark:text-slate-500">
            No matching tools found for &ldquo;{searchQuery}&rdquo;
          </div>
        ) : (
          <div className="mt-7 space-y-8">
            {/* Local Tools 2-Column Grid */}
            {visibleLocalTools.length > 0 && (
              <section>
                <h2 className="mb-3.5 font-heading text-base font-semibold text-slate-900 dark:text-slate-100">
                  Local Tools
                </h2>
                <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
                  {visibleLocalTools.map((t) => {
                    const meta = LOCAL_TOOL_META[t.name] || {
                      title: t.name,
                      subtitle: t.description,
                      Icon: Wrench,
                      badgeClass:
                        'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300',
                    };
                    const ToolIcon = meta.Icon;
                    const checked = enabledLocal.includes(t.name);

                    return (
                      <div
                        key={t.name}
                        className="flex items-center justify-between gap-4 rounded-2xl border border-slate-200/80 bg-white p-4 transition hover:border-slate-300 hover:shadow-xs dark:border-slate-800 dark:bg-slate-900/60 dark:hover:border-slate-700"
                      >
                        <div className="flex min-w-0 items-center gap-3.5">
                          <div
                            className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${meta.badgeClass}`}
                          >
                            <ToolIcon className="h-5 w-5" />
                          </div>
                          <div className="min-w-0">
                            <div className="truncate text-[0.95rem] font-semibold text-slate-900 dark:text-slate-100">
                              {meta.title}
                            </div>
                            <div className="mt-0.5 line-clamp-1 text-xs text-slate-500 dark:text-slate-400">
                              {meta.subtitle}
                            </div>
                          </div>
                        </div>

                        <ToggleSwitch
                          checked={checked}
                          onChange={() => onToggleLocal(t.name)}
                          label={`Toggle ${meta.title}`}
                        />
                      </div>
                    );
                  })}
                </div>
              </section>
            )}

            {/* MCP Servers 2-Column Grid */}
            {visibleMcpEntries.length > 0 && (
              <section>
                <h2 className="mb-3.5 font-heading text-base font-semibold text-slate-900 dark:text-slate-100">
                  MCP Servers
                </h2>
                <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
                  {visibleMcpEntries.map(([key, info]) => {
                    const checked = enabledMcp.includes(key);
                    const stat = mcpStatus?.[key];
                    const isConnecting = Boolean(stat?.connecting) || connectingMcpKey === key;
                    const authUrl = stat?.auth_url;
                    const isConnected = checked && !isConnecting && (stat ? stat.ok : true);
                    const hasError = Boolean(!isConnecting && stat && !stat.ok && stat.error);
                    const label = cleanMcpLabel(info.label);
                    const visual = MCP_VISUAL_META[key] || {
                      Icon: Wrench,
                      badgeClass:
                        'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300',
                    };
                    const McpIcon = visual.Icon;

                    let statusText = info.description || 'Click toggle to connect';
                    if (isConnecting) {
                      statusText = authUrl
                        ? 'Click Sign In below to authorize Canva'
                        : key === 'canva'
                        ? 'Starting Canva authorization...'
                        : 'Connecting...';
                    } else if (hasError) {
                      statusText = stat.error || 'Connection failed — toggle ON to retry';
                    } else if (checked && isConnected) {
                      statusText = `${stat?.count ?? 0} tools, connected`;
                    }

                    return (
                      <div
                        key={key}
                        title={hasError ? stat.error : info.description}
                        className="flex flex-col justify-between gap-3 rounded-2xl border border-slate-200/80 bg-white p-4 transition hover:border-slate-300 hover:shadow-xs dark:border-slate-800 dark:bg-slate-900/60 dark:hover:border-slate-700"
                      >
                        <div className="flex items-center justify-between gap-4">
                          <div className="flex min-w-0 items-center gap-3.5">
                            <div
                              className={`relative flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${visual.badgeClass}`}
                            >
                              {isConnecting ? (
                                <Loader2 className="h-5 w-5 animate-spin" />
                              ) : (
                                <McpIcon className="h-5 w-5" />
                              )}
                              <span
                                className={`absolute -bottom-0.5 -right-0.5 h-3 w-3 rounded-full ring-2 ring-white dark:ring-slate-900 ${
                                  isConnecting
                                    ? 'bg-amber-400 animate-pulse'
                                    : isConnected
                                    ? 'bg-emerald-500'
                                    : hasError
                                    ? 'bg-red-500'
                                    : 'bg-slate-400'
                                }`}
                              />
                            </div>
                            <div className="min-w-0">
                              <div className="truncate text-[0.95rem] font-semibold text-slate-900 dark:text-slate-100">
                                {label}
                              </div>
                              <div
                                className={`mt-0.5 line-clamp-1 text-xs ${
                                  hasError
                                    ? 'text-red-500 dark:text-red-400'
                                    : 'text-slate-500 dark:text-slate-400'
                                }`}
                              >
                                {statusText}
                              </div>
                            </div>
                          </div>

                          <ToggleSwitch
                            checked={checked}
                            onChange={() => onToggleMcp(key)}
                            label={`Toggle ${label}`}
                          />
                        </div>

                        {isConnecting && authUrl && (
                          <a
                            href={authUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex w-fit items-center gap-1.5 rounded-full bg-black px-3.5 py-1.5 text-xs font-semibold text-white transition hover:bg-slate-800 dark:bg-white dark:text-black dark:hover:bg-slate-200"
                          >
                            <span>Open {label} Sign-In</span>
                            <ExternalLink className="h-3.5 w-3.5" />
                          </a>
                        )}
                      </div>
                    );
                  })}
                </div>
              </section>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
