import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowUp,
  Check,
  FileText,
  Loader2,
  Mic,
  Plus,
  Square,
  X,
} from 'lucide-react';
import { transcribeAudio } from '../api';

function FileChip({ file, onRemove }) {
  const [previewUrl, setPreviewUrl] = useState(null);
  const isImg = file.type.startsWith('image/');

  useEffect(() => {
    if (!isImg) return;
    const url = URL.createObjectURL(file);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file, isImg]);

  return (
    <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200">
      {isImg && previewUrl ? (
        <img
          src={previewUrl}
          alt={file.name}
          className="h-6 w-6 rounded object-cover"
        />
      ) : (
        <FileText className="h-4 w-4 shrink-0 text-slate-500 dark:text-slate-400" />
      )}
      <span className="max-w-[160px] truncate font-medium">{file.name}</span>
      <button
        type="button"
        onClick={onRemove}
        aria-label={`Remove ${file.name}`}
        className="cursor-pointer rounded-full p-0.5 text-slate-400 hover:bg-slate-200 hover:text-black dark:hover:bg-slate-700 dark:hover:text-white"
      >
        <X className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}

function getPreferredAudioMime() {
  if (typeof MediaRecorder === 'undefined') return { mimeType: '', ext: 'webm' };
  const candidates = [
    { mimeType: 'audio/webm;codecs=opus', ext: 'webm' },
    { mimeType: 'audio/webm', ext: 'webm' },
    { mimeType: 'audio/mp4', ext: 'mp4' },
    { mimeType: 'audio/ogg;codecs=opus', ext: 'ogg' },
  ];
  for (const c of candidates) {
    if (MediaRecorder.isTypeSupported(c.mimeType)) {
      return c;
    }
  }
  return { mimeType: '', ext: 'webm' };
}

function formatSeconds(totalSec) {
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  return `${mins}:${secs.toString().padStart(2, '0')}`;
}

export default function ChatInput({
  onSend,
  onStop,
  isStreaming = false,
  disabled,
  supportedExtensions = [],
}) {
  const [text, setText] = useState('');
  const [files, setFiles] = useState([]);
  const [isDragging, setIsDragging] = useState(false);

  const [isRecording, setIsRecording] = useState(false);
  const [isTranscribing, setIsTranscribing] = useState(false);
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const [voiceError, setVoiceError] = useState('');

  const fileInputRef = useRef(null);
  const textareaRef = useRef(null);
  const mediaRecorderRef = useRef(null);
  const mediaStreamRef = useRef(null);
  const audioChunksRef = useRef([]);
  const cancelRecordingRef = useRef(false);
  const timerRef = useRef(null);

  const acceptAttr =
    supportedExtensions.length > 0
      ? supportedExtensions.map((ext) => `.${ext}`).join(',')
      : undefined;

  const isBusy = disabled || isStreaming || isRecording || isTranscribing;
  const canSend = !isBusy && (text.trim().length > 0 || files.length > 0);

  // Clean up mic stream/timer if component unmounts
  useEffect(() => {
    return () => {
      clearInterval(timerRef.current);
      if (mediaStreamRef.current) {
        mediaStreamRef.current.getTracks().forEach((track) => track.stop());
      }
    };
  }, []);

  const stopMediaTracks = () => {
    clearInterval(timerRef.current);
    timerRef.current = null;
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((track) => track.stop());
      mediaStreamRef.current = null;
    }
  };

  const resizeTextarea = (el) => {
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  };

  const startRecording = async () => {
    if (disabled || isStreaming || isTranscribing) return;
    setVoiceError('');

    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      setVoiceError('Microphone recording is not supported in this browser.');
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      mediaStreamRef.current = stream;
      audioChunksRef.current = [];
      cancelRecordingRef.current = false;

      const { mimeType, ext } = getPreferredAudioMime();
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);

      recorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) {
          audioChunksRef.current.push(e.data);
        }
      };

      recorder.onstop = async () => {
        stopMediaTracks();
        setIsRecording(false);

        if (cancelRecordingRef.current) {
          audioChunksRef.current = [];
          return;
        }

        const blobType = mimeType || 'audio/webm';
        const audioBlob = new Blob(audioChunksRef.current, { type: blobType });
        audioChunksRef.current = [];

        if (audioBlob.size < 500) {
          setVoiceError('Recording too short. Speak clearly and tap stop.');
          return;
        }

        setIsTranscribing(true);
        try {
          const result = await transcribeAudio(audioBlob, `recording.${ext}`);
          const spokenText = (result.text || '').trim();
          if (spokenText) {
            setText((prev) => {
              const spacer = prev.trim() ? ' ' : '';
              return `${prev}${spacer}${spokenText}`;
            });
            setTimeout(() => {
              if (textareaRef.current) {
                resizeTextarea(textareaRef.current);
                textareaRef.current.focus();
              }
            }, 0);
          }
        } catch (err) {
          setVoiceError(err.message || 'Voice transcription failed.');
        } finally {
          setIsTranscribing(false);
        }
      };

      mediaRecorderRef.current = recorder;
      recorder.start(250);
      setRecordingSeconds(0);
      setIsRecording(true);
      timerRef.current = setInterval(() => {
        setRecordingSeconds((sec) => sec + 1);
      }, 1000);
    } catch (err) {
      stopMediaTracks();
      setIsRecording(false);
      setVoiceError(
        err?.name === 'NotAllowedError'
          ? 'Microphone permission denied. Please allow mic access in your browser.'
          : 'Unable to access microphone.'
      );
    }
  };

  const finishRecording = () => {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      cancelRecordingRef.current = false;
      mediaRecorderRef.current.stop();
    }
  };

  const cancelRecording = () => {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      cancelRecordingRef.current = true;
      mediaRecorderRef.current.stop();
    } else {
      stopMediaTracks();
      setIsRecording(false);
    }
  };

  const addFiles = (incomingList) => {
    if (disabled || isStreaming) return;
    const incoming = Array.from(incomingList || []);
    if (incoming.length === 0) return;

    setFiles((prev) => {
      const existingKeys = new Set(prev.map((f) => `${f.name}-${f.size}`));
      const next = [...prev];
      for (const file of incoming) {
        const key = `${file.name}-${file.size}`;
        if (!existingKeys.has(key)) {
          existingKeys.add(key);
          next.push(file);
        }
      }
      return next;
    });
  };

  const removeFile = (index) => {
    setFiles((prev) => prev.filter((_, i) => i !== index));
  };

  const handleSubmit = (e) => {
    e?.preventDefault();
    if (!canSend) return;

    onSend(text.trim(), files);
    setText('');
    setFiles([]);
    setVoiceError('');
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const handleTextChange = (e) => {
    setText(e.target.value);
    resizeTextarea(e.target);
  };

  const handlePaste = (e) => {
    if (disabled || isStreaming) return;
    const pastedFiles = e.clipboardData?.files;
    if (pastedFiles && pastedFiles.length > 0) {
      addFiles(pastedFiles);
    }
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setIsDragging(false);
    if (disabled || isStreaming) return;
    if (e.dataTransfer?.files?.length) {
      addFiles(e.dataTransfer.files);
    }
  };

  return (
    <div className="mx-auto w-full max-w-5xl px-4 pb-5 pt-2 sm:px-8">
      {voiceError && (
        <div className="mb-2 flex items-center justify-between rounded-xl border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-300">
          <span>⚠️ {voiceError}</span>
          <button
            type="button"
            onClick={() => setVoiceError('')}
            aria-label="Dismiss voice notice"
            className="cursor-pointer rounded p-0.5 hover:bg-amber-100 dark:hover:bg-amber-900/40"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      <form
        onSubmit={handleSubmit}
        onDragOver={(e) => {
          e.preventDefault();
          if (!disabled && !isStreaming) setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        className={`rounded-[12px] border bg-white px-3 py-2 shadow-xs transition-all duration-150 focus-within:border-black focus-within:ring-1 focus-within:ring-black dark:bg-slate-900 dark:focus-within:border-white dark:focus-within:ring-white ${
          isDragging
            ? 'border-black ring-1 ring-black dark:border-white dark:ring-white'
            : 'border-slate-300/90 dark:border-slate-700'
        }`}
      >
        {/* Attached Files / Photo Preview Chips */}
        {files.length > 0 && (
          <div className="mb-2.5 flex flex-wrap gap-2">
            {files.map((file, idx) => (
              <FileChip
                key={`${file.name}-${file.size}-${idx}`}
                file={file}
                onRemove={() => removeFile(idx)}
              />
            ))}
          </div>
        )}

        {/* Input Row: Inline + Button + Textarea + Mic + Send/Stop */}
        <div className="flex items-end gap-2">
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept={acceptAttr}
            className="hidden"
            onChange={(e) => {
              addFiles(e.target.files);
              e.target.value = '';
            }}
          />

          <button
            type="button"
            disabled={isBusy}
            onClick={() => fileInputRef.current?.click()}
            title="Attach files or photos"
            aria-label="Attach files or photos"
            className="mb-0.5 flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-full border border-slate-200 bg-slate-50 text-slate-700 transition hover:border-black hover:bg-slate-100 hover:text-black disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:border-slate-500 dark:hover:bg-slate-700 dark:hover:text-white"
          >
            <Plus className="h-4 w-4" />
          </button>

          {isRecording ? (
            <div className="flex min-h-[36px] flex-1 items-center gap-2.5 px-1 py-1.5 text-sm text-slate-700 dark:text-slate-200">
              <span className="inline-block h-2.5 w-2.5 animate-pulse rounded-full bg-red-500" />
              <span className="font-medium">
                Listening ({formatSeconds(recordingSeconds)})... Speak in Hindi or English
              </span>
            </div>
          ) : (
            <textarea
              ref={textareaRef}
              rows={1}
              value={text}
              disabled={disabled || isStreaming || isTranscribing}
              onChange={handleTextChange}
              onKeyDown={handleKeyDown}
              onPaste={handlePaste}
              placeholder={
                isTranscribing
                  ? 'Transcribing speech with Groq Whisper...'
                  : 'Type here, speak with mic, or attach a file / photo...'
              }
              className="max-h-40 min-h-[36px] flex-1 resize-none border-none bg-transparent py-1.5 text-[0.95rem] leading-[22px] text-black placeholder:text-slate-400 focus:outline-none focus:ring-0 disabled:opacity-60 dark:text-white dark:placeholder:text-slate-500"
            />
          )}

          {/* Voice Input Controls (Mic / Transcribing / Recording Finish+Cancel) */}
          {!isStreaming && (
            isRecording ? (
              <div className="mb-0.5 flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={cancelRecording}
                  title="Cancel recording"
                  aria-label="Cancel recording"
                  className="flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-full border border-slate-200 bg-slate-50 text-slate-600 transition hover:bg-slate-100 hover:text-black dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700 dark:hover:text-white"
                >
                  <X className="h-4 w-4" />
                </button>
                <button
                  type="button"
                  onClick={finishRecording}
                  title="Finish & transcribe speech"
                  aria-label="Finish and transcribe speech"
                  className="flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-full bg-black text-white transition hover:bg-slate-800 dark:bg-white dark:text-black dark:hover:bg-slate-200"
                >
                  <Check className="h-4 w-4 stroke-[2.5]" />
                </button>
              </div>
            ) : isTranscribing ? (
              <div
                title="Transcribing audio..."
                className="mb-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-slate-200 bg-slate-50 text-black dark:border-slate-700 dark:bg-slate-800 dark:text-white"
              >
                <Loader2 className="h-4 w-4 animate-spin" />
              </div>
            ) : (
              <button
                type="button"
                disabled={disabled}
                onClick={startRecording}
                title="Voice input (Hindi / English)"
                aria-label="Start voice input"
                className="mb-0.5 flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-full border border-slate-200 bg-slate-50 text-slate-700 transition hover:border-black hover:bg-slate-100 hover:text-black disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:border-slate-500 dark:hover:bg-slate-700 dark:hover:text-white"
              >
                <Mic className="h-4 w-4" />
              </button>
            )
          )}

          {/* Send or Stop Button */}
          {isStreaming ? (
            <button
              type="button"
              onClick={onStop}
              title="Stop generating"
              aria-label="Stop generating"
              className="mb-0.5 flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-full bg-black text-white transition hover:bg-slate-800 dark:bg-white dark:text-black dark:hover:bg-slate-200"
            >
              <Square className="h-3.5 w-3.5 fill-current" />
            </button>
          ) : (
            <button
              type="submit"
              disabled={!canSend}
              aria-label="Send message"
              className={`mb-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full transition-colors duration-150 ${
                canSend
                  ? 'cursor-pointer bg-black text-white hover:bg-slate-800 dark:bg-white dark:text-black dark:hover:bg-slate-200'
                  : 'cursor-not-allowed bg-[#f0f0f0] text-slate-400 dark:bg-slate-800 dark:text-slate-500'
              }`}
            >
              <ArrowUp className="h-4 w-4 stroke-[2.5]" />
            </button>
          )}
        </div>
      </form>
    </div>
  );
}
