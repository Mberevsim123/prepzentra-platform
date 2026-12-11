"use client";

import * as React from "react";
import type { MfaCode, User } from "@/lib/api/types";
import { permissionsFor, type Permission } from "@/lib/permissions";
import * as auth from "./api";

export type SignInOutcome =
  | { kind: "signed-in"; user: User; mfaEnrollmentRequired: boolean }
  | { kind: "mfa-required" };

interface SessionValue {
  user: User | null;
  status: "loading" | "authenticated" | "anonymous";
  signIn: (email: string, password: string) => Promise<SignInOutcome>;
  completeMfa: (code: MfaCode) => Promise<User>;
  signOut: () => Promise<void>;
  refresh: () => Promise<void>;
  setUser: (user: User) => void;
  isStaff: boolean;
  /** UI hint only. Every request is authorised again by the backend. */
  can: (permission: Permission) => boolean;
}

const SessionContext = React.createContext<SessionValue | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [user, setUserState] = React.useState<User | null>(null);
  const [status, setStatus] = React.useState<SessionValue["status"]>("loading");

  const setUser = React.useCallback((u: User) => {
    setUserState(u);
    setStatus("authenticated");
  }, []);

  const refresh = React.useCallback(async () => {
    try {
      const u = await auth.currentUser();
      setUserState(u);
      setStatus(u ? "authenticated" : "anonymous");
    } catch {
      setUserState(null);
      setStatus("anonymous");
    }
  }, []);

  React.useEffect(() => {
    void refresh();
  }, [refresh]);

  const signIn = React.useCallback(
    async (email: string, password: string): Promise<SignInOutcome> => {
      const result = await auth.login(email, password);
      // A session waiting for its second factor is NOT signed in: the backend rejects it everywhere but MFA verify.
      if (result.mfa_required) return { kind: "mfa-required" };
      setUser(result.user);
      return { kind: "signed-in", user: result.user, mfaEnrollmentRequired: !!result.mfa_enrollment_required };
    },
    [setUser],
  );

  const completeMfa = React.useCallback(
    async (code: MfaCode) => {
      const result = await auth.verifyMfa(code);
      setUser(result.user);
      return result.user;
    },
    [setUser],
  );

  const signOut = React.useCallback(async () => {
    try {
      await auth.logout();
    } finally {
      setUserState(null);
      setStatus("anonymous");
    }
  }, []);

  const value = React.useMemo<SessionValue>(() => {
    const perms = permissionsFor(user?.roles ?? []);
    return {
      user,
      status,
      signIn,
      completeMfa,
      signOut,
      refresh,
      setUser,
      isStaff: perms.has("admin.access"),
      can: (p) => perms.has(p),
    };
  }, [user, status, signIn, completeMfa, signOut, refresh, setUser]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionValue {
  const ctx = React.useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used inside <SessionProvider>");
  return ctx;
}
