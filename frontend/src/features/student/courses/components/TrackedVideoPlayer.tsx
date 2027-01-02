// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { useCallback, useEffect, useRef, useState } from "react";
import {
  getVideoProgressApi,
  saveVideoProgressApi,
  type ApiVideoProgress,
} from "@/lib/api/organizations";
import { getStoredToken } from "@/lib/auth";
import VideoPlayer, { type VideoPlaybackState } from "./VideoPlayer";

export interface VideoProgressSummary {
  is_completed: boolean;
  completion_percentage: number;
  threshold_percentage: number;
}

const DEFAULT_PROGRESS: ApiVideoProgress = {
  watch_seconds: 0,
  completion_percentage: 0,
  last_position_seconds: 0,
  video_duration_seconds: 0,
  is_completed: false,
  first_watched_at: null,
  last_watched_at: null,
  threshold_percentage: 90,
  node_completed: false,
};

/** Append the JWT access token as a query param to local Django media URLs so the
 * browser's <video> tag (which cannot send a Bearer header) can authenticate with
 * Django's login_required media view. S3 signed URLs and other URLs are returned
 * unchanged (adding a query param would invalidate the S3 signature). */
function mediaUrlWithToken(url: string | undefined): string | undefined {
  if (!url) return url;
  if (!url.includes("/lms/media/")) return url;
  const token = getStoredToken();
  if (!token) return url;
  const separator = url.includes("?") ? "&" : "?";
  return `${url}${separator}access_token=${encodeURIComponent(token)}`;
}

const HEARTBEAT_MS = 10_000;

