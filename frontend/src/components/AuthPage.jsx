import React, { useEffect, useState } from 'react';
import {
  ArrowLeft,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Lock,
  Mail,
  Moon,
  RefreshCw,
  ShieldCheck,
  Sun,
  User,
} from 'lucide-react';
import {
  forgotPassword,
  loginUser,
  registerUser,
  resendOtp,
  resetPassword,
  verifyOtp,
} from '../api';

export default function AuthPage({
  onAuthSuccess,
  theme,
  onToggleTheme,
  initialMode = 'login',
  onBackToHome,
}) {
  const [mode, setMode] = useState(initialMode); // 'login' | 'register' | 'verify' | 'forgot' | 'reset'
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);

  const [pendingEmail, setPendingEmail] = useState('');
  const [otpCode, setOtpCode] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [resendCooldown, setResendCooldown] = useState(0);

  const [isLoading, setIsLoading] = useState(false);
  const [isResending, setIsResending] = useState(false);
  const [error, setError] = useState('');
  const [infoMessage, setInfoMessage] = useState('');

  useEffect(() => {
    setMode(initialMode);
    setError('');
    setInfoMessage('');
  }, [initialMode]);

  useEffect(() => {
    if (resendCooldown <= 0) return;
    const timer = window.setInterval(() => {
      setResendCooldown((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [resendCooldown]);

  const handleSwitchMode = (nextMode, info = '') => {
    setMode(nextMode);
    setError('');
    setInfoMessage(info);
  };

  const openOtpScreen = (nextMode, targetEmail, message) => {
    setPendingEmail(targetEmail);
    setOtpCode('');
    setNewPassword('');
    setConfirmPassword('');
    setMode(nextMode);
    setError('');
    setInfoMessage(
      message || `We sent a 6-digit code to ${targetEmail}.`
    );
    setResendCooldown(30);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (isLoading) return;
    setError('');
    setInfoMessage('');

    const cleanEmail = email.trim().toLowerCase();

    if (mode === 'register' && name.trim().length < 2) {
      setError('Please enter your full name (at least 2 characters).');
      return;
    }
    if (!cleanEmail.includes('@')) {
      setError('Please enter a valid email address.');
      return;
    }
    if (password.length < 6) {
      setError('Password must be at least 6 characters.');
      return;
    }

    setIsLoading(true);
    try {
      if (mode === 'register') {
        const res = await registerUser({
          name: name.trim(),
          email: cleanEmail,
          password,
        });
        openOtpScreen('verify', res.email || cleanEmail, res.message);
        return;
      }

      const data = await loginUser({ email: cleanEmail, password });
      onAuthSuccess(data);
    } catch (err) {
      if (err.status === 403) {
        openOtpScreen('verify', cleanEmail, err.message);
      } else {
        setError(err.message || 'Authentication failed. Please try again.');
      }
    } finally {
      setIsLoading(false);
    }
  };

  const handleVerifyOtp = async (e) => {
    e.preventDefault();
    if (isLoading) return;
    setError('');
    setInfoMessage('');

    const cleanOtp = otpCode.replace(/\D/g, '');
    if (cleanOtp.length !== 6) {
      setError('Please enter all 6 digits from your verification email.');
      return;
    }

    setIsLoading(true);
    try {
      const data = await verifyOtp({ email: pendingEmail, otp: cleanOtp });
      onAuthSuccess(data);
    } catch (err) {
      setError(err.message || 'Invalid or expired verification code.');
    } finally {
      setIsLoading(false);
    }
  };

  const handleForgotSubmit = async (e) => {
    e.preventDefault();
    if (isLoading) return;
    setError('');
    setInfoMessage('');

    const cleanEmail = email.trim().toLowerCase();
    if (!cleanEmail.includes('@')) {
      setError('Please enter your registered email address.');
      return;
    }

    setIsLoading(true);
    try {
      const res = await forgotPassword({ email: cleanEmail });
      openOtpScreen('reset', res.email || cleanEmail, res.message);
    } catch (err) {
      setError(err.message || 'Could not send password reset code.');
    } finally {
      setIsLoading(false);
    }
  };

  const handleResetPassword = async (e) => {
    e.preventDefault();
    if (isLoading) return;
    setError('');
    setInfoMessage('');

    const cleanOtp = otpCode.replace(/\D/g, '');
    if (cleanOtp.length !== 6) {
      setError('Please enter the 6-digit code from your email.');
      return;
    }
    if (newPassword.length < 6) {
      setError('New password must be at least 6 characters.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('Passwords do not match. Please re-enter carefully.');
      return;
    }

    setIsLoading(true);
    try {
      const res = await resetPassword({
        email: pendingEmail,
        otp: cleanOtp,
        new_password: newPassword,
      });
      setEmail(res.email || pendingEmail);
      setPassword('');
      setOtpCode('');
      setNewPassword('');
      setConfirmPassword('');
      handleSwitchMode(
        'login',
        res.message || 'Password reset successfully! Please sign in.'
      );
    } catch (err) {
      setError(err.message || 'Could not reset password.');
    } finally {
      setIsLoading(false);
    }
  };

  const handleResendCode = async () => {
    if (isResending || resendCooldown > 0 || !pendingEmail) return;
    setError('');
    setInfoMessage('');
    setIsResending(true);
    try {
      const res =
        mode === 'reset'
          ? await forgotPassword({ email: pendingEmail })
          : await resendOtp({ email: pendingEmail });
      setInfoMessage(res.message || `New 6-digit code sent to ${pendingEmail}.`);
      setResendCooldown(30);
    } catch (err) {
      setError(err.message || 'Could not resend code.');
    } finally {
      setIsResending(false);
    }
  };

  const isAuthTabsVisible = mode === 'login' || mode === 'register';

  const headerTitle =
    mode === 'verify'
      ? 'Verify your email'
      : mode === 'forgot'
        ? 'Forgot password'
        : mode === 'reset'
          ? 'Set new password'
          : 'SmartChat AI';

  const headerSubtitle =
    mode === 'verify'
      ? `Enter the 6-digit code sent to ${pendingEmail}`
      : mode === 'forgot'
        ? 'Enter your verified email to get a 6-digit reset code'
        : mode === 'reset'
          ? `Enter the 6-digit reset code sent to ${pendingEmail}`
          : mode === 'login'
            ? 'Sign in with your verified email & password'
            : 'Create your account — verified via 6-digit email OTP';

  return (
    <div className="relative flex min-h-screen w-full flex-col items-center justify-center bg-[#f8f9fa] px-4 py-10 text-black dark:bg-[#0b0f17] dark:text-slate-100">
      {/* Top-left Back to Home button */}
      {onBackToHome && (
        <button
          type="button"
          onClick={onBackToHome}
          className="fixed left-5 top-5 inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-700 shadow-xs transition hover:border-black hover:text-black dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:border-slate-500"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>Home</span>
        </button>
      )}

      {/* Top-right Theme Toggle */}
      <button
        type="button"
        onClick={onToggleTheme}
        title={theme === 'dark' ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
        aria-label="Toggle theme"
        className="fixed right-5 top-5 flex h-9 w-9 cursor-pointer items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-700 shadow-xs transition hover:border-black hover:text-black dark:border-slate-700 dark:bg-slate-800 dark:text-amber-300 dark:hover:border-slate-500"
      >
        {theme === 'dark' ? (
          <Sun className="h-4 w-4" />
        ) : (
          <Moon className="h-4 w-4" />
        )}
      </button>

      {/* Center Auth Card */}
      <div className="w-full max-w-[420px] rounded-3xl border border-slate-200/90 bg-white p-7 shadow-xl shadow-slate-200/50 dark:border-slate-800 dark:bg-[#111827] dark:shadow-none sm:p-8">
        {/* Branding Header */}
        <div className="mb-6 flex flex-col items-center text-center">
          <div
            className="mb-3 flex h-13 w-13 items-center justify-center rounded-2xl text-2xl shadow-md"
            style={{
              background: 'linear-gradient(135deg, #a78bfa 0%, #6d28d9 100%)',
            }}
          >
            {mode === 'verify' || mode === 'reset' ? (
              <ShieldCheck className="h-7 w-7 text-white" />
            ) : mode === 'forgot' ? (
              <KeyRound className="h-7 w-7 text-white" />
            ) : (
              '🧠'
            )}
          </div>
          <h1 className="font-heading text-2xl font-bold tracking-tight text-black dark:text-white">
            {headerTitle}
          </h1>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            {headerSubtitle}
          </p>
        </div>

        {/* Mode Tabs */}
        {isAuthTabsVisible && (
          <div className="mb-5 grid grid-cols-2 gap-1.5 rounded-2xl border border-slate-200/80 bg-slate-100/80 p-1 dark:border-slate-800 dark:bg-slate-900/90">
            <button
              type="button"
              onClick={() => handleSwitchMode('login')}
              className={`cursor-pointer rounded-xl py-2 text-sm font-semibold transition ${
                mode === 'login'
                  ? 'bg-white text-black shadow-xs dark:bg-slate-800 dark:text-white'
                  : 'text-slate-500 hover:text-black dark:text-slate-400 dark:hover:text-white'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => handleSwitchMode('register')}
              className={`cursor-pointer rounded-xl py-2 text-sm font-semibold transition ${
                mode === 'register'
                  ? 'bg-white text-black shadow-xs dark:bg-slate-800 dark:text-white'
                  : 'text-slate-500 hover:text-black dark:text-slate-400 dark:hover:text-white'
              }`}
            >
              Create Account
            </button>
          </div>
        )}

        {/* Info Banner */}
        {infoMessage && (
          <div className="mb-4 flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300">
            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>{infoMessage}</span>
          </div>
        )}

        {/* Error Banner */}
        {error && (
          <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
            ⚠️ {error}
          </div>
        )}

        {mode === 'verify' && (
          <form onSubmit={handleVerifyOtp} className="space-y-4">
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-slate-700 dark:text-slate-300">
                6-Digit Verification Code
              </label>
              <div className="flex items-center gap-2.5 rounded-xl border border-slate-300/90 bg-white px-3.5 py-3 transition focus-within:border-black focus-within:ring-1 focus-within:ring-black dark:border-slate-700 dark:bg-slate-900 dark:focus-within:border-white dark:focus-within:ring-white">
                <KeyRound className="h-4 w-4 shrink-0 text-slate-400" />
                <input
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  autoFocus
                  value={otpCode}
                  onChange={(e) =>
                    setOtpCode(e.target.value.replace(/\D/g, '').slice(0, 6))
                  }
                  placeholder="000000"
                  className="min-w-0 flex-1 bg-transparent text-center font-mono text-xl font-bold tracking-[0.45em] text-black placeholder:tracking-[0.45em] placeholder:text-slate-300 dark:text-white dark:placeholder:text-slate-600"
                />
              </div>
              <p className="mt-1.5 text-[11px] text-slate-500 dark:text-slate-400">
                Code expires in 10 minutes. Check your Inbox and Spam folder.
              </p>
            </div>

            <button
              type="submit"
              disabled={isLoading || otpCode.length !== 6}
              className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-black py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-slate-800 active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-60 dark:bg-white dark:text-black dark:hover:bg-slate-200"
            >
              {isLoading && <Loader2 className="h-4 w-4 animate-spin" />}
              <span>Verify & Continue</span>
            </button>

            <div className="flex items-center justify-between pt-1 text-xs">
              <button
                type="button"
                onClick={() => handleSwitchMode('login')}
                className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-slate-500 hover:text-black dark:text-slate-400 dark:hover:text-white"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                <span>Back to Sign In</span>
              </button>

              <button
                type="button"
                onClick={handleResendCode}
                disabled={isResending || resendCooldown > 0}
                className="inline-flex cursor-pointer items-center gap-1.5 font-semibold text-violet-700 hover:text-violet-900 disabled:cursor-not-allowed disabled:opacity-50 dark:text-violet-400 dark:hover:text-violet-300"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${isResending ? 'animate-spin' : ''}`}
                />
                <span>
                  {resendCooldown > 0
                    ? `Resend in ${resendCooldown}s`
                    : 'Resend Code'}
                </span>
              </button>
            </div>
          </form>
        )}

        {mode === 'forgot' && (
          <form onSubmit={handleForgotSubmit} className="space-y-4">
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-slate-700 dark:text-slate-300">
                Registered Email Address
              </label>
              <div className="flex items-center gap-2.5 rounded-xl border border-slate-300/90 bg-white px-3 py-2.5 transition focus-within:border-black focus-within:ring-1 focus-within:ring-black dark:border-slate-700 dark:bg-slate-900 dark:focus-within:border-white dark:focus-within:ring-white">
                <Mail className="h-4 w-4 shrink-0 text-slate-400" />
                <input
                  type="email"
                  autoFocus
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  autoComplete="email"
                  className="min-w-0 flex-1 bg-transparent text-sm text-black placeholder:text-slate-400 dark:text-white dark:placeholder:text-slate-500"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={isLoading}
              className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-black py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-slate-800 active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-60 dark:bg-white dark:text-black dark:hover:bg-slate-200"
            >
              {isLoading && <Loader2 className="h-4 w-4 animate-spin" />}
              <span>Send Reset Code</span>
            </button>

            <div className="pt-1 text-center text-xs">
              <button
                type="button"
                onClick={() => handleSwitchMode('login')}
                className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-slate-500 hover:text-black dark:text-slate-400 dark:hover:text-white"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                <span>Back to Sign In</span>
              </button>
            </div>
          </form>
        )}

        {mode === 'reset' && (
          <form onSubmit={handleResetPassword} className="space-y-3.5">
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-slate-700 dark:text-slate-300">
                6-Digit Reset Code
              </label>
              <div className="flex items-center gap-2.5 rounded-xl border border-slate-300/90 bg-white px-3.5 py-2.5 transition focus-within:border-black focus-within:ring-1 focus-within:ring-black dark:border-slate-700 dark:bg-slate-900 dark:focus-within:border-white dark:focus-within:ring-white">
                <KeyRound className="h-4 w-4 shrink-0 text-slate-400" />
                <input
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  autoFocus
                  value={otpCode}
                  onChange={(e) =>
                    setOtpCode(e.target.value.replace(/\D/g, '').slice(0, 6))
                  }
                  placeholder="000000"
                  className="min-w-0 flex-1 bg-transparent text-center font-mono text-lg font-bold tracking-[0.45em] text-black placeholder:tracking-[0.45em] placeholder:text-slate-300 dark:text-white dark:placeholder:text-slate-600"
                />
              </div>
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-semibold text-slate-700 dark:text-slate-300">
                New Password
              </label>
              <div className="flex items-center gap-2.5 rounded-xl border border-slate-300/90 bg-white px-3 py-2.5 transition focus-within:border-black focus-within:ring-1 focus-within:ring-black dark:border-slate-700 dark:bg-slate-900 dark:focus-within:border-white dark:focus-within:ring-white">
                <Lock className="h-4 w-4 shrink-0 text-slate-400" />
                <input
                  type={showNewPassword ? 'text' : 'password'}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="At least 6 characters"
                  autoComplete="new-password"
                  className="min-w-0 flex-1 bg-transparent text-sm text-black placeholder:text-slate-400 dark:text-white dark:placeholder:text-slate-500"
                />
                <button
                  type="button"
                  onClick={() => setShowNewPassword((prev) => !prev)}
                  aria-label={showNewPassword ? 'Hide password' : 'Show password'}
                  className="cursor-pointer rounded p-0.5 text-slate-400 hover:text-black dark:hover:text-white"
                >
                  {showNewPassword ? (
                    <EyeOff className="h-4 w-4" />
                  ) : (
                    <Eye className="h-4 w-4" />
                  )}
                </button>
              </div>
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-semibold text-slate-700 dark:text-slate-300">
                Confirm New Password
              </label>
              <div className="flex items-center gap-2.5 rounded-xl border border-slate-300/90 bg-white px-3 py-2.5 transition focus-within:border-black focus-within:ring-1 focus-within:ring-black dark:border-slate-700 dark:bg-slate-900 dark:focus-within:border-white dark:focus-within:ring-white">
                <Lock className="h-4 w-4 shrink-0 text-slate-400" />
                <input
                  type={showNewPassword ? 'text' : 'password'}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Re-enter new password"
                  autoComplete="new-password"
                  className="min-w-0 flex-1 bg-transparent text-sm text-black placeholder:text-slate-400 dark:text-white dark:placeholder:text-slate-500"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={isLoading || otpCode.length !== 6}
              className="mt-1 flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-black py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-slate-800 active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-60 dark:bg-white dark:text-black dark:hover:bg-slate-200"
            >
              {isLoading && <Loader2 className="h-4 w-4 animate-spin" />}
              <span>Reset Password</span>
            </button>

            <div className="flex items-center justify-between pt-1 text-xs">
              <button
                type="button"
                onClick={() => handleSwitchMode('login')}
                className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-slate-500 hover:text-black dark:text-slate-400 dark:hover:text-white"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                <span>Back to Sign In</span>
              </button>

              <button
                type="button"
                onClick={handleResendCode}
                disabled={isResending || resendCooldown > 0}
                className="inline-flex cursor-pointer items-center gap-1.5 font-semibold text-violet-700 hover:text-violet-900 disabled:cursor-not-allowed disabled:opacity-50 dark:text-violet-400 dark:hover:text-violet-300"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${isResending ? 'animate-spin' : ''}`}
                />
                <span>
                  {resendCooldown > 0
                    ? `Resend in ${resendCooldown}s`
                    : 'Resend Code'}
                </span>
              </button>
            </div>
          </form>
        )}

        {isAuthTabsVisible && (
          <form onSubmit={handleSubmit} className="space-y-3.5">
            {mode === 'register' && (
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-slate-700 dark:text-slate-300">
                  Full Name
                </label>
                <div className="flex items-center gap-2.5 rounded-xl border border-slate-300/90 bg-white px-3 py-2.5 transition focus-within:border-black focus-within:ring-1 focus-within:ring-black dark:border-slate-700 dark:bg-slate-900 dark:focus-within:border-white dark:focus-within:ring-white">
                  <User className="h-4 w-4 shrink-0 text-slate-400" />
                  <input
                    type="text"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Pratik Patil"
                    autoComplete="name"
                    className="min-w-0 flex-1 bg-transparent text-sm text-black placeholder:text-slate-400 dark:text-white dark:placeholder:text-slate-500"
                  />
                </div>
              </div>
            )}

            <div>
              <label className="mb-1.5 block text-xs font-semibold text-slate-700 dark:text-slate-300">
                Email Address
              </label>
              <div className="flex items-center gap-2.5 rounded-xl border border-slate-300/90 bg-white px-3 py-2.5 transition focus-within:border-black focus-within:ring-1 focus-within:ring-black dark:border-slate-700 dark:bg-slate-900 dark:focus-within:border-white dark:focus-within:ring-white">
                <Mail className="h-4 w-4 shrink-0 text-slate-400" />
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  autoComplete="email"
                  className="min-w-0 flex-1 bg-transparent text-sm text-black placeholder:text-slate-400 dark:text-white dark:placeholder:text-slate-500"
                />
              </div>
            </div>

            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300">
                  Password
                </label>
                {mode === 'login' && (
                  <button
                    type="button"
                    onClick={() => handleSwitchMode('forgot')}
                    className="cursor-pointer text-[11px] font-semibold text-violet-700 hover:underline dark:text-violet-400"
                  >
                    Forgot password?
                  </button>
                )}
              </div>
              <div className="flex items-center gap-2.5 rounded-xl border border-slate-300/90 bg-white px-3 py-2.5 transition focus-within:border-black focus-within:ring-1 focus-within:ring-black dark:border-slate-700 dark:bg-slate-900 dark:focus-within:border-white dark:focus-within:ring-white">
                <Lock className="h-4 w-4 shrink-0 text-slate-400" />
                <input
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="At least 6 characters"
                  autoComplete={
                    mode === 'login' ? 'current-password' : 'new-password'
                  }
                  className="min-w-0 flex-1 bg-transparent text-sm text-black placeholder:text-slate-400 dark:text-white dark:placeholder:text-slate-500"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="cursor-pointer rounded p-0.5 text-slate-400 hover:text-black dark:hover:text-white"
                >
                  {showPassword ? (
                    <EyeOff className="h-4 w-4" />
                  ) : (
                    <Eye className="h-4 w-4" />
                  )}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={isLoading}
              className="mt-2 flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-black py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-slate-800 active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-60 dark:bg-white dark:text-black dark:hover:bg-slate-200"
            >
              {isLoading && <Loader2 className="h-4 w-4 animate-spin" />}
              <span>
                {mode === 'login' ? 'Sign In' : 'Send Verification Code'}
              </span>
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
