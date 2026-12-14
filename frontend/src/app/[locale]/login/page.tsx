"use client";

import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormField } from "@/components/FormField";
import { LanguageSwitcher } from "@/components/LanguageSwitcher";
import { useToast } from "@/components/Toast";
import { ROLE_HOME_ROUTES, useAuth } from "@/lib/auth";
import { Link, useRouter } from "@/lib/i18n";

export default function LoginPage() {
  const t = useTranslations("auth");
  const tApp = useTranslations("app");
  const { loginPassword, sendOtp, loginOtp } = useAuth();
  const { pushToast } = useToast();
  const router = useRouter();

  const [tab, setTab] = useState<"staff" | "patient">("staff");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [phone, setPhone] = useState("");
  const [otp, setOtp] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleStaffSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const user = await loginPassword(username.trim(), password);
      router.replace(ROLE_HOME_ROUTES[user.role] ?? "/admin");
    } catch {
      setErrorMsg(t("invalidCredentials"));
    } finally {
      setSubmitting(false);
    }
  };

  const handleSendOtp = async () => {
    setErrorMsg(null);
    setSubmitting(true);
    try {
      await sendOtp(phone.trim());
      setOtpSent(true);
      pushToast({ title: t("otpSentMessage"), variant: "info" });
    } catch {
      setErrorMsg(t("otpSendFailed"));
    } finally {
      setSubmitting(false);
    }
  };

  const handlePatientSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const user = await loginOtp(phone.trim(), otp.trim());
      router.replace(ROLE_HOME_ROUTES[user.role] ?? "/portal");
    } catch {
      setErrorMsg(t("invalidOtp"));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="flex min-h-screen flex-col items-center justify-center p-4 sm:p-6">
      <div className="mb-4 flex w-full max-w-md items-center justify-between">
        <span className="text-sm font-bold text-primary">{tApp("title")}</span>
        <LanguageSwitcher />
      </div>

      <div className="w-full max-w-md rounded-2xl border border-border bg-card p-6 shadow-sm sm:p-8">
        <h1 className="text-xl font-bold text-foreground">{t("title")}</h1>
        <p className="mt-1 text-sm text-muted-foreground">{t("subtitle")}</p>

        <div className="mt-5 grid grid-cols-2 gap-2 rounded-xl bg-muted p-1">
          <button
            type="button"
            onClick={() => {
              setTab("staff");
              setErrorMsg(null);
            }}
            className={`min-h-[42px] rounded-lg text-sm font-medium transition ${
              tab === "staff"
                ? "bg-card text-foreground shadow-sm"
                : "text-muted-foreground"
            }`}
          >
            {t("staffTab")}
          </button>
          <button
            type="button"
            onClick={() => {
              setTab("patient");
              setErrorMsg(null);
            }}
            className={`min-h-[42px] rounded-lg text-sm font-medium transition ${
              tab === "patient"
                ? "bg-card text-foreground shadow-sm"
                : "text-muted-foreground"
            }`}
          >
            {t("patientTab")}
          </button>
        </div>

        {errorMsg && (
          <div className="mt-4 rounded-lg border border-destructive/40 bg-red-50 p-3 text-xs font-medium text-destructive">
            {errorMsg}
          </div>
        )}

        {tab === "staff" ? (
          <form onSubmit={handleStaffSubmit} className="mt-5 space-y-4">
            <FormField id="username" label={t("username")} required>
              <input
                id="username"
                type="text"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder={t("usernamePlaceholder")}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
              />
            </FormField>
            <FormField id="password" label={t("password")} required>
              <input
                id="password"
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={t("passwordPlaceholder")}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
              />
            </FormField>
            <button
              type="submit"
              disabled={submitting}
              className="min-h-[44px] w-full rounded-lg bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
            >
              {t("signIn")}
            </button>
          </form>
        ) : (
          <form onSubmit={handlePatientSubmit} className="mt-5 space-y-4">
            <FormField id="phone" label={t("phone")} required>
              <div className="flex gap-2">
                <input
                  id="phone"
                  type="tel"
                  required
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder={t("phonePlaceholder")}
                  className="min-h-[44px] flex-1 rounded-lg border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                />
                <button
                  type="button"
                  disabled={submitting || !phone.trim()}
                  onClick={handleSendOtp}
                  className="min-h-[44px] rounded-lg border border-border bg-secondary px-3 text-xs font-semibold text-secondary-foreground hover:bg-secondary/80 disabled:opacity-50"
                >
                  {t("sendOtp")}
                </button>
              </div>
            </FormField>
            {otpSent && (
              <FormField id="otp" label={t("otp")} required>
                <input
                  id="otp"
                  type="text"
                  required
                  value={otp}
                  onChange={(e) => setOtp(e.target.value)}
                  placeholder={t("otpPlaceholder")}
                  className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                />
              </FormField>
            )}
            <button
              type="submit"
              disabled={submitting || !otpSent}
              className="min-h-[44px] w-full rounded-lg bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
            >
              {t("verifyAndSignIn")}
            </button>
          </form>
        )}

        <div className="mt-6 border-t border-border pt-4 text-center text-xs text-muted-foreground">
          <span>{t("kioskPrompt")} </span>
          <Link href="/kiosk" className="font-semibold text-primary hover:underline">
            {t("kioskLink")}
          </Link>
        </div>
      </div>
    </main>
  );
}
