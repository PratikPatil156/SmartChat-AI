import React, { useEffect, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  Check,
  Copy,
  Download,
  ExternalLink,
  Loader2,
  Pencil,
  RotateCcw,
  Volume2,
  VolumeX,
} from 'lucide-react';

function extractTextFromChildren(node) {
  if (typeof node === 'string' || typeof node === 'number') {
    return String(node);
  }
  if (Array.isArray(node)) {
    return node.map(extractTextFromChildren).join('');
  }
  if (React.isValidElement(node) && node.props) {
    return extractTextFromChildren(node.props.children);
  }
  return '';
}

function extractImageUrls(text) {
  if (!text) return [];
  const regex = /https?:\/\/[^\s)>"']+\.(?:png|jpe?g|webp|gif)(?:\?[^\s)<"']*)?/gi;
  const matches = text.match(regex) || [];
  return Array.from(new Set(matches));
}

function ExportedImageCard({ url }) {
  const [failed, setFailed] = useState(false);

  if (failed) return null;

  return (
    <div className="my-2.5 inline-block max-w-full overflow-hidden rounded-2xl border border-slate-200 bg-slate-50/80 p-2 shadow-xs dark:border-slate-700 dark:bg-slate-900/70">
      <img
        src={url}
        alt="Exported design preview"
        onError={() => setFailed(true)}
        className="max-h-[420px] w-auto max-w-full rounded-xl object-contain"
      />
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 px-1 text-xs">
        <span className="font-medium text-slate-500 dark:text-slate-400">
          🖼️ Design Preview
        </span>
        <div className="flex items-center gap-2">
          <a
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            download
            className="inline-flex items-center gap-1 rounded-lg bg-black px-2.5 py-1 font-medium text-white transition hover:bg-slate-800 dark:bg-white dark:text-black dark:hover:bg-slate-200"
          >
            <Download className="h-3.5 w-3.5" />
            <span>Open / Save</span>
          </a>
        </div>
      </div>
    </div>
  );
}

