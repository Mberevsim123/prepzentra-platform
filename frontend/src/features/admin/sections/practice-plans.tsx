"use client";

import { Archive, BadgeCheck, Plus, ShieldOff } from "lucide-react";
import * as React from "react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/overlays";
import { Alert } from "@/components/ui/primitives";
import { useSession } from "@/features/auth/session-provider";
import { getCatalogue } from "@/features/practice/api";
import { ApiError } from "@/lib/api/client";
import { formatAmount, formatDateTime, formatNaira } from "@/lib/utils";
import {
  AdminHeader, DataTable, Drawer, DrawerSection, FormDialog, KeyValues, Mono, nairaToKobo, Pager, shortId, StatusPill, useAction, useDialog, useList, useLoad,
} from "../components/kit";
import * as api from "../practice-api";

export function PracticePlansSection() {
  const { can } = useSession();
  return (
    <>
      <AdminHeader title="Practice plans" description="Subscriptions to online JAMB, WAEC and NECO practice. They are sold separately from PDF materials." />
      <Tabs defaultValue="plans">
        <TabsList aria-label="Practice plans">
          <TabsTrigger value="plans">Plans</TabsTrigger>
          {can("orders.read_all") ? <TabsTrigger value="subscribers">Subscriptions</TabsTrigger> : null}
        </TabsList>
        <TabsContent value="plans" className="mt-6"><Plans /></TabsContent>
        <TabsContent value="subscribers" className="mt-6"><Subscriptions /></TabsContent>
      </Tabs>
    </>
  );
}

