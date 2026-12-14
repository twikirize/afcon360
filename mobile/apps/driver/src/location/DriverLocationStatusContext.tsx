import React, { ReactNode, createContext, useCallback, useContext, useMemo, useState } from "react";

export type DriverLocationStatusState =
  | "checking"
  | "offline"
  | "waiting_for_fix"
  | "publishing"
  | "published"
  | "retrying"
  | "permission_required"
  | "unavailable"
  | "paused";

export type DriverLocationStatus = {
  state: DriverLocationStatusState;
  message: string;
  updatedAt: number | null;
};

type DriverLocationStatusContextValue = {
  status: DriverLocationStatus;
  reportStatus(state: DriverLocationStatusState, message: string, updatedAt?: number | null): void;
};

const initialStatus: DriverLocationStatus = {
  state: "checking",
  message: "Checking Driver availability and location permission…",
  updatedAt: null
};

const DriverLocationContext = createContext<DriverLocationStatusContextValue | null>(null);

export function DriverLocationStatusProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<DriverLocationStatus>(initialStatus);
  const reportStatus = useCallback((
    state: DriverLocationStatusState,
    message: string,
    updatedAt: number | null = null
  ) => {
    setStatus({ state, message, updatedAt });
  }, []);
  const value = useMemo(() => ({ status, reportStatus }), [status, reportStatus]);

  return (
    <DriverLocationContext.Provider value={value}>
      {children}
    </DriverLocationContext.Provider>
  );
}

export function useDriverLocationStatus() {
  const value = useContext(DriverLocationContext);
  if (!value) {
    return {
      status: initialStatus,
      reportStatus: (_state: DriverLocationStatusState, _message: string, _updatedAt?: number | null) => {}
    };
  }
  return value;
}
