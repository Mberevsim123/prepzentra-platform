/** Links for the customer-support channels. Numbers come from `config` (NEXT_PUBLIC_SUPPORT_*). */

import { config } from "./config";

const digits = (phone: string) => phone.replace(/\D/g, "");
const dial = (phone: string) => (phone.trim().startsWith("+") ? "+" : "") + digits(phone);

/** WhatsApp click-to-chat (free; opens the app or WhatsApp Web) with an optional pre-filled message. */
export function whatsappLink(message?: string): string {
  const text = message ? `?text=${encodeURIComponent(message)}` : "";
  return `https://wa.me/${digits(config.supportWhatsapp)}${text}`;
}

export const phoneLink = (): string => `tel:${dial(config.supportPhone)}`;

/** Opens the phone's SMS app addressed to support (works on iOS and Android). */
export function smsLink(message?: string): string {
  return `sms:${dial(config.supportSms)}${message ? `?&body=${encodeURIComponent(message)}` : ""}`;
}

export function emailLink(subject?: string): string {
  return `mailto:${config.supportEmail}${subject ? `?subject=${encodeURIComponent(subject)}` : ""}`;
}