function PreCodeBlock({ children }) {
  const [copied, setCopied] = useState(false);

  const codeChild = React.Children.toArray(children).find((child) =>
    React.isValidElement(child)
  );
  const className = codeChild?.props?.className || '';
  const match = /language-(\w+)/.exec(className);
  const codeText = extractTextFromChildren(children).replace(/\n$/, '');

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(codeText);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div className="my-3 overflow-hidden rounded-xl border border-slate-200 bg-[#0f172a] text-slate-100 shadow-xs dark:border-slate-700">
      <div
        data-code-toolbar="true"
        className="flex items-center justify-between border-b border-slate-800 bg-slate-900/90 px-3.5 py-1.5 text-xs text-slate-300"
      >
        <span className="font-mono text-[11px] uppercase tracking-wider text-slate-400">
          {match ? match[1] : 'code'}
        </span>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex cursor-pointer items-center gap-1 rounded-md px-2 py-0.5 text-[11px] text-slate-300 transition hover:bg-slate-800 hover:text-white"
        >
          {copied ? (
            <>
              <Check className="h-3.5 w-3.5 text-emerald-400" />
              <span>Copied</span>
            </>
          ) : (
            <>
              <Copy className="h-3.5 w-3.5" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>
      <pre className="overflow-x-auto p-3.5 font-mono text-[0.84rem] leading-relaxed text-slate-100">
        {children}
      </pre>
    </div>
  );
}

function renderWithLineBreaks(node) {
  if (typeof node === 'string') {
    if (!/<br\s*\/?>/i.test(node)) {
      return node;
    }
    const parts = node.split(/<br\s*\/?>/gi);
    return parts.map((part, idx) => (
      <React.Fragment key={idx}>
        {part}
        {idx < parts.length - 1 ? <br /> : null}
      </React.Fragment>
    ));
  }
  if (Array.isArray(node)) {
    return node.map((child, idx) => (
      <React.Fragment key={idx}>{renderWithLineBreaks(child)}</React.Fragment>
    ));
  }
  if (React.isValidElement(node)) {
    if (node.type === 'code' || node.type === 'pre') {
      return node;
    }
    if (node.props && node.props.children !== undefined) {
      return React.cloneElement(node, {
        ...node.props,
        children: renderWithLineBreaks(node.props.children),
      });
    }
  }
  return node;
}

function TableWrapper({ children }) {
  return (
    <div className="my-3 w-full overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-700">
      <table className="w-full border-collapse text-left text-[0.88rem]">
        {children}
      </table>
    </div>
  );
}

function ToolCallBox({ tool }) {
  const isRunning = tool.status === 'running';

  return (
    <div className="mb-2 inline-flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-700 dark:border-slate-700 dark:bg-slate-800/80 dark:text-slate-200">
      {isRunning ? (
        <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-black dark:text-white" />
      ) : (
        <Check className="h-3.5 w-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
      )}
      <span>{tool.label}</span>
    </div>
  );
}

function buildCleanClipboardHtml(rootEl) {
  const clone = rootEl.cloneNode(true);
  // Remove UI-only code toolbars & buttons
  clone.querySelectorAll('[data-code-toolbar="true"], button').forEach((el) => el.remove());
  clone.querySelectorAll('table').forEach((table) => {
    table.setAttribute('border', '1');
    table.style.borderCollapse = 'collapse';
    table.style.width = '100%';
  });
  clone.querySelectorAll('th, td').forEach((cell) => {
    cell.style.border = '1px solid #cbd5e1';
    cell.style.padding = '6px 10px';
    cell.style.verticalAlign = 'top';
    cell.style.textAlign = 'left';
  });
  clone.querySelectorAll('th').forEach((th) => {
    th.style.backgroundColor = '#f8fafc';
    th.style.fontWeight = '600';
  });
  return `<div>${clone.innerHTML}</div>`;
}

function nodeToPlainText(node) {
  if (!node) return '';
  if (node.nodeType === Node.TEXT_NODE) {
    return node.textContent || '';
  }
  if (node.nodeType !== Node.ELEMENT_NODE) {
    return '';
  }
  if (node.dataset?.codeToolbar === 'true') return '';
  const tag = node.tagName.toLowerCase();
  if (tag === 'button' || tag === 'svg') return '';
  if (tag === 'br') return '\n';
  if (tag === 'hr') return '\n---\n';

  if (tag === 'pre') {
    const codeEl = node.querySelector('code');
    const codeText = (codeEl ? codeEl.textContent : node.textContent) || '';
    return `\n${codeText.trimEnd()}\n\n`;
  }

  if (tag === 'table') {
    const rows = Array.from(node.querySelectorAll('tr'));
    const formattedRows = rows.map((tr, rIdx) => {
      const cells = Array.from(tr.children).map((cell) =>
        nodeToPlainText(cell)
          .replace(/\n{2,}/g, '\n')
          .trim()
      );
      if (rIdx === 0 && tr.querySelector('th')) {
        return cells.join('  |  ');
      }
      if (cells.length === 2) {
        const [col1, col2] = cells;
        return col2.includes('\n') ? `${col1}:\n${col2}` : `${col1}: ${col2}`;
      }
      return cells.join('  |  ');
    });
    return `\n${formattedRows.join('\n\n')}\n\n`;
  }

  if (tag === 'ul' || tag === 'ol') {
    const items = Array.from(node.children).filter(
      (el) => el.tagName?.toLowerCase() === 'li'
    );
    const lines = items.map((li, idx) => {
      const prefix = tag === 'ol' ? `${idx + 1}. ` : '• ';
      return `${prefix}${nodeToPlainText(li).trim()}`;
    });
    return `\n${lines.join('\n')}\n\n`;
  }

  const inner = Array.from(node.childNodes).map(nodeToPlainText).join('');
  if (['h1', 'h2', 'h3', 'h4', 'p', 'blockquote'].includes(tag)) {
    return `${inner.trim()}\n\n`;
  }
  return inner;
}

function buildCleanPlainText(rootEl) {
  return nodeToPlainText(rootEl)
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

export default function ChatMessage({
  message,
  canRegenerate = false,
  onRegenerate,
  canEdit = false,
  onEditQuestion,
  isSpeaking = false,
  onToggleSpeak,
}) {
  const [answerCopied, setAnswerCopied] = useState(false);
  const [isEditing, setIsEditing] = useState(false);
  const [draftText, setDraftText] = useState(message.content || '');
  const editTextareaRef = useRef(null);
  const markdownRef = useRef(null);

  const isUser = message.role === 'user';
  const imageNames = new Set((message.images || []).map((img) => img.filename));
  const nonImageFiles = (message.attached_files || []).filter(
    (name) => !imageNames.has(name)
  );
  const hasRunningTool = (message.tools || []).some(
    (t) => t.status === 'running'
  );
  const inlineImageUrls =
    !isUser && !message.isStreaming ? extractImageUrls(message.content) : [];

  useEffect(() => {
    if (isEditing && editTextareaRef.current) {
      const el = editTextareaRef.current;
      el.focus();
      el.style.height = 'auto';
      el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
    }
  }, [isEditing]);

  const handleCopyAnswer = async () => {
    if (!message.content) return;
    try {
      const plainFallback = message.content
        .replace(/<br\s*\/?>/gi, '\n')
        .replace(/^#{1,6}\s+/gm, '')
        .replace(/\*\*([^*]+)\*\*/g, '$1')
        .replace(/\*([^*]+)\*/g, '$1')
        .trim();

      const rootEl = markdownRef.current;
      const cleanPlain = rootEl ? buildCleanPlainText(rootEl) : plainFallback;
      const cleanHtml = rootEl ? buildCleanClipboardHtml(rootEl) : null;

      if (cleanHtml && typeof ClipboardItem !== 'undefined' && navigator.clipboard?.write) {
        await navigator.clipboard.write([
          new ClipboardItem({
            'text/plain': new Blob([cleanPlain], { type: 'text/plain' }),
            'text/html': new Blob([cleanHtml], { type: 'text/html' }),
          }),
        ]);
      } else {
        await navigator.clipboard.writeText(cleanPlain);
      }
      setAnswerCopied(true);
      setTimeout(() => setAnswerCopied(false), 1800);
    } catch {
      try {
        await navigator.clipboard.writeText(message.content);
        setAnswerCopied(true);
        setTimeout(() => setAnswerCopied(false), 1800);
      } catch {
        // ignore clipboard errors
      }
    }
  };

  const handleStartEdit = () => {
    setDraftText(message.content || '');
    setIsEditing(true);
  };

  const handleSaveEdit = () => {
    const trimmed = draftText.trim();
    if (!trimmed) return;
    setIsEditing(false);
    if (trimmed !== (message.content || '').trim()) {
      onEditQuestion?.(trimmed);
    }
  };

  /* User question aligned RIGHT */
  if (isUser) {
    return (
      <div className="group/user flex w-full items-start justify-end gap-3 py-2">
        <div className="flex max-w-[80%] flex-col items-end gap-2 sm:max-w-[68%]">
          {message.images && message.images.length > 0 && (
            <div className="flex flex-wrap justify-end gap-2">
              {message.images.map((img, idx) => (
                <div
                  key={`${img.filename}-${idx}`}
                  className="overflow-hidden rounded-xl border border-slate-200 bg-slate-50 p-1.5 shadow-xs dark:border-slate-700 dark:bg-slate-800"
                >
                  <img
                    src={img.data_url}
                    alt={img.filename}
                    className="max-h-60 max-w-[260px] rounded-lg object-contain"
                  />
                  <div className="mt-1 max-w-[260px] truncate px-1 text-[11px] text-slate-500 dark:text-slate-400">
                    🖼️ {img.filename}
                  </div>
                </div>
              ))}
            </div>
          )}

          {nonImageFiles.length > 0 && (
            <div className="flex flex-wrap justify-end gap-1.5">
              {nonImageFiles.map((fname, idx) => (
                <span
                  key={`${fname}-${idx}`}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
                >
                  📎 {fname}
                </span>
              ))}
            </div>
          )}

          {isEditing ? (
            <div className="w-full min-w-[260px] rounded-2xl border border-black bg-white p-3 shadow-sm dark:border-slate-500 dark:bg-slate-900 sm:min-w-[360px]">
              <textarea
                ref={editTextareaRef}
                value={draftText}
                rows={2}
                onChange={(e) => {
                  setDraftText(e.target.value);
                  e.target.style.height = 'auto';
                  e.target.style.height = `${Math.min(e.target.scrollHeight, 220)}px`;
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    handleSaveEdit();
                  } else if (e.key === 'Escape') {
                    e.preventDefault();
                    setIsEditing(false);
                  }
                }}
                className="w-full resize-none bg-transparent text-[0.95rem] leading-relaxed text-slate-900 focus:outline-none dark:text-slate-100"
              />
              <div className="mt-2.5 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setIsEditing(false)}
                  className="cursor-pointer rounded-lg border border-slate-200 px-3 py-1 text-xs font-medium text-slate-600 transition hover:bg-slate-100 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={!draftText.trim()}
                  onClick={handleSaveEdit}
                  className="cursor-pointer rounded-lg bg-black px-3 py-1 text-xs font-medium text-white transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-40 dark:bg-white dark:text-black dark:hover:bg-slate-200"
                >
                  Save &amp; Send
                </button>
              </div>
            </div>
          ) : (
            message.content && (
              <div className="flex items-center gap-1.5">
                {canEdit && onEditQuestion && (
                  <button
                    type="button"
                    onClick={handleStartEdit}
                    title="Edit question"
                    aria-label="Edit question"
                    className="flex h-7 w-7 shrink-0 cursor-pointer items-center justify-center rounded-lg text-slate-400 opacity-100 transition hover:bg-slate-100 hover:text-black dark:hover:bg-slate-800 dark:hover:text-white md:opacity-0 md:group-hover/user:opacity-100"
                  >
                    <Pencil className="h-3.5 w-3.5" />
                  </button>
                )}
                <div className="whitespace-pre-wrap break-words rounded-2xl rounded-tr-xs border border-slate-200/80 bg-[#f4f4f5] px-4 py-2.5 text-[0.95rem] leading-relaxed text-slate-900 shadow-2xs dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100">
                  {message.content}
                </div>
              </div>
            )
          )}
        </div>

        <div
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-white text-lg shadow-xs dark:border-slate-700 dark:bg-slate-800"
          aria-label="User avatar"
        >
          🧑‍💻
        </div>
      </div>
    );
  }

  /* Assistant result aligned LEFT */
  return (
    <div className="group/msg flex w-full items-start justify-start gap-3.5 py-2.5">
      <div
        className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-lg shadow-xs dark:border-slate-700 dark:bg-slate-800"
        aria-label="Assistant avatar"
      >
        🧠
      </div>

      <div className="min-w-0 max-w-[92%] flex-1 pt-0.5 sm:max-w-[88%]">
        {/* Status message while reading files / analyzing image */}
        {message.statusText && (
          <div className="mb-2.5 inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-black dark:text-white" />
            <span>{message.statusText}</span>
          </div>
        )}

        {/* Warnings during ingestion */}
        {message.warnings &&
          message.warnings.map((w, i) => (
            <div
              key={i}
              className="mb-2.5 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-300"
            >
              ⚠️ {w}
            </div>
          ))}

        {/* Tool execution pills */}
        {message.tools && message.tools.length > 0 && (
          <div className="mb-1 flex flex-wrap gap-1.5">
            {message.tools.map((tool) => (
              <ToolCallBox key={tool.id} tool={tool} />
            ))}
          </div>
        )}

        {/* Main Markdown Answer */}
        {message.content ? (
          <>
            <div ref={markdownRef} className="markdown-body">
              <ReactMarkdown
                remarkPlugins={[remarkGfm]}
                components={{
                  pre: PreCodeBlock,
                  table: TableWrapper,
                  td: ({ children }) => <td>{renderWithLineBreaks(children)}</td>,
                  th: ({ children }) => <th>{renderWithLineBreaks(children)}</th>,
                  p: ({ children }) => <p>{renderWithLineBreaks(children)}</p>,
                  li: ({ children }) => <li>{renderWithLineBreaks(children)}</li>,
                  blockquote: ({ children }) => (
                    <blockquote>{renderWithLineBreaks(children)}</blockquote>
                  ),
                  img: ({ src, alt }) =>
                    inlineImageUrls.includes(src) ? null : (
                      <img
                        src={src}
                        alt={alt || 'Generated image'}
                        className="my-2.5 max-h-[420px] max-w-full rounded-xl border border-slate-200 object-contain dark:border-slate-700"
                      />
                    ),
                  a: ({ href, children }) => {
                    const text = extractTextFromChildren(children);
                    const isLongPresigned =
                      typeof href === 'string' &&
                      href.includes('export-download.canva.com') &&
                      text.startsWith('http');
                    return (
                      <a
                        href={href}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 break-all underline underline-offset-2"
                      >
                        <span>
                          {isLongPresigned ? 'Download Canva Export' : children}
                        </span>
                        <ExternalLink className="inline h-3 w-3 shrink-0" />
                      </a>
                    );
                  },
                }}
              >
                {message.content}
              </ReactMarkdown>
            </div>

            {inlineImageUrls.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-3">
                {inlineImageUrls.map((url) => (
                  <ExportedImageCard key={url} url={url} />
                ))}
              </div>
            )}
          </>
        ) : message.isStreaming && !message.statusText && !hasRunningTool ? (
          <div className="flex items-center gap-1.5 py-2 text-slate-400">
            <span className="h-2 w-2 animate-bounce rounded-full bg-slate-400 [animation-delay:-0.3s]" />
            <span className="h-2 w-2 animate-bounce rounded-full bg-slate-400 [animation-delay:-0.15s]" />
            <span className="h-2 w-2 animate-bounce rounded-full bg-slate-400" />
          </div>
        ) : null}

        {/* Copy, Listen (TTS), & Regenerate Action Bar */}
        {!message.isStreaming && (message.content || message.error) && (
          <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-slate-500 dark:text-slate-400">
            {message.content && (
              <>
                <button
                  type="button"
                  onClick={handleCopyAnswer}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-2 py-1 transition hover:bg-slate-100 hover:text-black dark:hover:bg-slate-800 dark:hover:text-white"
                  title="Copy response"
                >
                  {answerCopied ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
                      <span className="text-emerald-600 dark:text-emerald-400">
                        Copied
                      </span>
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      <span>Copy</span>
                    </>
                  )}
                </button>

                {onToggleSpeak && (
                  <button
                    type="button"
                    onClick={onToggleSpeak}
                    className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-2 py-1 transition ${
                      isSpeaking
                        ? 'bg-slate-200/80 font-medium text-black dark:bg-slate-800 dark:text-white'
                        : 'hover:bg-slate-100 hover:text-black dark:hover:bg-slate-800 dark:hover:text-white'
                    }`}
                    title={isSpeaking ? 'Stop reading aloud' : 'Read aloud (Hindi / English)'}
                  >
                    {isSpeaking ? (
                      <>
                        <VolumeX className="h-3.5 w-3.5 text-red-500 dark:text-red-400" />
                        <span>Stop</span>
                      </>
                    ) : (
                      <>
                        <Volume2 className="h-3.5 w-3.5" />
                        <span>Listen</span>
                      </>
                    )}
                  </button>
                )}
              </>
            )}

            {canRegenerate && onRegenerate && (
              <button
                type="button"
                onClick={onRegenerate}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-2 py-1 transition hover:bg-slate-100 hover:text-black dark:hover:bg-slate-800 dark:hover:text-white"
                title="Regenerate response"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                <span>Regenerate</span>
              </button>
            )}
          </div>
        )}

        {/* Error Alert */}
        {message.error && (
          <div className="mt-2.5 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
            {message.isRateLimit ? '⚠️ ' : '❌ '}
            {message.error}
          </div>
        )}
      </div>
    </div>
  );
}
