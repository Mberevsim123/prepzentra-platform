import { Clock3, Mail, MessageCircle, MessageSquareText, Phone } from "lucide-react";
import { config } from "@/lib/config";
import { emailLink, phoneLink, smsLink, whatsappLink } from "@/lib/support";

/**
 * Every way to reach a human: WhatsApp chat, phone call, SMS and email. `context` (e.g. an order reference)
 * pre-fills the WhatsApp/SMS message and email subject so support can help faster. Never include secrets here.
 */
export function SupportChannels({ context }: { context?: string }) {
  const message = context ? `Hello PrepZentra support, I need help with ${context}.` : "Hello PrepZentra support, I need help.";
  const channels = [
    { icon: MessageCircle, label: "WhatsApp chat", value: config.supportWhatsapp, href: whatsappLink(message), external: true },
    { icon: Phone, label: "Call us", value: config.supportPhone, href: phoneLink() },
    { icon: MessageSquareText, label: "Send an SMS", value: config.supportSms, href: smsLink(message) },
    { icon: Mail, label: "Email", value: config.supportEmail, href: emailLink(context ? `Help with ${context}` : "Support request") },
  ];
  return (
    <ul className="space-y-4">
      {channels.map(({ icon: Icon, label, value, href, external }) => (
        <li key={label} className="flex gap-3 text-sm">
          <Icon className="mt-0.5 size-5 shrink-0 text-emerald-700" aria-hidden />
          <div>
            <p className="font-medium text-navy-950">{label}</p>
            <a
              href={href}
              className="text-slate-700 underline-offset-4 hover:text-emerald-800 hover:underline"
              {...(external ? { target: "_blank", rel: "noopener noreferrer" } : {})}
            >
              {value}
            </a>
          </div>
        </li>
      ))}
      <li className="flex gap-3 text-sm">
        <Clock3 className="mt-0.5 size-5 shrink-0 text-emerald-700" aria-hidden />
        <div>
          <p className="font-medium text-navy-950">Hours</p>
          <p className="text-slate-700">{config.supportHours}</p>
        </div>
      </li>
    </ul>
  );
}