function Plans() {
  const list = useList((q) => api.listPlans(q), {});
  const exams = useLoad(api.listExaminations, []);
  const { exec } = useAction();
  const create = useDialog();
  const [selected, setSelected] = React.useState<api.Plan | null>(null);
  const done = () => { setSelected(null); list.reload(); };
  return (
    <>
      <div className="mb-4 flex justify-end"><Button size="sm" disabled={!exams.data} onClick={() => create.open(true)}><Plus /> New plan</Button></div>
      <DataTable
        caption="Practice plans"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        onRowClick={setSelected}
        empty="No plans yet. Create one, then approve it to put it on sale."
        columns={[
          { header: "Plan", cell: (p) => p.name },
          { header: "Covers", cell: (p) => (p.scope_kind === "ALL" ? "Every examination" : "Chosen examinations") },
          { header: "Length", cell: (p) => `${p.duration_days} days` },
          { header: "Status", cell: (p) => <StatusPill status={p.status} /> },
          { header: "Price (₦)", align: "right", cell: (p) => <span className="font-semibold tabular-nums">{formatAmount(p.price_kobo)}</span> },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <Drawer open={!!selected} onClose={() => setSelected(null)} title={selected?.name ?? ""}>
        {selected ? <PlanDetail plan={selected} exams={exams.data ?? []} onDone={done} /> : null}
      </Drawer>
      <FormDialog
        {...create.props}
        title="New practice plan"
        description="A new plan is a draft. Nobody can buy it until it is approved. Price and length can't be edited later: archive the plan and create another."
        submitLabel="Create draft"
        fields={[
          { name: "name", label: "Plan name", required: true, maxLength: 120, hint: "Candidates see this, e.g. JAMB monthly." },
          { name: "price", label: "Price in naira", type: "money", required: true, hint: "At least ₦50." },
          { name: "days", label: "Length in days", type: "number", required: true, hint: "e.g. 30, 90 or 365" },
          { name: "all", label: "Every examination, including any added later", type: "checkbox" },
          ...(exams.data ?? []).map((e) => ({ name: `exam:${e.id}`, label: e.name, type: "checkbox" as const })),
        ]}
        onSubmit={async (v) => {
          const picked = (exams.data ?? []).filter((e) => v[`exam:${e.id}`]).map((e) => e.id);
          const saved = await exec("create", () => {
            if (!v.all && !picked.length) throw new ApiError(422, "FORM", "Choose at least one examination.");
            return api.createPlan({
              name: String(v.name), price_kobo: nairaToKobo(String(v.price)), duration_days: Number(v.days),
              scope_kind: v.all ? "ALL" : "SELECTED", examination_ids: v.all ? [] : picked,
            });
          }, "Draft plan created. Open it to approve it.");
          if (!saved) return false;
          list.reload();
        }}
      />
    </>
  );
}

function PlanDetail({ plan, exams, onDone }: { plan: api.Plan; exams: api.ExamRef[]; onDone: () => void }) {
  const scope = useLoad(() => Promise.all([api.planScope(plan.id), getCatalogue()]), [plan.id]);
  const { exec, busy } = useAction();
  const archive = useDialog();
  const covered = plan.scope_kind === "ALL" ? exams : exams.filter((e) => scope.data?.[0].examination_ids.includes(e.id));
  const rows = covered.map((e) => {
    const subjects = scope.data?.[1].find((c) => c.examination_id === e.id)?.subjects ?? [];
    return { name: e.name, open: subjects.filter((s) => s.has_questions).length, all: subjects.length };
  });
  return (
    <>
      <DrawerSection title="Plan" actions={<StatusPill status={plan.status} />}>
        <KeyValues items={[["Price", formatNaira(plan.price_kobo)], ["Length", `${plan.duration_days} days`], ["Created", formatDateTime(plan.created_at)], ["Approved", plan.reviewed_at ? `${formatDateTime(plan.reviewed_at)}${plan.owner_approved ? " by the super admin" : ""}` : "—"]]} />
      </DrawerSection>
      <DrawerSection title="Examinations covered">
        {scope.loading ? <p className="text-sm text-slate-600">Loading…</p> : (
          <ul className="space-y-1.5 text-sm">{rows.map((r) => <li key={r.name} className="flex justify-between gap-3"><span>{r.name}</span><span className="text-slate-600">{r.open} of {r.all} subjects have questions</span></li>)}</ul>
        )}
        {scope.data && !rows.some((r) => r.open) ? <Alert tone="warning" className="mt-3">None of these subjects has questions yet. The website won't let candidates buy this plan until at least one does.</Alert> : null}
      </DrawerSection>
      <DrawerSection title="Actions">
        <div className="flex flex-wrap gap-2">
          {plan.status === "DRAFT" ? <Button size="sm" loading={busy === "approve"} onClick={async () => { if (await exec("approve", () => api.approvePlan(plan.id), "Plan approved. It is now on sale.")) onDone(); }}><BadgeCheck /> Approve and put on sale</Button> : null}
          {plan.status === "APPROVED" ? <Button size="sm" variant="outline" onClick={() => archive.open(true)}><Archive /> Take off sale</Button> : null}
          {plan.status === "ARCHIVED" ? <p className="text-sm text-slate-600">This plan is off sale. Existing subscribers keep their access.</p> : null}
        </div>
      </DrawerSection>
      <FormDialog {...archive.props} title="Take this plan off sale?" description="Nobody can buy it any more. Current subscribers keep the time they paid for. This can't be undone." submitLabel="Take off sale" tone="destructive" fields={[]}
        onSubmit={async () => { if (!(await exec("archive", () => api.archivePlan(plan.id), "Plan taken off sale."))) return false; onDone(); }} />
    </>
  );
}

function Subscriptions() {
  const list = useList((q) => api.listSubscriptions(q), {});
  const { exec } = useAction();
  const { can } = useSession();
  const revoke = useDialog<api.StaffSubscription>();
  return (
    <>
      <DataTable
        caption="Practice subscriptions"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        empty="Nobody has subscribed yet."
        columns={[
          { header: "Plan", cell: (s) => s.plan_name },
          { header: "Customer", cell: (s) => <Mono>{shortId(s.user_id)}</Mono> },
          { header: "Order", cell: (s) => <Mono>{s.order_reference}</Mono> },
          { header: "Period", cell: (s) => <span className="text-xs">{formatDateTime(s.starts_at)}<br />to {formatDateTime(s.ends_at)}</span> },
          { header: "Status", cell: (s) => <StatusPill status={s.state} /> },
          { header: "Actions", srHeader: true, align: "right", cell: (s) => (can("subscriptions.plans.manage") && (s.state === "ACTIVE" || s.state === "UPCOMING") ? <Button size="sm" variant="ghost" className="text-red-700 hover:bg-red-50 hover:text-red-800" onClick={() => revoke.open(s)}><ShieldOff /> End</Button> : null) },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <FormDialog {...revoke.props} title="End this subscription?" description="Access stops immediately. No money is returned: to give a refund, use Refunds instead, which also ends the access." submitLabel="End subscription" tone="destructive"
        fields={[{ name: "reason", label: "Reason", type: "textarea", required: true, minLength: 5, maxLength: 200 }]}
        onSubmit={async (v) => { if (!(await exec("revoke", () => api.revokeSubscription(revoke.target!.id, String(v.reason)), "Subscription ended."))) return false; list.reload(); }} />
    </>
  );
}
