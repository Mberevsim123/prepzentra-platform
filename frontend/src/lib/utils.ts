import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

/*
 * One display format for the whole site, matching receipts and e-mails:
 *   money  ₦17,000.00   (the ₦ sign, thousands separators, always two decimals)
 *   time   10 Dec 2026, 5:29 PM   Nigeria time (West Africa Time), 12-hour clock, whatever the viewer's device says
 */
export const NIGERIA_TZ = "Africa/Lagos";

const nairaFmt = new Intl.NumberFormat("en-NG", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** Format integer kobo for display. Display only: amounts are never computed or authorised on the client. */
export function formatNaira(kobo: number, _opts: { exact?: boolean } = {}): string {
  const sign = kobo < 0 ? "-" : "";
  return `${sign}₦${nairaFmt.format(Math.abs(kobo) / 100)}`;
}

const dateFmt = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: NIGERIA_TZ });
const timeFmt = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", hour12: true, timeZone: NIGERIA_TZ });

export function formatDate(iso: string | null | undefined): string {
  return iso ? dateFmt.format(new Date(iso)) : "—";
}

/** 17,000.00 — the amount without the ₦ sign, for a column whose heading already shows "₦". */
export function formatAmount(kobo: number): string {
  return `${kobo < 0 ? "-" : ""}${nairaFmt.format(Math.abs(kobo) / 100)}`;
}

/** "10 Dec 2026, 5:29 PM" in Nigeria time. */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return `${dateFmt.format(d)}, ${clock(d)}`;
}

/** "5:29 PM" in Nigeria time. */
export function formatTime(iso: string | null | undefined): string {
  return iso ? clock(new Date(iso)) : "—";
}

/** The time with a non-breaking space before AM/PM, so "5:29 PM" never wraps onto two lines. */
function clock(d: Date): string {
  return timeFmt.format(d).replace(/\s+(?=[AP]M$)/, "\u00a0");
}

/** Nigeria calendar day (YYYY-MM-DD) of an instant. */
export function nigeriaDay(d: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: NIGERIA_TZ }).format(d);
}

/** Value for a datetime-local input showing an instant in Nigeria time (UTC+1 all year, no daylight saving). */
export function toNigeriaInput(iso: string | null | undefined): string | undefined {
  if (!iso) return undefined;
  return new Date(new Date(iso).getTime() + 3_600_000).toISOString().slice(0, 16);
}

/** A datetime-local value typed as Nigeria time, as a UTC ISO instant. */
export function fromNigeriaInput(value: string): string {
  return new Date(`${value.length === 16 ? `${value}:00` : value}+01:00`).toISOString();
}

/** "3 days left" / "Closes today" / "Closed" for application deadlines. */
export function deadlineLabel(iso: string | null, now: Date = new Date()): { label: string; tone: "ok" | "soon" | "closed" } {
  if (!iso) return { label: "Rolling deadline", tone: "ok" };
  const days = Math.ceil((new Date(iso).getTime() - now.getTime()) / 86_400_000);
  if (days < 0) return { label: "Applications closed", tone: "closed" };
  if (days === 0) return { label: "Closes today", tone: "soon" };
  if (days <= 7) return { label: `${days} day${days === 1 ? "" : "s"} left`, tone: "soon" };
  return { label: `Closes ${formatDate(iso)}`, tone: "ok" };
}

export function titleCase(code: string): string {
  return code
    .toLowerCase()
    .split("_")
    .map((w) => (w ? w[0]!.toUpperCase() + w.slice(1) : w))
    .join(" ");
}

const EMPLOYMENT_LABELS: Record<string, string> = {
  FULL_TIME: "Full-time",
  PART_TIME: "Part-time",
  CONTRACT: "Contract",
  INTERNSHIP: "Internship",
  NYSC: "NYSC placement",
  GRADUATE_TRAINEE: "Graduate trainee",
  VOLUNTEER: "Volunteer",
};

export const employmentLabel = (value: string | null | undefined): string | null =>
  value ? (EMPLOYMENT_LABELS[value] ?? titleCase(value.replace(/_/g, " "))) : null;

/** "IN_PROGRESS" → "In progress". For backend enum values shown to people. */
export const humanize = (value: string | null | undefined): string =>
  value ? value.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase()) : "—";

/** Current hour (0–23) in Nigeria. */
export function nigeriaHour(d: Date = new Date()): number {
  return Number(new Intl.DateTimeFormat("en-GB", { hour: "2-digit", hourCycle: "h23", timeZone: NIGERIA_TZ }).format(d));
}
