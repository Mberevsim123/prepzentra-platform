"use client";

import { Ban, Download, KeyRound, LockOpen, LogOut, MailCheck, RefreshCw, ShieldOff, Trash2, UserCheck, UserPlus } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Modal, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/overlays";
import { Alert, Badge } from "@/components/ui/primitives";
import { useSession } from "@/features/auth/session-provider";
import type { AdminEntitlement, StaffRole, SupportAdmin, User } from "@/lib/api/types";
import { stateName } from "@/lib/nigeria";
import { ROLE_LABELS, type RoleName } from "@/lib/permissions";
import { formatDate, formatDateTime, humanize } from "@/lib/utils";
import * as api from "../api";
import {
  AdminHeader, DataTable, Drawer, DrawerSection, FilterSelect, FormDialog, JsonBlock, KeyValues, Mono, Pager, SearchBox, SecurityNote, shortId,
  StatusPill, Toolbar, useAction, useDialog, useList, useLoad,
} from "../components/kit";

const ROLES = Object.keys(ROLE_LABELS) as RoleName[];
/** Roles staff can grant or remove. The single super admin is created once and never assigned through the console. */
const ASSIGNABLE = ROLES.filter((r) => r !== "customer" && r !== "super_admin");

function downloadJson(data: unknown, name: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  Object.assign(document.createElement("a"), { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

// ================================================================================================ users
const ROLE_HINTS: Partial<Record<RoleName, string>> = {
  editor: "Creates and edits materials, posts and pages",
  publisher: "Approves rights and publishes materials",
  finance_officer: "Payments, refunds and reconciliation",
  support_officer: "Customer requests and downloads",
  administrator: "Users, roles and operations",
  audit_reader: "Read-only access to the audit log",
};

export function UsersSection() {
  const { can } = useSession();
  const [adding, setAdding] = React.useState(false);
  const [version, setVersion] = React.useState(0);
  return (
    <>
      <AdminHeader
        title="Users"
        description="Customer and staff accounts. Every action is recorded in the audit log."
        actions={can("roles.assign") ? <Button onClick={() => setAdding(true)}><UserPlus /> Add staff member</Button> : null}
      />
      <AddStaffDialog open={adding} onOpenChange={setAdding} onCreated={() => setVersion((v) => v + 1)} />
      <Tabs defaultValue="customers" key={version}>
        <TabsList>
          <TabsTrigger value="customers">Customers</TabsTrigger>
          <TabsTrigger value="all">All accounts & staff</TabsTrigger>
        </TabsList>
        <TabsContent value="customers" className="mt-6"><UserList kind="customers" /></TabsContent>
        <TabsContent value="all" className="mt-6"><UserList kind="all" /></TabsContent>
      </Tabs>
    </>
  );
}

function AddStaffDialog({ open, onOpenChange, onCreated }: { open: boolean; onOpenChange: (o: boolean) => void; onCreated: () => void }) {
  const { exec, busy } = useAction();
  const [roles, setRoles] = React.useState<StaffRole[]>([]);
  const [usePassword, setUsePassword] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  React.useEffect(() => { if (open) { setRoles([]); setUsePassword(false); setError(null); } }, [open]);
  const toggle = (r: StaffRole) => setRoles((cur) => (cur.includes(r) ? cur.filter((x) => x !== r) : [...cur, r]));

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const email = String(f.get("email") ?? "").trim();
    const name = String(f.get("full_name") ?? "").trim();
    const password = usePassword ? String(f.get("temporary_password") ?? "") : "";
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return setError("Enter a valid email address.");
    if (name.length < 2) return setError("Enter the person's full name.");
    if (!roles.length) return setError("Choose at least one role.");
    if (usePassword && password.length < 10) return setError("The temporary password needs at least 10 characters.");
    setError(null);
    const r = await exec("staff", () => api.createStaff({ email, full_name: name, roles, temporary_password: password || null }));
    if (!r) return;
    toast.success(
      r.created
        ? `${name} added. ${password ? "Share the temporary password securely; an" : "An"} invitation to set a password was emailed.`
        : `${email} already had an account; the roles were added.`,
    );
    onCreated();
    onOpenChange(false);
  }

  return (
    <Modal open={open} onOpenChange={onOpenChange} title="Add staff member" description="They get an email to set their password, then must turn on two-step verification before the console opens.">
      <form onSubmit={submit} noValidate className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block text-sm">
            <span className="mb-1 block font-medium text-navy-950">Full name</span>
            <input name="full_name" autoComplete="off" maxLength={120} className="h-10 w-full rounded-md border border-input px-3 text-sm" />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block font-medium text-navy-950">Work email</span>
            <input name="email" type="email" autoComplete="off" className="h-10 w-full rounded-md border border-input px-3 text-sm" />
          </label>
        </div>
        <fieldset>
          <legend className="mb-1.5 text-sm font-medium text-navy-950">Roles</legend>
          <div className="grid gap-2 sm:grid-cols-2">
            {ASSIGNABLE.map((r) => {
              const on = roles.includes(r as StaffRole);
              return (
                <label key={r} className={`flex cursor-pointer items-start gap-2.5 rounded-md border px-3 py-2 text-sm transition-colors ${on ? "border-primary bg-primary/5" : "border-border hover:bg-slate-50"}`}>
                  <input type="checkbox" checked={on} onChange={() => toggle(r as StaffRole)} className="mt-0.5 size-4 accent-blue-600" />
                  <span>
                    <span className="block font-medium text-navy-950">{ROLE_LABELS[r]}</span>
                    <span className="block text-xs text-slate-500">{ROLE_HINTS[r]}</span>
                  </span>
                </label>
              );
            })}
          </div>
        </fieldset>
        <div className="rounded-md border border-border p-3">
          <label className="flex items-center gap-2 text-sm text-navy-950">
            <input type="checkbox" checked={usePassword} onChange={(e) => setUsePassword(e.target.checked)} className="size-4" />
            Also set a temporary password (if email may not arrive)
          </label>
          {usePassword ? (
            <input name="temporary_password" type="text" autoComplete="new-password" minLength={10} maxLength={128} placeholder="At least 10 characters, not containing their email name"
              className="mt-2 h-10 w-full rounded-md border border-input px-3 font-mono text-sm" />
          ) : null}
        </div>
        {error ? <p role="alert" className="text-sm text-red-700">{error}</p> : null}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" loading={busy === "staff"}><UserPlus /> Add staff member</Button>
        </div>
      </form>
    </Modal>
  );
}

function UserList({ kind }: { kind: "customers" | "all" }) {
  const list = useList((q) => (kind === "customers" ? api.listCustomers(q) : api.listUsers(q)), { q: "", status: "", role: "" });
  const [selected, setSelected] = React.useState<User | null>(null);
  return (
    <>
      <Toolbar>
        <SearchBox label="Search users" placeholder="Name, email or phone" value={list.filters.q} onChange={(v) => list.setFilter("q", v)} />
        <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["ACTIVE", "SUSPENDED", "LOCKED"]} />
        {kind === "all" ? <FilterSelect label="Role" value={list.filters.role} onChange={(v) => list.setFilter("role", v)} options={ROLES.map((r) => ({ value: r, label: ROLE_LABELS[r] }))} /> : null}
      </Toolbar>
      <DataTable
        caption="Users"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        onRowClick={setSelected}
        columns={[
          { header: "Name", cell: (u) => u.full_name ?? "—" },
          { header: "Email", cell: (u) => u.email },
          { header: "Roles", cell: (u) => <div className="flex flex-wrap gap-1">{(u.roles ?? []).map((r) => <Badge key={r} tone={r === "customer" ? "neutral" : "navy"}>{ROLE_LABELS[r as RoleName] ?? r}</Badge>)}</div> },
          { header: "Verified", cell: (u) => (u.verified_at ? "Yes" : <span className="text-amber-800">No</span>) },
          { header: "Joined", cell: (u) => formatDate(u.created_at) },
          { header: "Status", cell: (u) => <StatusPill status={u.status} /> },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <Drawer open={!!selected} onClose={() => setSelected(null)} title={selected?.full_name ?? selected?.email ?? ""}>
        {selected ? <UserDetail id={selected.id} onChanged={list.reload} /> : null}
      </Drawer>
    </>
  );
}

function UserDetail({ id, onChanged }: { id: string; onChanged: () => void }) {
  const { can, user: me } = useSession();
  const overview = useLoad(() => api.userOverview(id), [id]);
  const { exec, busy } = useAction();
  const status = useDialog<"ACTIVE" | "SUSPENDED">();
  const mfa = useDialog();
  const erase = useDialog();
  const [exported, setExported] = React.useState<unknown>(null);
  const u = overview.data?.user;
  const refresh = () => { overview.reload(); onChanged(); };
  if (overview.loading && !u) return <p className="p-5 text-sm text-slate-600">Loading…</p>;
  if (!u) return <p className="p-5 text-sm text-red-700">Couldn't load this account.</p>;
  const self = u.id === me?.id;

  const simple = async (key: string, fn: () => Promise<unknown>, msg: string) => { if (await exec(key, fn, msg)) refresh(); };

  return (
    <>
      <DrawerSection title="Account" actions={<StatusPill status={u.status} />}>
        <KeyValues items={[
          ["Email", u.email], ["Phone", u.phone], ["Region", u.region ? humanize(u.region) : "—"], ["State", stateName(u.state_of_origin) ?? "—"],
          ["Email verified", u.verified_at ? formatDateTime(u.verified_at) : "Not verified"], ["Two-step verification", u.mfa_enabled ? "On" : "Off"],
          ["Joined", formatDateTime(u.created_at)], ["ID", <Mono key="id">{u.id}</Mono>],
        ]} />
      </DrawerSection>
      <DrawerSection title="Activity">
        <KeyValues items={[
          ["Orders", String((overview.data?.orders as { total?: number })?.total ?? "—")], ["Paid orders", String((overview.data?.orders as { paid?: number })?.paid ?? "—")],
          ["Active materials", String((overview.data?.entitlements as { active?: number })?.active ?? "—")], ["Open support requests", String((overview.data?.support_requests as { open?: number })?.open ?? "—")],
        ]} />
      </DrawerSection>
      {can("roles.assign") ? (
        <DrawerSection title="Roles">
          {self ? <p className="mb-3 text-xs text-slate-600">You can't change your own roles.</p> : null}
          <ul className="grid gap-2 sm:grid-cols-2">
            {ASSIGNABLE.map((r) => {
              const has = u.roles?.includes(r);
              return (
                <li key={r} className="flex items-center justify-between gap-2 rounded-md border border-border px-3 py-2 text-sm">
                  <span>{ROLE_LABELS[r]}</span>
                  <Button size="sm" variant={has ? "ghost" : "outline"} disabled={self} loading={busy === `role-${r}`}
                    onClick={() => simple(`role-${r}`, () => api.changeRole(u.id, r as StaffRole, has ? "remove" : "assign"), has ? `Removed ${ROLE_LABELS[r]}.` : `Assigned ${ROLE_LABELS[r]}.`)}>
                    {has ? "Remove" : "Assign"}
                  </Button>
                </li>
              );
            })}
          </ul>
          <div className="mt-3"><SecurityNote>Staff roles take effect at the user's next request. New staff must set up two-step verification before using the console.</SecurityNote></div>
        </DrawerSection>
      ) : null}
      {can("users.manage") || can("users.security") ? (
        <DrawerSection title="Account actions">
          <div className="flex flex-wrap gap-2">
            {can("users.manage") && u.status === "ACTIVE" && !self ? <Button size="sm" variant="destructive" onClick={() => status.open("SUSPENDED")}><Ban /> Suspend</Button> : null}
            {can("users.manage") && u.status === "SUSPENDED" ? <Button size="sm" onClick={() => status.open("ACTIVE")}><UserCheck /> Reactivate</Button> : null}
            {can("users.manage") ? <Button size="sm" variant="outline" loading={busy === "sess"} onClick={() => simple("sess", () => api.revokeUserSessions(u.id), "All sessions signed out.")}><LogOut /> Sign out everywhere</Button> : null}
            {can("users.manage") && !u.verified_at ? <Button size="sm" variant="outline" loading={busy === "ver"} onClick={() => simple("ver", () => api.resendUserVerification(u.id), "Verification email sent.")}><MailCheck /> Resend verification</Button> : null}
            {can("users.security") && u.status === "LOCKED" ? <Button size="sm" variant="outline" loading={busy === "unl"} onClick={() => simple("unl", () => api.unlockUser(u.id), "Account unlocked.")}><LockOpen /> Unlock</Button> : null}
            {can("users.security") ? <Button size="sm" variant="outline" loading={busy === "pw"} onClick={() => simple("pw", () => api.sendPasswordReset(u.id), "Password reset email sent.")}><KeyRound /> Send password reset</Button> : null}
            {can("users.security") && u.mfa_enabled ? <Button size="sm" variant="outline" onClick={() => mfa.open(true)}><ShieldOff /> Reset two-step</Button> : null}
          </div>
        </DrawerSection>
      ) : null}
      {can("privacy.manage") ? (
        <DrawerSection title="Data protection (NDPA)">
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" loading={busy === "exp"} onClick={async () => { const d = await exec("exp", () => api.exportUserData(u.id), "Export ready."); if (d) { setExported(d); downloadJson(d, `user-${shortId(u.id)}-export.json`); } }}><Download /> Export data</Button>
            {!self ? <Button size="sm" variant="destructive" onClick={() => erase.open(true)}><Trash2 /> Erase personal data</Button> : null}
          </div>
          {exported ? <div className="mt-3"><JsonBlock value={exported} /></div> : null}
        </DrawerSection>
      ) : null}
      <FormDialog {...status.props} title={status.target === "SUSPENDED" ? "Suspend account" : "Reactivate account"} description={status.target === "SUSPENDED" ? "The user is signed out and can't sign in or buy until reactivated." : undefined}
        fields={[{ name: "reason", label: "Reason", type: "textarea", required: true, minLength: 3, maxLength: 500 }]} submitLabel="Confirm" tone={status.target === "SUSPENDED" ? "destructive" : "primary"}
        onSubmit={async (v) => { const r = await exec("status", () => api.changeStatus(u.id, status.target!, String(v.reason)), "Status updated."); if (r) refresh(); return !!r; }} />
      <FormDialog {...mfa.props} title="Reset two-step verification" description="Use only after confirming the person's identity through a separate channel."
        fields={[{ name: "reason", label: "How identity was confirmed", type: "textarea", required: true, minLength: 5, maxLength: 500 }]} submitLabel="Reset" tone="destructive"
        onSubmit={async (v) => { const r = await exec("mfa", () => api.resetUserMfa(u.id, String(v.reason)), "Two-step verification reset."); if (r) refresh(); return !!r; }} />
      <FormDialog {...erase.props} title="Erase personal data" description="Irreversible. Personal details are removed; financial records are kept in anonymised form as required by law."
        warning={<Alert tone="danger">This can't be undone.</Alert>}
        fields={[{ name: "reason", label: "Reason / legal basis", type: "textarea", required: true, minLength: 5, maxLength: 500 }, { name: "support_request_id", label: "Related support request ID", maxLength: 40 }, { name: "confirm", label: "I confirm this erasure request has been verified.", type: "checkbox" }]}
        submitLabel="Erase permanently" tone="destructive"
        onSubmit={async (v) => {
          if (!v.confirm) return toast.error("Tick the confirmation box."), false;
          const r = await exec("erase", () => api.eraseUser(u.id, String(v.reason), String(v.support_request_id) || null), "Personal data erased.");
          if (r) refresh();
          return !!r;
        }} />
    </>
  );
}

// ================================================================================================ support
export function SupportSection() {
  const { user: me, can } = useSession();
  const list = useList((q) => api.listSupport(q), { status: "OPEN", category: "" });
  const [selected, setSelected] = React.useState<SupportAdmin | null>(null);
  const staff = useLoad(() => (can("users.read") ? api.listUsers({ role: "support_officer", page_size: 100 }).then((p) => p.items) : Promise.resolve([] as User[])), []);
  const { exec, busy } = useAction();
  const update = useDialog<SupportAdmin>();
  return (
    <>
      <AdminHeader title="Support" description="Customer requests. Payment issues: check the payment and webhook log before replying; never ask for card details." />
      <Toolbar>
        <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED"]} />
        <FilterSelect label="Category" value={list.filters.category} onChange={(v) => list.setFilter("category", v)} options={["general", "payment", "download", "data_request", "account"]} />
      </Toolbar>
      <DataTable
        caption="Support requests"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        onRowClick={async (t) => setSelected(await api.getSupport(t.id).catch(() => t))}
        empty="No requests in this view."
        columns={[
          { header: "Subject", cell: (t) => t.subject },
          { header: "Category", cell: (t) => humanize(t.category) },
          { header: "Assigned", cell: (t) => (t.assigned_to ? (t.assigned_to === me?.id ? "Me" : shortId(t.assigned_to)) : <span className="text-amber-800">Unassigned</span>) },
          { header: "Received", cell: (t) => formatDateTime(t.created_at) },
          { header: "Status", cell: (t) => <StatusPill status={t.status} /> },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <Drawer open={!!selected} onClose={() => setSelected(null)} title={selected?.subject ?? ""}>
        {selected ? (
          <>
            <DrawerSection title="Request" actions={<StatusPill status={selected.status} />}>
              <KeyValues items={[["Category", humanize(selected.category)], ["Customer", shortId(selected.user_id)], ["Order", shortId(selected.order_id)], ["Received", formatDateTime(selected.created_at)], ["Assigned to", selected.assigned_to ? shortId(selected.assigned_to) : "Unassigned"], ["Resolution", selected.resolution ?? "—"]]} />
              <p className="mt-4 whitespace-pre-wrap rounded-md border border-border bg-slate-50 p-3 text-sm text-navy-950">{selected.message}</p>
            </DrawerSection>
            {selected.user_id && can("users.read") ? <SupportCustomer userId={selected.user_id} /> : null}
            <DrawerSection title="Actions">
              <div className="flex flex-wrap items-center gap-2">
                {selected.assigned_to !== me?.id ? <Button size="sm" variant="outline" loading={busy === "me"} onClick={async () => { const r = await exec("me", () => api.assignSupport(selected.id, me!.id), "Assigned to you."); if (r) { setSelected(r); list.reload(); } }}><UserPlus /> Assign to me</Button> : null}
                {staff.data?.length ? (
                  <select aria-label="Assign to" className="h-9 rounded-md border border-input bg-white px-2 text-sm" value="" onChange={async (e) => { const to = e.target.value; if (!to) return; const r = await exec("as", () => api.assignSupport(selected.id, to), "Assigned."); if (r) { setSelected(r); list.reload(); } }}>
                    <option value="">Assign to…</option>
                    {staff.data.filter((s) => s.id !== me?.id).map((s) => <option key={s.id} value={s.id}>{s.full_name ?? s.email}</option>)}
                  </select>
                ) : null}
                <Button size="sm" onClick={() => update.open(selected)}>Update status</Button>
              </div>
            </DrawerSection>
          </>
        ) : null}
      </Drawer>
      <FormDialog {...update.props} title="Update request"
        fields={[
          { name: "status", label: "Status", type: "select", required: true, options: ["OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED"].map((s) => ({ value: s, label: humanize(s) })), defaultValue: update.target?.status },
          { name: "resolution", label: "Resolution note", type: "textarea", maxLength: 5000, defaultValue: update.target?.resolution },
        ]}
        submitLabel="Save"
        onSubmit={async (v) => { const r = await exec("upd", () => api.updateSupport(update.target!.id, String(v.status), String(v.resolution) || null), "Request updated."); if (r) { setSelected(r); list.reload(); } return !!r; }} />
    </>
  );
}

// ================================================================================================ entitlements
export function EntitlementsSection() {
  const { can } = useSession();
  const list = useList((q) => api.listEntitlements(q), { status: "", watermark_status: "", awaiting_file: "" });
  const [selected, setSelected] = React.useState<AdminEntitlement | null>(null);
  const { exec, busy } = useAction();
  const status = useDialog<"ACTIVE" | "REVOKED">();
  const extra = useDialog();
  const refresh = (e?: AdminEntitlement) => { if (e) setSelected(e); list.reload(); };
  return (
    <>
      <AdminHeader title="Entitlements" description="Who can download what. Revoking access stops new downloads immediately." />
      <Toolbar>
        <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["ACTIVE", "REVOKED"]} />
        <FilterSelect label="Watermark" value={list.filters.watermark_status} onChange={(v) => list.setFilter("watermark_status", v)} options={["PENDING", "READY"]} />
        <FilterSelect label="Awaiting PDF" value={list.filters.awaiting_file} onChange={(v) => list.setFilter("awaiting_file", v)} options={[{ value: "true", label: "Yes" }, { value: "false", label: "No" }]} />
      </Toolbar>
      <DataTable
        caption="Entitlements"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        onRowClick={async (e) => setSelected(await api.getEntitlement(e.id).catch(() => e))}
        columns={[
          { header: "Material", cell: (e) => <span className="line-clamp-1">{e.title}</span> },
          { header: "Order", cell: (e) => <Mono>{e.order_reference}</Mono> },
          { header: "Downloads", cell: (e) => `${e.downloads_used} / ${e.download_limit}` },
          { header: "Watermark", cell: (e) => e.file_version === null ? "Awaiting PDF" : <StatusPill status={e.watermark_status} /> },
          { header: "Status", cell: (e) => <StatusPill status={e.status} /> },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <Drawer open={!!selected} onClose={() => setSelected(null)} title={selected?.title ?? ""}>
        {selected ? (
          <>
            <DrawerSection title="Entitlement" actions={<StatusPill status={selected.status} />}>
              <KeyValues items={[["Customer", shortId(selected.user_id)], ["Order", selected.order_reference], ["File version", selected.file_version === null ? "Awaiting PDF" : `v${selected.file_version}`], ["Downloads", `${selected.downloads_used} used · ${selected.downloads_remaining} left`], ["Granted", formatDateTime(selected.created_at)], ["Revoke reason", selected.revoke_reason ?? "—"]]} />
            </DrawerSection>
            {can("entitlements.manage") ? (
              <DrawerSection title="Actions">
                <div className="flex flex-wrap gap-2">
                  {selected.status === "ACTIVE" ? <Button size="sm" variant="destructive" onClick={() => status.open("REVOKED")}>Revoke access</Button> : <Button size="sm" onClick={() => status.open("ACTIVE")}>Restore access</Button>}
                  <Button size="sm" variant="outline" onClick={() => extra.open(true)}>Grant extra downloads</Button>
                  <Button size="sm" variant="outline" disabled={selected.file_version === null} loading={busy === "regen"} onClick={async () => { const r = await exec("regen", () => api.regenerateEntitlement(selected.id), "Watermarked copy regeneration queued."); if (r) refresh(r); }}><RefreshCw /> Regenerate file</Button>
                </div>
              </DrawerSection>
            ) : null}
          </>
        ) : null}
      </Drawer>
      <FormDialog {...status.props} title={status.target === "REVOKED" ? "Revoke access" : "Restore access"} fields={[{ name: "reason", label: "Reason", type: "textarea", required: true, minLength: 3, maxLength: 200 }]}
        submitLabel="Confirm" tone={status.target === "REVOKED" ? "destructive" : "primary"}
        onSubmit={async (v) => { const r = await exec("st", () => api.setEntitlementStatus(selected!.id, status.target!, String(v.reason)), "Access updated."); if (r) refresh(r); return !!r; }} />
      <FormDialog {...extra.props} title="Grant extra downloads"
        fields={[{ name: "additional", label: "Additional downloads (1–20)", type: "number", required: true }, { name: "reason", label: "Reason", type: "textarea", required: true, minLength: 5, maxLength: 200 }]}
        submitLabel="Grant"
        onSubmit={async (v) => {
          const n = Number(v.additional);
          if (!Number.isInteger(n) || n < 1 || n > 20) return toast.error("Enter a whole number from 1 to 20."), false;
          const r = await exec("extra", () => api.grantExtraDownloads(selected!.id, n, String(v.reason)), `Granted ${n} extra download${n > 1 ? "s" : ""}.`);
          if (r) refresh(r);
          return !!r;
        }} />
    </>
  );
}

// ================================================================================================ logs
export function DownloadsSection() {
  const list = useList((q) => api.downloadEvents(q), { event: "" });
  return (
    <>
      <AdminHeader title="Download log" description="Grant and redemption events for watermarked downloads (security audit)." />
      <Toolbar><FilterSelect label="Event" value={list.filters.event} onChange={(v) => list.setFilter("event", v)} options={["GRANT_ISSUED", "REDEEMED", "DENIED", "GRANT_EXPIRED"]} /></Toolbar>
      <DataTable caption="Download events" rows={list.data?.items} loading={list.loading} error={list.error} onRetry={list.reload}
        columns={[
          { header: "When", cell: (d) => formatDateTime(d.created_at) },
          { header: "Event", cell: (d) => <StatusPill status={d.event === "REDEEMED" ? "DONE" : d.event === "DENIED" ? "DENIED" : "PENDING"} /> },
          { header: "Type", cell: (d) => humanize(d.event) },
          { header: "Customer", cell: (d) => <Mono>{shortId(d.user_id)}</Mono> },
          { header: "IP address", cell: (d) => <Mono>{d.ip_address ?? "—"}</Mono> },
          { header: "Detail", cell: (d) => d.detail ?? "—" },
        ]} />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
    </>
  );
}

export function NotificationsSection() {
  const list = useList((q) => api.notifications(q), { status: "" });
  return (
    <>
      <AdminHeader title="Email log" description="Delivery status of every email the platform sent." />
      <Toolbar><FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["PENDING", "SENT", "DELIVERED", "FAILED", "BOUNCED", "COMPLAINED"]} /></Toolbar>
      <DataTable caption="Emails" rows={list.data?.items} loading={list.loading} error={list.error} onRetry={list.reload}
        columns={[
          { header: "Sent", cell: (n) => formatDateTime(n.created_at) },
          { header: "Template", cell: (n) => humanize(n.template) },
          { header: "Recipient", cell: (n) => n.recipient },
          { header: "Attempts", cell: (n) => n.attempts },
          { header: "Error", cell: (n) => (n.last_error ? <span className="text-red-700">{n.last_error}</span> : "—") },
          { header: "Status", cell: (n) => <StatusPill status={n.status} /> },
        ]} />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
    </>
  );
}

function SupportCustomer({ userId }: { userId: string }) {
  const user = useLoad(() => api.getUser(userId), [userId]);
  const u = user.data;
  return (
    <DrawerSection title="Customer">
      {user.loading ? <p className="text-sm text-slate-600">Loading…</p> : u ? (
        <KeyValues items={[["Name", u.full_name], ["Email", u.email], ["Phone", u.phone], ["Account", <StatusPill key="s" status={u.status} />], ["Email verified", u.verified_at ? "Yes" : "No"], ["Joined", formatDate(u.created_at)]]} />
      ) : <p className="text-sm text-slate-600">Customer details unavailable.</p>}
    </DrawerSection>
  );
}
