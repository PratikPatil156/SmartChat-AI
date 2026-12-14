import React, { useState } from 'react';
import { Check, Menu, Moon, Sun, X } from 'lucide-react';

const FEATURE_CARDS = [
  {
    title: 'Chat with documents',
    description: 'Upload PDFs and code, then ask questions about them.',
  },
  {
    title: 'Images and voice',
    description: 'Share a picture or speak your question, powered by Groq.',
  },
  {
    title: 'Multiple models',
    description: 'Fast answers from models running on Groq.',
  },
  {
    title: 'Tools built in',
    description: 'Web search, stock prices, calculator and document search.',
  },
  {
    title: 'MCP plugins',
    description: 'Connect outside services, starting with Time & Timezone.',
  },
  {
    title: 'Secure sign in',
    description: 'JWT sessions with a 6-digit email OTP.',
  },
];

const TECH_STACK = ['React', 'FastAPI', 'LangGraph', 'Groq', 'PostgreSQL'];

export default function LandingPage({ onOpenAuth, theme, onToggleTheme }) {
  const [heroQuestion, setHeroQuestion] = useState('');
  const [footerQuestion, setFooterQuestion] = useState('');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const scrollToSection = (id) => {
    setMobileMenuOpen(false);
    const el = document.getElementById(id);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  const handleQuickStart = (e) => {
    e.preventDefault();
    onOpenAuth('register');
  };

  return (
    <div className="min-h-screen w-full overflow-x-hidden bg-white text-slate-900 dark:bg-[#0b0f17] dark:text-slate-100">
      {/* Top Navbar (No GitHub link) */}
      <header className="sticky top-0 z-30 border-b border-slate-100 bg-white/90 backdrop-blur-md dark:border-slate-800/80 dark:bg-[#0b0f17]/90">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5 sm:px-6 lg:px-8">
          {/* Brand */}
          <a
            href="#top"
            onClick={(e) => {
              e.preventDefault();
              window.scrollTo({ top: 0, behavior: 'smooth' });
            }}
            className="flex shrink-0 items-center gap-1 font-heading text-lg font-bold tracking-tight sm:text-xl"
          >
            <span className="text-slate-900 dark:text-white">SmartChat</span>
            <span className="text-[#7c3aed] dark:text-violet-400">AI</span>
          </a>

          {/* Tablet & Desktop Navigation */}
          <nav className="hidden items-center gap-5 md:flex lg:gap-7">
            <button
              type="button"
              onClick={() => scrollToSection('features')}
              className="cursor-pointer text-sm font-medium text-slate-600 transition hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
            >
              Features
            </button>
            <button
              type="button"
              onClick={() => scrollToSection('tools')}
              className="cursor-pointer text-sm font-medium text-slate-600 transition hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
            >
              Tools
            </button>
            <button
              type="button"
              onClick={() => onOpenAuth('login')}
              className="cursor-pointer text-sm font-medium text-slate-700 transition hover:text-slate-950 dark:text-slate-200 dark:hover:text-white"
            >
              Sign in
            </button>
            <button
              type="button"
              onClick={onToggleTheme}
              title={theme === 'dark' ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
              aria-label="Toggle theme"
              className="flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 transition hover:border-slate-300 hover:text-black dark:border-slate-700 dark:bg-slate-800 dark:text-amber-300"
            >
              {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            <button
              type="button"
              onClick={() => onOpenAuth('register')}
              className="cursor-pointer rounded-lg bg-[#7c3aed] px-4 py-2 text-sm font-semibold text-white shadow-xs transition hover:bg-[#6d28d9] active:scale-[0.98]"
            >
              Get started
            </button>
          </nav>

          {/* Mobile Action Controls */}
          <div className="flex items-center gap-2 md:hidden">
            <button
              type="button"
              onClick={onToggleTheme}
              aria-label="Toggle theme"
              className="flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 dark:border-slate-700 dark:bg-slate-800 dark:text-amber-300"
            >
              {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            <button
              type="button"
              onClick={() => onOpenAuth('register')}
              className="cursor-pointer rounded-lg bg-[#7c3aed] px-3 py-1.5 text-xs font-semibold text-white shadow-xs transition hover:bg-[#6d28d9]"
            >
              Get started
            </button>
            <button
              type="button"
              onClick={() => setMobileMenuOpen((prev) => !prev)}
              aria-label="Toggle navigation menu"
              className="flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
            >
              {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </div>

        {/* Mobile Dropdown Menu */}
        {mobileMenuOpen && (
          <div className="border-t border-slate-100 bg-white px-4 py-3 dark:border-slate-800 dark:bg-[#0b0f17] md:hidden">
            <div className="flex flex-col gap-2">
              <button
                type="button"
                onClick={() => scrollToSection('features')}
                className="w-full cursor-pointer rounded-lg px-3 py-2 text-left text-sm font-medium text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-800"
              >
                Features
              </button>
              <button
                type="button"
                onClick={() => scrollToSection('tools')}
                className="w-full cursor-pointer rounded-lg px-3 py-2 text-left text-sm font-medium text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-800"
              >
                Tools
              </button>
              <button
                type="button"
                onClick={() => {
                  setMobileMenuOpen(false);
                  onOpenAuth('login');
                }}
                className="w-full cursor-pointer rounded-lg border border-slate-200 px-3 py-2 text-center text-sm font-semibold text-slate-800 hover:bg-slate-50 dark:border-slate-700 dark:text-white dark:hover:bg-slate-800"
              >
                Sign in
              </button>
            </div>
          </div>
        )}
      </header>

      {/* Hero Section with Soft Lavender Wash */}
      <section
        id="top"
        className="bg-gradient-to-b from-[#f3efff] via-[#f7f4ff] to-white pb-12 pt-10 dark:from-[#161030] dark:via-[#0f1324] dark:to-[#0b0f17] sm:pb-16 sm:pt-14 lg:pb-20 lg:pt-16"
      >
        <div className="mx-auto grid max-w-6xl grid-cols-1 items-center gap-10 px-4 sm:px-6 lg:grid-cols-12 lg:gap-10 lg:px-8">
          {/* Left Hero Copy */}
          <div className="text-center lg:col-span-6 lg:text-left">
            <h1 className="font-heading text-3xl font-extrabold leading-[1.12] tracking-tight text-[#111827] dark:text-white sm:text-5xl lg:text-[3.35rem]">
              Stop switching
              <br />
              tabs.{' '}
              <span className="text-[#7c3aed] dark:text-violet-400">
                Just ask.
              </span>
            </h1>

            <p className="mx-auto mt-4 max-w-lg text-sm leading-relaxed text-slate-600 dark:text-slate-300 sm:mt-5 sm:text-base lg:mx-0">
              Upload a PDF, share a photo or just speak. SmartChat AI finds the
              right tool and gets you the answer.
            </p>

            <div className="mt-6 flex flex-col items-center justify-center gap-3 sm:mt-7 sm:flex-row lg:justify-start">
              <button
                type="button"
                onClick={() => onOpenAuth('register')}
                className="w-full cursor-pointer rounded-lg bg-[#7c3aed] px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-[#6d28d9] active:scale-[0.99] sm:w-auto"
              >
                Start chatting
              </button>
              <button
                type="button"
                onClick={() => scrollToSection('features')}
                className="w-full cursor-pointer rounded-lg border border-slate-200 bg-white px-5 py-2.5 text-sm font-semibold text-slate-800 shadow-2xs transition hover:border-slate-300 hover:bg-slate-50 sm:w-auto dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100 dark:hover:border-slate-600"
              >
                See what it can do
              </button>
            </div>
          </div>

          {/* Right Interactive Chat Preview Card */}
          <div className="lg:col-span-6">
            <div className="mx-auto w-full max-w-lg rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xl shadow-violet-950/5 dark:border-slate-800 dark:bg-[#111827] dark:shadow-none sm:p-5">
              {/* User Question Bubble */}
              <div className="flex justify-end">
                <div className="max-w-[85%] rounded-2xl rounded-tr-xs bg-[#7c3aed] px-4 py-2.5 text-xs leading-relaxed text-white shadow-xs sm:text-[13px]">
                  How should I prepare for a Python developer interview?
                </div>
              </div>

              {/* Tool Pill */}
              <div className="mt-4">
                <span className="inline-flex items-center gap-1 rounded-md border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-medium text-emerald-700 dark:border-emerald-900/60 dark:bg-emerald-950/50 dark:text-emerald-300">
                  <Check className="h-3 w-3" />
                  <span>Web Search</span>
                </span>
              </div>

              {/* Assistant Answer Preview */}
              <div className="mt-3 space-y-2.5 text-xs text-slate-700 dark:text-slate-200 sm:text-[13px]">
                <p>
                  Here is a simple <strong className="font-semibold text-slate-900 dark:text-white">3-step plan:</strong>
                </p>
                <div className="rounded-xl border border-slate-100 bg-slate-50/80 px-3.5 py-3 text-slate-700 dark:border-slate-800 dark:bg-slate-900/80 dark:text-slate-300">
                  <ol className="space-y-1.5">
                    <li>1. Revise Python basics and OOP</li>
                    <li>2. Build one API with FastAPI</li>
                    <li>3. Practise SQL and coding questions</li>
                  </ol>
                </div>
              </div>

              {/* Mock Input Bar inside Preview */}
              <form
                onSubmit={handleQuickStart}
                className="mt-4 flex items-center gap-2 rounded-xl border border-slate-200 bg-white p-1.5 pl-3.5 focus-within:border-[#7c3aed] dark:border-slate-700 dark:bg-slate-900"
              >
                <input
                  type="text"
                  value={heroQuestion}
                  onChange={(e) => setHeroQuestion(e.target.value)}
                  placeholder="Ask anything..."
                  className="min-w-0 flex-1 bg-transparent text-xs text-slate-900 placeholder:text-slate-400 sm:text-sm dark:text-white dark:placeholder:text-slate-500"
                />
                <button
                  type="submit"
                  className="shrink-0 cursor-pointer rounded-lg bg-[#14102b] px-3.5 py-1.5 text-xs font-semibold text-white transition hover:bg-slate-800 dark:bg-[#7c3aed] dark:hover:bg-[#6d28d9]"
                >
                  Send
                </button>
              </form>
            </div>
          </div>
        </div>
      </section>

      {/* Built for real work — Features & Tools Grid */}
      <section
        id="features"
        className="mx-auto max-w-6xl px-4 py-10 sm:px-6 sm:py-12 lg:px-8 lg:py-14"
      >
        <div id="tools" className="scroll-mt-20">
          <h2 className="font-heading text-2xl font-bold tracking-tight text-slate-900 dark:text-white sm:text-[1.75rem]">
            Built for real work
          </h2>

          <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 lg:gap-5">
            {FEATURE_CARDS.map((item) => (
              <div
                key={item.title}
                className="rounded-xl border border-slate-200/90 bg-white p-5 transition hover:border-violet-300 hover:shadow-sm dark:border-slate-800 dark:bg-[#111827] dark:hover:border-violet-700"
              >
                <h3 className="font-heading text-sm font-bold text-slate-900 dark:text-white sm:text-[0.95rem]">
                  {item.title}
                </h3>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-600 dark:text-slate-400 sm:text-[13px]">
                  {item.description}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Dark Bottom CTA Banner */}
      <section className="mx-auto max-w-6xl px-4 pb-12 pt-2 sm:px-6 sm:pb-16 lg:px-8">
        <div className="rounded-2xl bg-[#14102b] px-5 py-10 text-center shadow-lg dark:border dark:border-slate-800 dark:bg-[#12162b] sm:px-10 sm:py-12">
          <h2 className="font-heading text-2xl font-bold tracking-tight text-white sm:text-3xl">
            Your first question is waiting
          </h2>

          <form
            onSubmit={handleQuickStart}
            className="mx-auto mt-6 flex max-w-xl flex-col gap-2 rounded-2xl border border-violet-500/30 bg-white p-2 shadow-md sm:flex-row sm:items-center sm:rounded-xl"
          >
            <input
              type="text"
              value={footerQuestion}
              onChange={(e) => setFooterQuestion(e.target.value)}
              placeholder="Ask anything"
              className="min-w-0 flex-1 bg-transparent px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400"
            />
            <button
              type="submit"
              className="w-full shrink-0 cursor-pointer rounded-lg bg-[#7c3aed] px-5 py-2.5 text-xs font-semibold text-white transition hover:bg-[#6d28d9] active:scale-[0.99] sm:w-auto sm:text-sm"
            >
              Create free account →
            </button>
          </form>

          {/* Tech Stack Pills */}
          <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
            {TECH_STACK.map((tech) => (
              <span
                key={tech}
                className="rounded-full border border-slate-700/80 bg-white/5 px-3 py-1 text-[11px] font-medium text-slate-300"
              >
                {tech}
              </span>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
