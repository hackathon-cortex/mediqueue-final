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
  const { loginPassword, signupPatient, sendOtp, loginOtp } = useAuth();
  const { pushToast } = useToast();
  const router = useRouter();

  const [tab, setTab] = useState<"staff" | "patient" | "signup">("staff");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [phone, setPhone] = useState("");
  const [otp, setOtp] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [signupName, setSignupName] = useState("");
  const [signupPhone, setSignupPhone] = useState("");
  const [signupEmail, setSignupEmail] = useState("");
  const [signupPassword, setSignupPassword] = useState("");
  const [signupAge, setSignupAge] = useState("");
  const [signupGender, setSignupGender] = useState<"male" | "female" | "other">("other");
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

  const handleSignupSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const parsedAge = signupAge.trim() ? Number.parseInt(signupAge.trim(), 10) : null;
      const user = await signupPatient({
        full_name: signupName.trim(),
        phone: signupPhone.trim(),
        email: signupEmail.trim().toLowerCase(),
        password: signupPassword,
        age: Number.isFinite(parsedAge) ? parsedAge : null,
        gender: signupGender
      });
      pushToast({ title: t("signupSuccess"), variant: "success" });
      router.replace(ROLE_HOME_ROUTES[user.role] ?? "/portal");
    } catch {
      setErrorMsg(t("signupFailed"));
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

        <div className="mt-5 grid grid-cols-3 gap-1.5 rounded-xl bg-muted p-1">
          <button
            type="button"
            onClick={() => {
              setTab("staff");
              setErrorMsg(null);
            }}
            className={`min-h-[42px] rounded-lg px-2 text-xs font-medium transition sm:text-sm ${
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
            className={`min-h-[42px] rounded-lg px-2 text-xs font-medium transition sm:text-sm ${
              tab === "patient"
                ? "bg-card text-foreground shadow-sm"
                : "text-muted-foreground"
            }`}
          >
            {t("patientTab")}
          </button>
          <button
            type="button"
            onClick={() => {
              setTab("signup");
              setErrorMsg(null);
            }}
            className={`min-h-[42px] rounded-lg px-2 text-xs font-medium transition sm:text-sm ${
              tab === "signup"
                ? "bg-card text-foreground shadow-sm"
                : "text-muted-foreground"
            }`}
          >
            {t("signupTab")}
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
        ) : tab === "patient" ? (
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
        ) : (
          <form onSubmit={handleSignupSubmit} className="mt-5 space-y-3.5">
            <p className="rounded-lg border border-border bg-muted/50 px-3 py-2 text-xs text-muted-foreground">
              {t("patientSignupNote")}
            </p>
            <FormField id="signup-name" label={t("fullName")} required>
              <input
                id="signup-name"
                type="text"
                required
                minLength={2}
                value={signupName}
                onChange={(e) => setSignupName(e.target.value)}
                placeholder={t("fullNamePlaceholder")}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
              />
            </FormField>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <FormField id="signup-phone" label={t("phone")} required>
                <input
                  id="signup-phone"
                  type="tel"
                  required
                  minLength={6}
                  value={signupPhone}
                  onChange={(e) => setSignupPhone(e.target.value)}
                  placeholder={t("phonePlaceholder")}
                  className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                />
              </FormField>
              <FormField id="signup-email" label={t("email")} required>
                <input
                  id="signup-email"
                  type="email"
                  required
                  value={signupEmail}
                  onChange={(e) => setSignupEmail(e.target.value)}
                  placeholder={t("emailPlaceholder")}
                  className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                />
              </FormField>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <FormField id="signup-age" label={t("age")}>
                <input
                  id="signup-age"
                  type="number"
                  min={0}
                  max={130}
                  value={signupAge}
                  onChange={(e) => setSignupAge(e.target.value)}
                  className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                />
              </FormField>
              <FormField id="signup-gender" label={t("gender")} required>
                <select
                  id="signup-gender"
                  value={signupGender}
                  onChange={(e) => setSignupGender(e.target.value as "male" | "female" | "other")}
                  className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                >
                  <option value="female">{t("genderFemale")}</option>
                  <option value="male">{t("genderMale")}</option>
                  <option value="other">{t("genderOther")}</option>
                </select>
              </FormField>
            </div>
            <FormField id="signup-password" label={t("password")} required>
              <input
                id="signup-password"
                type="password"
                required
                minLength={8}
                value={signupPassword}
                onChange={(e) => setSignupPassword(e.target.value)}
                placeholder={t("passwordMinHint")}
                className="min-h-[44px] w-full rounded-lg border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
              />
            </FormField>
            <button
              type="submit"
              disabled={submitting}
              className="min-h-[44px] w-full rounded-lg bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
            >
              {t("createAccountBtn")}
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
