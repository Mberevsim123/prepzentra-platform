/**
 * Identity & account self-service. Relies on the backend's HttpOnly session cookie + CSRF token; the
 * CSRF token is replaced whenever the backend rotates the session (login, MFA verify/confirm).
 */

import { apiRequest, setCsrfToken } from "@/lib/api/client";
import type {
  Consents,
  ConsentPurpose,
  DataExport,
  LoginResult,
  Message,
  MfaCode,
  MfaConfirmation,
  MfaEnrollment,
  ProfileUpdate,
  RegisterInput,
  SessionInfo,
  SupportRequestInput,
  SupportTicket,
  User,
} from "@/lib/api/types";

// ------------------------------------------------------------------------------------------------ sign-in
export async function login(email: string, password: string): Promise<LoginResult> {
  const result = await apiRequest<LoginResult>("/auth/login", { method: "POST", body: { email, password, client: "browser" } });
  setCsrfToken(result.csrf_token);
  return result;
}

/** Second factor for a session the backend marked `mfa_required`. Rotates the session. */
export async function verifyMfa(code: MfaCode): Promise<LoginResult> {
  // Google redirects back to the site with a pending session but no in-memory CSRF token.
  const { csrf_token } = await apiRequest<{ csrf_token: string }>("/auth/csrf");
  setCsrfToken(csrf_token);
  const result = await apiRequest<LoginResult>("/auth/mfa/verify", { method: "POST", body: code });
  setCsrfToken(result.csrf_token);
  return result;
}

/** Fresh MFA proof for high-risk staff actions (refund approval, reconciliation). Valid for a short window. */
export const stepUp = (code: MfaCode): Promise<Message> =>
  apiRequest("/auth/mfa/step-up", { method: "POST", body: code });

export const enrollMfa = (): Promise<MfaEnrollment> =>
  apiRequest("/auth/mfa/enroll", { method: "POST" });

export async function confirmMfa(code: string): Promise<MfaConfirmation> {
  const result = await apiRequest<MfaConfirmation>("/auth/mfa/confirm", { method: "POST", body: { code } });
  setCsrfToken(result.csrf_token);
  return result;
}

export const register = (input: RegisterInput): Promise<Message> =>
  apiRequest("/auth/register", { method: "POST", body: input });

export const verifyEmail = (token: string): Promise<Message> =>
  apiRequest("/auth/verify-email", { method: "POST", body: { token } });

export const resendVerification = (email: string): Promise<Message> =>
  apiRequest("/auth/verify-email/resend", { method: "POST", body: { email } });

export const requestPasswordReset = (email: string): Promise<Message> =>
  apiRequest("/auth/password/reset-request", { method: "POST", body: { email } });

export const resetPassword = (token: string, password: string): Promise<Message> =>
  apiRequest("/auth/password/reset", { method: "POST", body: { token, new_password: password } });

export const changePassword = (current: string, next: string): Promise<Message> =>
  apiRequest("/auth/password/change", { method: "POST", body: { current_password: current, new_password: next } });

export async function currentUser(): Promise<User | null> {
  try {
    const { csrf_token } = await apiRequest<{ csrf_token: string }>("/auth/csrf");
    setCsrfToken(csrf_token);
    return await apiRequest<User>("/me");
  } catch (error) {
    // 401 = no session, or a session still waiting for its second factor: treat both as signed out.
    if ((error as { status?: number }).status === 401) return null;
    throw error;
  }
}

export async function logout(): Promise<void> {
  await apiRequest("/auth/logout", { method: "POST" });
  setCsrfToken(null);
}

// ------------------------------------------------------------------------------------------------ profile & security
export const updateProfile = (input: ProfileUpdate): Promise<User> =>
  apiRequest("/me", { method: "PATCH", body: input });

export const listSessions = (): Promise<SessionInfo[]> => (apiRequest("/me/sessions"));

export const revokeSession = (id: string): Promise<void> =>
  apiRequest(`/me/sessions/${id}`, { method: "DELETE" });

export const revokeOtherSessions = (): Promise<Message> =>
  apiRequest("/me/sessions/revoke-others", { method: "POST" });

// ------------------------------------------------------------------------------------------------ privacy (NDPA)
export const getConsents = (): Promise<Consents> => (apiRequest("/me/consents"));

export const setConsent = (purpose: ConsentPurpose, granted: boolean): Promise<Consents> =>
  apiRequest("/me/consents", { method: "POST", body: { purpose, granted } });

export const exportMyData = (): Promise<DataExport> => (apiRequest("/me/data-export"));

export const requestDeletion = (reason: string | null): Promise<SupportTicket> =>
  apiRequest("/me/deletion-request", { method: "POST", body: { confirm: true, reason } });

// ------------------------------------------------------------------------------------------------ support
export const submitSupportRequest = (input: SupportRequestInput): Promise<SupportTicket> =>
  apiRequest("/support/requests", { method: "POST", body: input });

export const mySupportRequests = (): Promise<SupportTicket[]> =>
  apiRequest("/me/support/requests");
