import {
  Activity,
  BadgePercent,
  Bot,
  BookOpenCheck,
  BriefcaseBusiness,
  ClipboardCheck,
  CreditCard,
  DownloadCloud,
  FileText,
  FolderTree,
  GraduationCap,
  Images,
  KeyRound,
  LayoutDashboard,
  LibraryBig,
  LifeBuoy,
  ListChecks,
  Mail,
  ReceiptText,
  RotateCcw,
  Scale,
  ScrollText,
  ShoppingBag,
  Users,
  Webhook,
  type LucideIcon,
} from "lucide-react";
import type { Permission } from "@/lib/permissions";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  /** Any one of these permissions shows the item (mirrors the endpoint the page reads first). */
  anyOf: Permission[];
}

export const ADMIN_NAV: { group: string; items: NavItem[] }[] = [
  { group: "Overview", items: [{ href: "/admin", label: "Dashboard", icon: LayoutDashboard, anyOf: ["admin.access"] }] },
  {
    group: "AI agents",
    items: [{ href: "/admin/agents", label: "AI agents", icon: Bot, anyOf: ["agents.run", "agents.approve", "agents.read"] }],
  },
  {
    group: "Catalogue",
    items: [
      { href: "/admin/products", label: "Materials", icon: LibraryBig, anyOf: ["products.read"] },
      { href: "/admin/review-queue", label: "Review queue", icon: ClipboardCheck, anyOf: ["products.read"] },
      { href: "/admin/taxonomy", label: "Categories & partners", icon: FolderTree, anyOf: ["catalogue.manage", "jobs.create"] },
      { href: "/admin/media", label: "Media library", icon: Images, anyOf: ["products.read"] },
    ],
  },
  {
    group: "Examination practice",
    items: [
      { href: "/admin/question-bank", label: "Question bank", icon: ListChecks, anyOf: ["questions.read"] },
      { href: "/admin/practice-plans", label: "Practice plans", icon: GraduationCap, anyOf: ["subscriptions.plans.manage"] },
    ],
  },
  {
    group: "Sales & finance",
    items: [
      { href: "/admin/orders", label: "Orders", icon: ShoppingBag, anyOf: ["orders.read_all"] },
      { href: "/admin/payments", label: "Payments", icon: CreditCard, anyOf: ["payments.read_all"] },
      { href: "/admin/refunds", label: "Refunds", icon: RotateCcw, anyOf: ["payments.read_all"] },
      { href: "/admin/reconciliation", label: "Reconciliation", icon: Scale, anyOf: ["payments.reconcile"] },
      { href: "/admin/webhooks", label: "Webhook events", icon: Webhook, anyOf: ["payments.reconcile"] },
      { href: "/admin/discounts", label: "Discount codes", icon: BadgePercent, anyOf: ["discounts.manage"] },
      { href: "/admin/receipts", label: "Receipts", icon: ReceiptText, anyOf: ["receipts.read_all"] },
    ],
  },
  {
    group: "Content",
    items: [
      { href: "/admin/jobs", label: "Job updates", icon: BriefcaseBusiness, anyOf: ["jobs.create"] },
      { href: "/admin/pages", label: "Pages", icon: FileText, anyOf: ["pages.manage"] },
    ],
  },
  {
    group: "Customers",
    items: [
      { href: "/admin/users", label: "Users", icon: Users, anyOf: ["users.read"] },
      { href: "/admin/support", label: "Support", icon: LifeBuoy, anyOf: ["support.manage"] },
      { href: "/admin/entitlements", label: "Entitlements", icon: BookOpenCheck, anyOf: ["entitlements.read"] },
      { href: "/admin/downloads", label: "Download log", icon: DownloadCloud, anyOf: ["audit.read"] },
      { href: "/admin/notifications", label: "Email log", icon: Mail, anyOf: ["notifications.read"] },
    ],
  },
  {
    group: "System",
    items: [
      { href: "/admin/roles", label: "Roles & permissions", icon: KeyRound, anyOf: ["roles.assign"] },
      { href: "/admin/audit", label: "Audit log", icon: ScrollText, anyOf: ["audit.read"] },
      { href: "/admin/operations", label: "Background jobs", icon: Activity, anyOf: ["operations.manage"] },
    ],
  },
];

export const ALL_ITEMS = ADMIN_NAV.flatMap((g) => g.items);