export default function TrackedVideoPlayer({
  orgId,
  courseId,
  moduleId,
  nodeId,
  title,
  yid,
  url,
  isDone,
  onNodeCompleted,
  onProgressChange,
}: Readonly<{
  orgId: string;
  courseId: string;
  moduleId: string;
  nodeId: number;
  title: string;
  yid?: string | null;
  url?: string;
  isDone: boolean;
  onNodeCompleted?: () => Promise<void> | void;
  onProgressChange?: (summary: VideoProgressSummary) => void;
}>) {
  const [loaded, setLoaded] = useState(false);
  const [progress, setProgress] = useState<ApiVideoProgress>(DEFAULT_PROGRESS);
  const watchedRef = useRef(0);
  const positionRef = useRef(0);
  const durationRef = useRef(0);
  const lastTickRef = useRef<number | null>(null);
  const playingRef = useRef(false);
  const savingRef = useRef(false);
  const pendingSaveRef = useRef(false);
  const notifiedRef = useRef(false);

  // Callback refs kept current via effects (never assigned during render).
  const isDoneRef = useRef(isDone);
  const onNodeCompletedRef = useRef(onNodeCompleted);
  const onProgressChangeRef = useRef(onProgressChange);
  useEffect(() => {
    isDoneRef.current = isDone;
  }, [isDone]);
  useEffect(() => {
    onNodeCompletedRef.current = onNodeCompleted;
  }, [onNodeCompleted]);
  useEffect(() => {
    onProgressChangeRef.current = onProgressChange;
  }, [onProgressChange]);

  const applyProgress = useCallback((next: ApiVideoProgress) => {
    setProgress(next);
    onProgressChangeRef.current?.({
      is_completed: next.is_completed,
      completion_percentage: next.completion_percentage,
      threshold_percentage: next.threshold_percentage,
    });
    if (next.is_completed) {
      watchedRef.current = Math.max(watchedRef.current, next.watch_seconds);
    }
    if (next.node_completed && !notifiedRef.current) {
      notifiedRef.current = true;
      if (!isDoneRef.current) void onNodeCompletedRef.current?.();
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    getVideoProgressApi(orgId, courseId, moduleId, nodeId)
      .then((res) => {
        if (cancelled) return;
        watchedRef.current = res.watch_seconds || 0;
        positionRef.current = res.last_position_seconds || 0;
        durationRef.current = res.video_duration_seconds || 0;
        setProgress(res);
        onProgressChangeRef.current?.({
          is_completed: res.is_completed,
          completion_percentage: res.completion_percentage,
          threshold_percentage: res.threshold_percentage,
        });
      })
      .catch((err: unknown) => {
        console.error("Failed to load video progress", err);
        onProgressChangeRef.current?.({
          is_completed: false,
          completion_percentage: 0,
          threshold_percentage: 90,
        });
      })
      .finally(() => {
        if (!cancelled) setLoaded(true);
      });
    return () => {
      cancelled = true;
    };
  }, [orgId, courseId, moduleId, nodeId]);

  const accumulate = useCallback(() => {
    if (lastTickRef.current == null) return;
    const now = Date.now();
    const delta = Math.min(Math.max(0, (now - lastTickRef.current) / 1000), 5);
    watchedRef.current += delta;
    lastTickRef.current = now;
  }, []);

  const saveNow = useCallback(async () => {
    const duration = durationRef.current;
    if (!duration || duration <= 0) return;
    if (savingRef.current) {
      pendingSaveRef.current = true;
      return;
    }
    savingRef.current = true;
    try {
      const res = await saveVideoProgressApi(orgId, courseId, moduleId, nodeId, {
        watch_seconds: Math.min(watchedRef.current, duration),
        last_position_seconds: Math.min(positionRef.current, duration),
        video_duration_seconds: duration,
      });
      applyProgress(res);
    } catch (err: unknown) {
      console.error("Failed to save video progress", err);
    } finally {
      savingRef.current = false;
      // A save requested while another was in flight is retried on the next
      // heartbeat/pause, which runs at most every HEARTBEAT_MS.
    }
  }, [orgId, courseId, moduleId, nodeId, applyProgress]);

  const handlePlayback = useCallback(
    (state: VideoPlaybackState, position: number, duration?: number) => {
      if (Number.isFinite(position) && position >= 0) {
        positionRef.current = position;
      }
      if (duration && Number.isFinite(duration) && duration > 0) {
        durationRef.current = duration;
      }

      if (state === "playing") {
        if (lastTickRef.current == null) {
          lastTickRef.current = Date.now();
        } else {
          accumulate();
        }
        playingRef.current = true;
        return;
      }

      if (playingRef.current || lastTickRef.current != null) {
        accumulate();
      }
      lastTickRef.current = null;
      playingRef.current = false;
      if (state === "ended" && durationRef.current > 0) {
        watchedRef.current = Math.max(watchedRef.current, durationRef.current);
      }
      if (state === "paused" || state === "ended") {
        void saveNow();
      }
    },
    [accumulate, saveNow],
  );

  useEffect(() => {
    const id = window.setInterval(() => {
      if (!playingRef.current) return;
      accumulate();
      void saveNow();
    }, HEARTBEAT_MS);
    return () => {
      window.clearInterval(id);
      if (playingRef.current) {
        accumulate();
        void saveNow();
      }
    };
  }, [accumulate, saveNow]);

  if (!loaded) {
    return (
      <div
        className="aspect-video w-full max-w-2xl mx-auto rounded-3xl bg-slate-100 animate-pulse"
        aria-label="Loading video"
      />
    );
  }

  const resumeAt =
    !progress.is_completed && progress.last_position_seconds > 1
      ? progress.last_position_seconds
      : 0;

  return (
    <div className="space-y-3">
      {yid ? (
        <VideoPlayer
          title={title}
          yid={yid}
          startSeconds={resumeAt}
          onReady={(duration) => {
            if (duration > 0) durationRef.current = duration;
          }}
          onPlayback={handlePlayback}
        />
      ) : (
        <div className="aspect-video w-full max-w-2xl mx-auto rounded-3xl overflow-hidden bg-black shadow-2xl">
          <video
            src={mediaUrlWithToken(url)}
            controls
            className="w-full h-full"
            title={title}
            onLoadedMetadata={(event) => {
              const video = event.currentTarget;
              const duration = video.duration;
              if (Number.isFinite(duration) && duration > 0) {
                durationRef.current = duration;
              }
              if (resumeAt > 0 && (!duration || resumeAt < duration - 1)) {
                try {
                  video.currentTime = resumeAt;
                } catch {
                  // Ignore seeking errors before seekable metadata is ready.
                }
              }
            }}
            onPlay={(event) =>
              handlePlayback(
                "playing",
                event.currentTarget.currentTime,
                event.currentTarget.duration,
              )
            }
            onTimeUpdate={(event) => {
              if (event.currentTarget.paused || event.currentTarget.ended) return;
              handlePlayback(
                "playing",
                event.currentTarget.currentTime,
                event.currentTarget.duration,
              );
            }}
            onPause={(event) =>
              handlePlayback(
                "paused",
                event.currentTarget.currentTime,
                event.currentTarget.duration,
              )
            }
            onEnded={(event) =>
              handlePlayback(
                "ended",
                event.currentTarget.duration,
                event.currentTarget.duration,
              )
            }
          />
        </div>
      )}

      <div className="max-w-2xl mx-auto space-y-1.5">
        <div className="flex justify-between text-[11px] font-semibold uppercase tracking-widest text-slate-400">
          <span>
            {progress.is_completed
              ? "Video completed"
              : `Video watched ${Math.round(progress.completion_percentage)}%`}
          </span>
          <span>
            {progress.is_completed
              ? "100%"
              : `${Math.round(progress.threshold_percentage)}% required`}
          </span>
        </div>
        <div className="h-1.5 w-full bg-slate-100 rounded-full overflow-hidden">
          <div
            className={`h-full rounded-full transition-all duration-500 ${
              progress.is_completed ? "bg-brand-teal" : "bg-slate-400"
            }`}
            style={{
              width: `${Math.min(100, Math.max(0, progress.completion_percentage))}%`,
            }}
          />
        </div>
      </div>
    </div>
  );
}
