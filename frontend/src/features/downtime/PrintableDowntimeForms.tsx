"use client";

import { AlertTriangle, Printer } from "lucide-react";
import { useTranslations } from "next-intl";

import { Button } from "@/components/Button";
import { PageHeader } from "@/components/PageHeader";

function BlankLineField({ label }: { label: string }) {
  return (
    <div className="min-w-0 space-y-1">
      <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground print:text-black">
        {label}
      </p>
      <div className="min-h-[32px] border-b border-dashed border-border print:border-black" />
    </div>
  );
}

function BlankBoxField({
  label,
  rows = 3
}: {
  label: string;
  rows?: number;
}) {
  return (
    <div className="min-w-0 space-y-1.5">
      <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground print:text-black">
        {label}
      </p>
      <div className="space-y-3 rounded-lg border border-border p-3 print:rounded-none print:border-black">
        {Array.from({ length: rows }).map((_, idx) => (
          <div
            key={idx}
            className="h-5 border-b border-dashed border-border print:border-black/70"
          />
        ))}
      </div>
    </div>
  );
}

export function PrintableDowntimeForms() {
  const t = useTranslations("downtime");
  const tApp = useTranslations("app");
  const tRec = useTranslations("reception");
  const tClin = useTranslations("clinical");
  const tIcu = useTranslations("icu");
  const tBill = useTranslations("billing");

  const icuRows = Array.from({ length: 8 });
  const orderRows = Array.from({ length: 6 });

  return (
    <div className="space-y-6 print:space-y-4">
      <div className="print:hidden">
        <PageHeader
          title={t("title")}
          description={t("description")}
          actions={
            <Button
              variant="primary"
              leftIcon={<Printer className="h-4 w-4" aria-hidden="true" />}
              onClick={() => window.print()}
            >
              {t("printAllBtn")}
            </Button>
          }
        />
      </div>

      {/* SOP Banner */}
      <section className="rounded-xl border border-status-warning-border bg-status-warning-bg p-4 text-xs text-status-warning-fg print:rounded-none print:border-black print:bg-white print:text-black">
        <div className="flex items-start gap-2.5">
          <AlertTriangle
            className="mt-0.5 h-4 w-4 shrink-0 text-status-warning-fg print:text-black"
            aria-hidden="true"
          />
          <div className="min-w-0 space-y-1">
            <p className="font-bold">{t("title")}</p>
            <p>{t("sopNotice")}</p>
            <p className="font-mono font-semibold">{t("backEntryNote")}</p>
          </div>
        </div>
      </section>

      {/* Form 1: Registration & Token Slip */}
      <section className="break-inside-avoid rounded-xl border border-border bg-card p-6 shadow-subtle print:break-after-page print:rounded-none print:border-black print:shadow-none">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3 print:border-black">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-wide text-primary print:text-black">
              {tApp("title")}
            </p>
            <h2 className="text-base font-bold text-foreground print:text-black">
              {t("regFormTitle")}
            </h2>
          </div>
          <span className="rounded border border-border px-2 py-1 font-mono text-[11px] text-foreground print:border-black print:text-black">
            {t("backEntryNote")}
          </span>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <BlankLineField label={t("tempCodeLabel")} />
          <BlankLineField label={tRec("dateLabel")} />
          <BlankLineField label={t("patientNameLabel")} />
          <BlankLineField label={t("phoneLabel")} />
          <BlankLineField label={tRec("ageLabel")} />
          <BlankLineField label={tRec("genderLabel")} />
          <BlankLineField label={tRec("bloodGroupLabel")} />
          <BlankLineField label={tRec("doctorLabel")} />
          <div className="min-w-0 sm:col-span-2">
            <BlankLineField label={tRec("addressLabel")} />
          </div>
          <div className="min-w-0 sm:col-span-2">
            <BlankLineField label={tRec("allergiesLabel")} />
          </div>
          <div className="min-w-0 sm:col-span-2">
            <BlankBoxField label={t("diagnosisLabel")} rows={2} />
          </div>
        </div>
      </section>

      {/* Form 2: OPD Vitals & Consultation Sheet */}
      <section className="break-inside-avoid rounded-xl border border-border bg-card p-6 shadow-subtle print:break-after-page print:rounded-none print:border-black print:shadow-none">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3 print:border-black">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-wide text-primary print:text-black">
              {tApp("title")}
            </p>
            <h2 className="text-base font-bold text-foreground print:text-black">
              {t("opdFormTitle")}
            </h2>
          </div>
          <span className="rounded border border-border px-2 py-1 font-mono text-[11px] text-foreground print:border-black print:text-black">
            {t("backEntryNote")}
          </span>
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <BlankLineField label={t("tempCodeLabel")} />
          <BlankLineField label={t("patientNameLabel")} />
          <BlankLineField label={tRec("doctorLabel")} />
        </div>

        <div className="mt-4 space-y-2">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground print:text-black">
            {t("vitalsLabel")}
          </p>
          <div className="grid gap-3 rounded-lg border border-border p-3 sm:grid-cols-3 print:rounded-none print:border-black">
            <BlankLineField label={tClin("bpSystolic")} />
            <BlankLineField label={tClin("bpDiastolic")} />
            <BlankLineField label={tClin("pulse")} />
            <BlankLineField label={tClin("temperature")} />
            <BlankLineField label={tClin("spo2")} />
            <BlankLineField label={tClin("weight")} />
          </div>
        </div>

        <div className="mt-4 space-y-4">
          <BlankBoxField label={t("diagnosisLabel")} rows={4} />
          <BlankBoxField label={t("ordersLabel")} rows={4} />
        </div>
      </section>

      {/* Form 3: Pharmacy, Lab & Radiology Orders */}
      <section className="break-inside-avoid rounded-xl border border-border bg-card p-6 shadow-subtle print:break-after-page print:rounded-none print:border-black print:shadow-none">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3 print:border-black">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-wide text-primary print:text-black">
              {tApp("title")}
            </p>
            <h2 className="text-base font-bold text-foreground print:text-black">
              {t("ordersFormTitle")}
            </h2>
          </div>
          <span className="rounded border border-border px-2 py-1 font-mono text-[11px] text-foreground print:border-black print:text-black">
            {t("backEntryNote")}
          </span>
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <BlankLineField label={t("tempCodeLabel")} />
          <BlankLineField label={t("patientNameLabel")} />
          <BlankLineField label={tRec("doctorLabel")} />
        </div>

        <div className="mt-4 overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border border-border bg-surface-subtle print:border-black print:bg-white">
                <th className="w-10 border border-border px-2 py-2 print:border-black">#</th>
                <th className="border border-border px-2 py-2 print:border-black">
                  {t("ordersLabel")}
                </th>
                <th className="w-40 border border-border px-2 py-2 print:border-black">
                  {t("cashierLabel")}
                </th>
              </tr>
            </thead>
            <tbody>
              {orderRows.map((_, idx) => (
                <tr key={idx}>
                  <td className="border border-border px-2 py-4 font-mono print:border-black">
                    {idx + 1}
                  </td>
                  <td className="border border-border px-2 py-4 print:border-black" />
                  <td className="border border-border px-2 py-4 print:border-black" />
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Form 4: ICU 15-Minute Vitals & Escalation Log */}
      <section className="break-inside-avoid rounded-xl border border-border bg-card p-6 shadow-subtle print:break-after-page print:rounded-none print:border-black print:shadow-none">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3 print:border-black">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-wide text-primary print:text-black">
              {tApp("title")}
            </p>
            <h2 className="text-base font-bold text-foreground print:text-black">
              {t("icuFormTitle")}
            </h2>
          </div>
          <span className="rounded border border-border px-2 py-1 font-mono text-[11px] text-foreground print:border-black print:text-black">
            {t("backEntryNote")}
          </span>
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <BlankLineField label={t("tempCodeLabel")} />
          <BlankLineField label={t("patientNameLabel")} />
          <BlankLineField label={tIcu("bedSelect")} />
        </div>

        <div className="mt-4 overflow-x-auto">
          <table className="w-full border-collapse text-left text-[11px]">
            <thead>
              <tr className="border border-border bg-surface-subtle print:border-black print:bg-white">
                <th className="border border-border px-2 py-2 print:border-black">#</th>
                <th className="border border-border px-2 py-2 print:border-black">
                  {tIcu("hrLabel")}
                </th>
                <th className="border border-border px-2 py-2 print:border-black">
                  {tIcu("bpSysLabel")} / {tIcu("bpDiaLabel")}
                </th>
                <th className="border border-border px-2 py-2 print:border-black">
                  {tIcu("spo2Label")}
                </th>
                <th className="border border-border px-2 py-2 print:border-black">
                  {tIcu("rrLabel")}
                </th>
                <th className="border border-border px-2 py-2 print:border-black">
                  {tIcu("tempLabel")}
                </th>
                <th className="border border-border px-2 py-2 print:border-black">
                  {tIcu("nursingNotes")}
                </th>
              </tr>
            </thead>
            <tbody>
              {icuRows.map((_, idx) => (
                <tr key={idx}>
                  <td className="border border-border px-2 py-3.5 font-mono print:border-black">
                    {idx + 1}
                  </td>
                  <td className="border border-border px-2 py-3.5 print:border-black" />
                  <td className="border border-border px-2 py-3.5 print:border-black" />
                  <td className="border border-border px-2 py-3.5 print:border-black" />
                  <td className="border border-border px-2 py-3.5 print:border-black" />
                  <td className="border border-border px-2 py-3.5 print:border-black" />
                  <td className="border border-border px-2 py-3.5 print:border-black" />
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Form 5: Pre-Numbered Cash Receipt */}
      <section className="break-inside-avoid rounded-xl border border-border bg-card p-6 shadow-subtle print:rounded-none print:border-black print:shadow-none">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3 print:border-black">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-wide text-primary print:text-black">
              {tApp("title")}
            </p>
            <h2 className="text-base font-bold text-foreground print:text-black">
              {t("receiptFormTitle")}
            </h2>
          </div>
          <span className="rounded border border-border px-2 py-1 font-mono text-[11px] text-foreground print:border-black print:text-black">
            {t("backEntryNote")}
          </span>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <BlankLineField label={t("tempCodeLabel")} />
          <BlankLineField label={tRec("dateLabel")} />
          <BlankLineField label={t("patientNameLabel")} />
          <BlankLineField label={t("phoneLabel")} />
          <BlankLineField label={t("amountLabel")} />
          <BlankLineField label={tBill("mode")} />
          <BlankLineField label={tBill("refNumber")} />
          <BlankLineField label={t("cashierLabel")} />
        </div>
        <div className="mt-4 rounded-lg border border-dashed border-border p-3 text-xs text-muted-foreground print:rounded-none print:border-black print:text-black">
          {t("sopNotice")}
        </div>
      </section>
    </div>
  );
}
