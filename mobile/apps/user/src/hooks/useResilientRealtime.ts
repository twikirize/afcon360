import { useEffect, useRef, useState } from "react";
import { AppState, type NativeEventSubscription } from "react-native";

/**
 * useResilientRealtime
 *
 * Provides HTTP polling fallback when Socket.IO connectivity degrades:
 *   - Activates HTTP polling immediately on Socket.IO disconnect or connect_error.
 *   - Runs a heartbeat/watchdog: if socket.connected is true but no Socket.IO
 *     events arrive within staleWindowMs, HTTP polling is activated and the
 *     degraded banner state is raised.
 *   - Stops polling immediately when socket reconnects or a live Socket.IO
 *     event arrives.
 *   - Respects React Native AppState (pauses polling in the background;
 *     triggers an immediate REST sync when returning to 'active' if degraded).
 *
 * The caller provides a Socket.IO socket instance or a ref to one. If no socket
 * is available, the hook is a safe no-op.
 *
 * @param socketSource - A Socket.IO socket, a React ref to one, or null.
 * @param staleWindowMs - Stale window in milliseconds (default 12000).
 * @param onPoll - Optional REST refresh callback invoked by the fallback
 *                 polling interval while degraded.
 */
type SocketLike = {
  connected?: boolean;
  on(event: string, listener: (...args: any[]) => void): void;
  off(event: string, listener?: (...args: any[]) => void): void;
  onAny?(listener: (event: string, ...args: any[]) => void): void;
  offAny?(): void;
};

type SocketSource = SocketLike | { current: SocketLike | null } | null;

function resolveSocket(source: SocketSource): SocketLike | null {
  if (!source) return null;
  if ("current" in source) return source.current;
  return source;
}

export function useResilientRealtime(
  socketSource: SocketSource,
  staleWindowMs: number = 12000,
  onPoll?: () => void
) {
  const [isPolling, setIsPolling] = useState(false);
  const [isDegraded, setIsDegraded] = useState(false);

  const staleTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pollIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const appStateSubRef = useRef<NativeEventSubscription | null>(null);

  // Latest-value refs keep the single mount effect stable across renders.
  const onPollRef = useRef(onPoll);
  onPollRef.current = onPoll;
  const degradedRef = useRef(false);

  useEffect(() => {
    const socket = resolveSocket(socketSource);

    const clearStale = () => {
      if (staleTimerRef.current !== null) {
        clearTimeout(staleTimerRef.current);
        staleTimerRef.current = null;
      }
    };

    const setDegraded = (value: boolean) => {
      if (degradedRef.current !== value) {
        degradedRef.current = value;
        setIsDegraded(value);
      }
    };

    const startPolling = () => {
      if (pollIntervalRef.current !== null) return;
      setIsPolling(true);
      pollIntervalRef.current = setInterval(() => {
        if (AppState.currentState !== "active") return;
        onPollRef.current?.();
      }, 15000);
    };

    const stopPolling = () => {
      if (pollIntervalRef.current !== null) {
        clearInterval(pollIntervalRef.current);
        pollIntervalRef.current = null;
      }
      setIsPolling(false);
      clearStale();
      setDegraded(false);
    };

    const startStaleWatchdog = () => {
      clearStale();
      staleTimerRef.current = setTimeout(() => {
        if (socket?.connected) {
          setDegraded(true);
          startStaleWatchdog();
        }
      }, staleWindowMs);
    };

    const handleAppState = (state: string) => {
      if (state === "active") {
        if (degradedRef.current) onPollRef.current?.();
        if (socket?.connected) startStaleWatchdog();
      } else {
        if (pollIntervalRef.current !== null) {
          clearInterval(pollIntervalRef.current);
          pollIntervalRef.current = null;
        }
        setIsPolling(false);
        clearStale();
      }
    };

    if (!socket) {
      // No socket provided - safe no-op mode.
      return;
    }

    const handleDisconnect = () => {
      clearStale();
      startPolling();
    };

    const handleReconnect = () => {
      stopPolling();
    };

    const handleAnyEvent = () => {
      if (socket.connected) {
        setDegraded(false);
        startStaleWatchdog();
      }
    };

    socket.on("disconnect", handleDisconnect);
    socket.on("connect_error", handleDisconnect);
    socket.on("reconnect", handleReconnect);
    socket.onAny?.(handleAnyEvent);

    appStateSubRef.current = AppState.addEventListener("change", handleAppState);

    if (socket.connected) {
      startStaleWatchdog();
    } else {
      startPolling();
    }

    return () => {
      socket.off("disconnect", handleDisconnect);
      socket.off("connect_error", handleDisconnect);
      socket.off("reconnect", handleReconnect);
      socket.offAny?.();
      appStateSubRef.current?.remove();
      appStateSubRef.current = null;
      if (staleTimerRef.current !== null) {
        clearTimeout(staleTimerRef.current);
        staleTimerRef.current = null;
      }
      if (pollIntervalRef.current !== null) {
        clearInterval(pollIntervalRef.current);
        pollIntervalRef.current = null;
      }
      degradedRef.current = false;
      setIsPolling(false);
      setIsDegraded(false);
    };
  }, [socketSource, staleWindowMs]);

  return { isPolling, isDegraded };
}
