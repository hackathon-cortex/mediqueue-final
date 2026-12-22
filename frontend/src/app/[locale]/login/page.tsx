"use client";

import { Activity } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/Button";
import { FormField } from "@/components/FormField";
import { Input } from "@/components/Input";
import { LanguageSwitcher } from "@/components/LanguageSwitcher";
import { Select } from "@/components/Select";
import { useToast } from "@/components/Toast";
import { BRAND } from "@/config/brand";
import { extractApiError } from "@/lib/api";
import { ROLE_HOME_ROUTES, useAuth } from "@/lib/auth";
import { Link, useRouter } from "@/lib/i18n";

type BusyAction =
  | "staff"
  | "sendOtp"
  | "patient"
  | "signupSendOtp"
  | "signupVerifyOtp"
  | "signup"
  | "changePassword"
  | null;

export default function LoginPage() {
  const t = useTranslations("auth");
  const tCommon = useTranslations("common");
  const {
    user,
    loginPassword,
    signupPatient,
    sendOtp,
    verifySignupOtp,
    loginOtp,
    changePassword,
    logout
  } = useAuth();
  const { pushToast } = useToast();
  const router = useRouter();

  const [tab, setTab] = useState<"staff" | "patient" | "signup">("staff");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmNewPassword, setConfirmNewPassword] = useState("");
  const [phone, setPhone] = useState("");
  const [otp, setOtp] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [signupName, setSignupName] = useState("");
  const [signupPhone, setSignupPhone] = useState("");
  const [signupOtp, setSignupOtp] = useState("");
  const [signupOtpSent, setSignupOtpSent] = useState(false);
  const [signupVerificationToken, setSignupVerificationToken] = useState<string | null>(null);
  const [signupEmail, setSignupEmail] = useState("");
  const [signupPassword, setSignupPassword] = useState("");
  const [signupAge, setSignupAge] = useState("");
  const [signupGender, setSignupGender] = useState<"male" | "female" | "other">("other");
  const [busyAction, setBusyAction] = useState<BusyAction>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const submitting = busyAction !== null;

  const resolveAuthError = (err: unknown, sentinel: string, fallback: string): string => {
    if (err instanceof Error && err.message === sentinel) {
      return fallback;
    }
    return extractApiError(err, fallback);
  };

  const handleStaffSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setBusyAction("staff");
    try {
      const signedIn = await loginPassword(username.trim(), password);
      if (signedIn.must_change_password) {
        setCurrentPassword(password);
        return;
      }
      router.replace(ROLE_HOME_ROUTES[signedIn.role] ?? "/admin");
    } catch (err) {
      setErrorMsg(resolveAuthError(err, "INVALID_CREDENTIALS", t("invalidCredentials")));
    } finally {
      setBusyAction(null);
    }
  };

  const handleChangePasswordSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (newPassword !== confirmNewPassword) {
      setErrorMsg(t("passwordMismatchError"));
      return;
    }
    if (newPassword === currentPassword) {
      setErrorMsg(t("passwordSameError"));
      return;
    }
    setBusyAction("changePassword");
    try {
      const updated = await changePassword(currentPassword, newPassword);
      pushToast({ title: t("passwordChangedSuccess"), variant: "success" });
      router.replace(ROLE_HOME_ROUTES[updated.role] ?? "/admin");
    } catch (err) {
      setErrorMsg(resolveAuthError(err, "CHANGE_PASSWORD_FAILED", t("changePasswordFailed")));
    } finally {
      setBusyAction(null);
    }
  };

  const handleSendOtp = async () => {
    setErrorMsg(null);
    setBusyAction("sendOtp");
    try {
      await sendOtp(phone.trim());
      setOtpSent(true);
      pushToast({ title: t("otpSentMessage"), variant: "info" });
    } catch (err) {
      setErrorMsg(resolveAuthError(err, "OTP_SEND_FAILED", t("otpSendFailed")));
    } finally {
      setBusyAction(null);
    }
  };

  const handlePatientSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setBusyAction("patient");
    try {
      const user = await loginOtp(phone.trim(), otp.trim());
      router.replace(ROLE_HOME_ROUTES[user.role] ?? "/portal");
    } catch (err) {
      setErrorMsg(resolveAuthError(err, "INVALID_OTP", t("invalidOtp")));
    } finally {
      setBusyAction(null);
    }
  };

  const handleSendSignupOtp = async () => {
    setErrorMsg(null);
    setBusyAction("signupSendOtp");
    try {
      await sendOtp(signupPhone.trim());
      setSignupOtpSent(true);
      setSignupVerificationToken(null);
      pushToast({ title: t("otpSentMessage"), variant: "info" });
    } catch (err) {
      setErrorMsg(resolveAuthError(err, "OTP_SEND_FAILED", t("otpSendFailed")));
    } finally {
      setBusyAction(null);
    }
  };

  const handleVerifySignupOtp = async () => {
    setErrorMsg(null);
    setBusyAction("signupVerifyOtp");
    try {
      const token = await verifySignupOtp(signupPhone.trim(), signupOtp.trim());
      setSignupVerificationToken(token);
      pushToast({ title: t("phoneVerifiedBadge"), variant: "success" });
    } catch (err) {
      setErrorMsg(resolveAuthError(err, "INVALID_OTP", t("invalidOtp")));
    } finally {
      setBusyAction(null);
    }
  };

  const handleSignupSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!signupVerificationToken) {
      setErrorMsg(t("invalidOtp"));
      return;
    }
    setErrorMsg(null);
    setBusyAction("signup");
    try {
      const parsedAge = signupAge.trim() ? Number.parseInt(signupAge.trim(), 10) : null;
      const user = await signupPatient({
        full_name: signupName.trim(),
        phone: signupPhone.trim(),
        email: signupEmail.trim().toLowerCase(),
        password: signupPassword,
        verification_token: signupVerificationToken,
        age: Number.isFinite(parsedAge) ? parsedAge : null,
        gender: signupGender
      });
      pushToast({ title: t("signupSuccess"), variant: "success" });
      router.replace(ROLE_HOME_ROUTES[user.role] ?? "/portal");
    } catch (err) {
      setErrorMsg(resolveAuthError(err, "SIGNUP_FAILED", t("signupFailed")));
    } finally {
      setBusyAction(null);
    }
  };

  const selectTab = (nextTab: "staff" | "patient" | "signup") => {
    setTab(nextTab);
    setErrorMsg(null);
  };

  return (
    <main className="flex min-h-screen flex-col items-center justify-center bg-mesh p-4 sm:p-6">
      <div className="mb-5 flex w-full max-w-md flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-teal-500 to-emerald-500 shadow-md shadow-teal-200/70">
            <Activity className="h-5 w-5 text-white" aria-hidden="true" />
          </div>
          <span className="truncate font-display text-2xl font-bold tracking-tight text-text-primary">
            {BRAND.productName}
          </span>
        </div>
        <LanguageSwitcher />
      </div>

      <div className="glass-card w-full max-w-md rounded-2xl p-6 sm:p-8">
        {user?.must_change_password ? (
          <>
            <h1 className="font-display text-xl font-bold text-text-primary">{t("mustChangePasswordTitle")}</h1>
            <p className="mt-1 text-sm text-text-tertiary">{t("mustChangePasswordSubtitle")}</p>
            {errorMsg && (
              <div
                role="alert"
                className="mt-4 rounded-md border border-status-danger-border bg-status-danger-bg p-3 text-xs font-medium text-status-danger-fg"
              >
                {errorMsg}
              </div>
            )}
            <form onSubmit={handleChangePasswordSubmit} className="mt-5 space-y-4">
              <FormField id="current-password" label={t("currentPassword")} required>
                <Input
                  id="current-password"
                  type="password"
                  required
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                />
              </FormField>
              <FormField id="new-password" label={t("newPassword")} required>
                <Input
                  id="new-password"
                  type="password"
                  required
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder={t("passwordMinHint")}
                />
              </FormField>
              <FormField id="confirm-new-password" label={t("confirmNewPassword")} required>
                <Input
                  id="confirm-new-password"
                  type="password"
                  required
                  minLength={8}
                  value={confirmNewPassword}
                  onChange={(e) => setConfirmNewPassword(e.target.value)}
                  placeholder={t("passwordMinHint")}
                />
              </FormField>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Button
                  type="submit"
                  fullWidth
                  loading={busyAction === "changePassword"}
                  disabled={submitting}
                >
                  {t("changePasswordBtn")}
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => {
                    logout();
                    setErrorMsg(null);
                  }}
                  disabled={submitting}
                >
                  {tCommon("logout")}
                </Button>
              </div>
            </form>
          </>
        ) : (
          <>
        <h1 className="font-display text-xl font-bold text-text-primary">{t("title")}</h1>
        <p className="mt-1 text-sm text-text-tertiary">{t("subtitle")}</p>

        <div className="mt-5 grid grid-cols-1 gap-1.5 rounded-2xl border border-teal-200/60 bg-teal-50/70 p-1 sm:grid-cols-3">
          <Button
            type="button"
            variant={tab === "staff" ? "primary" : "ghost"}
            size="sm"
            fullWidth
            onClick={() => selectTab("staff")}
            className="min-w-0"
          >
            <span className="truncate">{t("staffTab")}</span>
          </Button>
          <Button
            type="button"
            variant={tab === "patient" ? "primary" : "ghost"}
            size="sm"
            fullWidth
            onClick={() => selectTab("patient")}
            className="min-w-0"
          >
            <span className="truncate">{t("patientTab")}</span>
          </Button>
          <Button
            type="button"
            variant={tab === "signup" ? "primary" : "ghost"}
            size="sm"
            fullWidth
            onClick={() => selectTab("signup")}
            className="min-w-0"
          >
            <span className="truncate">{t("signupTab")}</span>
          </Button>
        </div>

        {errorMsg && (
          <div
            role="alert"
            className="mt-4 rounded-md border border-status-danger-border bg-status-danger-bg p-3 text-xs font-medium text-status-danger-fg"
          >
            {errorMsg}
          </div>
        )}

        {tab === "staff" ? (
          <form onSubmit={handleStaffSubmit} className="mt-5 space-y-4">
            <FormField id="username" label={t("username")} required>
              <Input
                id="username"
                type="text"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder={t("usernamePlaceholder")}
              />
            </FormField>
            <FormField id="password" label={t("password")} required>
              <Input
                id="password"
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={t("passwordPlaceholder")}
              />
            </FormField>
            <Button
              type="submit"
              fullWidth
              loading={busyAction === "staff"}
              disabled={submitting}
            >
              {t("signIn")}
            </Button>
          </form>
        ) : tab === "patient" ? (
          <form onSubmit={handlePatientSubmit} className="mt-5 space-y-4">
            <FormField id="phone" label={t("phone")} required>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Input
                  id="phone"
                  type="tel"
                  required
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder={t("phonePlaceholder")}
                  className="min-w-0 flex-1"
                />
                <Button
                  type="button"
                  variant="secondary"
                  loading={busyAction === "sendOtp"}
                  disabled={submitting || !phone.trim()}
                  onClick={handleSendOtp}
                  className="shrink-0"
                >
                  {t("sendOtp")}
                </Button>
              </div>
            </FormField>
            {otpSent && (
              <FormField id="otp" label={t("otp")} required>
                <Input
                  id="otp"
                  type="text"
                  required
                  value={otp}
                  onChange={(e) => setOtp(e.target.value)}
                  placeholder={t("otpPlaceholder")}
                />
              </FormField>
            )}
            <Button
              type="submit"
              fullWidth
              loading={busyAction === "patient"}
              disabled={submitting || !otpSent}
            >
              {t("verifyAndSignIn")}
            </Button>
          </form>
        ) : (
          <form onSubmit={handleSignupSubmit} className="mt-5 space-y-3.5">
            <p className="rounded-md border border-border bg-surface-subtle px-3 py-2 text-xs text-muted-foreground">
              {t("patientSignupNote")}
            </p>
            <FormField id="signup-name" label={t("fullName")} required>
              <Input
                id="signup-name"
                type="text"
                required
                minLength={2}
                value={signupName}
                onChange={(e) => setSignupName(e.target.value)}
                placeholder={t("fullNamePlaceholder")}
              />
            </FormField>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <FormField id="signup-phone" label={t("phone")} required className="min-w-0 sm:col-span-2">
                <div className="flex flex-col gap-2 sm:flex-row">
                  <Input
                    id="signup-phone"
                    type="tel"
                    required
                    minLength={6}
                    value={signupPhone}
                    onChange={(e) => {
                      setSignupPhone(e.target.value);
                      setSignupVerificationToken(null);
                    }}
                    placeholder={t("phonePlaceholder")}
                    className="min-w-0 flex-1"
                  />
                  <Button
                    type="button"
                    variant="secondary"
                    loading={busyAction === "signupSendOtp"}
                    disabled={submitting || signupPhone.trim().length < 6}
                    onClick={() => void handleSendSignupOtp()}
                    className="shrink-0"
                  >
                    {t("sendOtp")}
                  </Button>
                </div>
              </FormField>
              {signupOtpSent && !signupVerificationToken && (
                <FormField id="signup-otp" label={t("otp")} required className="min-w-0 sm:col-span-2">
                  <div className="flex flex-col gap-2 sm:flex-row">
                    <Input
                      id="signup-otp"
                      type="text"
                      value={signupOtp}
                      onChange={(e) => setSignupOtp(e.target.value)}
                      placeholder={t("otpPlaceholder")}
                      className="min-w-0 flex-1"
                    />
                    <Button
                      type="button"
                      variant="outline"
                      loading={busyAction === "signupVerifyOtp"}
                      disabled={submitting || signupOtp.trim().length < 4}
                      onClick={() => void handleVerifySignupOtp()}
                      className="shrink-0"
                    >
                      {t("verifyOtpBtn")}
                    </Button>
                  </div>
                </FormField>
              )}
              {signupVerificationToken && (
                <p className="sm:col-span-2 rounded-md border border-status-success-border bg-status-success-bg px-3 py-1.5 text-xs font-medium text-status-success-fg">
                  {t("phoneVerifiedBadge")}
                </p>
              )}
              <FormField id="signup-email" label={t("email")} required className="min-w-0 sm:col-span-2">
                <Input
                  id="signup-email"
                  type="email"
                  required
                  value={signupEmail}
                  onChange={(e) => setSignupEmail(e.target.value)}
                  placeholder={t("emailPlaceholder")}
                />
              </FormField>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <FormField id="signup-age" label={t("age")} className="min-w-0">
                <Input
                  id="signup-age"
                  type="number"
                  min={0}
                  max={130}
                  value={signupAge}
                  onChange={(e) => setSignupAge(e.target.value)}
                />
              </FormField>
              <FormField id="signup-gender" label={t("gender")} required className="min-w-0">
                <Select
                  id="signup-gender"
                  value={signupGender}
                  onChange={(e) => setSignupGender(e.target.value as "male" | "female" | "other")}
                >
                  <option value="female">{t("genderFemale")}</option>
                  <option value="male">{t("genderMale")}</option>
                  <option value="other">{t("genderOther")}</option>
                </Select>
              </FormField>
            </div>
            <FormField id="signup-password" label={t("password")} required>
              <Input
                id="signup-password"
                type="password"
                required
                minLength={8}
                value={signupPassword}
                onChange={(e) => setSignupPassword(e.target.value)}
                placeholder={t("passwordMinHint")}
              />
            </FormField>
            <Button
              type="submit"
              fullWidth
              loading={busyAction === "signup"}
              disabled={submitting || !signupVerificationToken}
            >
              {t("createAccountBtn")}
            </Button>
          </form>
        )}

        <div className="mt-6 border-t border-border pt-4 text-center text-xs text-muted-foreground">
          <span>{t("kioskPrompt")} </span>
          <Link
            href="/kiosk"
            className="rounded-sm font-semibold text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
          >
            {t("kioskLink")}
          </Link>
        </div>
          </>
        )}
      </div>
    </main>
  );
}
