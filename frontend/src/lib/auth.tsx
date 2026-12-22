"use client";

import { useTranslations } from "next-intl";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode
} from "react";

import {
  apiClient,
  getStoredTokens,
  setStoredTokens,
  subscribeAuthExpired
} from "./api";
import type { components } from "./api.schema";
import { useRouter } from "./i18n";

export type AuthUser = components["schemas"]["UserMeResponse"];

export type PatientSignupInput = components["schemas"]["PatientSignupRequest"];

export const ROLE_HOME_ROUTES: Record<string, string> = {
  admin: "/admin",
  front_desk: "/reception",
  opd_nurse: "/nurse",
  icu_nurse: "/icu",
  doctor: "/doctor",
  lab_staff: "/lab",
  lab_doctor: "/lab",
  radiology_staff: "/radiology",
  radiologist: "/radiology",
  pharmacist: "/pharmacy",
  bed_manager: "/beds",
  housekeeping: "/housekeeping",
  billing: "/billing",
  patient: "/portal"
};

interface AuthContextValue {
  user: AuthUser | null;
  isLoading: boolean;
  loginPassword: (username: string, password: string) => Promise<AuthUser>;
  signupPatient: (payload: PatientSignupInput) => Promise<AuthUser>;
  sendOtp: (phone: string) => Promise<void>;
  verifySignupOtp: (phone: string, otp: string) => Promise<string>;
  loginOtp: (phone: string, otp: string) => Promise<AuthUser>;
  changePassword: (currentPassword: string, newPassword: string) => Promise<AuthUser>;
  logout: () => void;
  hasPermission: (perm: string) => boolean;
  refreshMe: () => Promise<AuthUser | null>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const refreshMe = useCallback(async (): Promise<AuthUser | null> => {
    const tokens = getStoredTokens();
    if (!tokens?.accessToken) {
      setUser(null);
      setIsLoading(false);
      return null;
    }
    const { data, error } = await apiClient.GET("/api/v1/auth/me");
    if (error || !data) {
      setStoredTokens(null);
      setUser(null);
      setIsLoading(false);
      return null;
    }
    setUser(data);
    setIsLoading(false);
    return data;
  }, []);

  useEffect(() => {
    void refreshMe();
    return subscribeAuthExpired(() => {
      setUser(null);
      setIsLoading(false);
    });
  }, [refreshMe]);

  const loginPassword = useCallback(async (username: string, password: string) => {
    const { data, error } = await apiClient.POST("/api/v1/auth/login", {
      body: { mode: "password", username, password }
    });
    if (error || !data) {
      throw new Error("INVALID_CREDENTIALS");
    }
    setStoredTokens({
      accessToken: data.access_token,
      refreshToken: data.refresh_token
    });
    const me: AuthUser = {
      id: data.user_id,
      username: data.username,
      role: data.role,
      admin_level: data.admin_level ?? null,
      staff_id: data.staff_id ?? null,
      patient_id: data.patient_id ?? null,
      permissions: data.permissions,
      must_change_password: data.must_change_password ?? false
    };
    setUser(me);
    return me;
  }, []);

  const sendOtp = useCallback(async (phone: string) => {
    const { error } = await apiClient.POST("/api/v1/auth/otp", {
      body: { action: "send", phone }
    });
    if (error) {
      throw new Error("OTP_SEND_FAILED");
    }
  }, []);

  const verifySignupOtp = useCallback(async (phone: string, otp: string) => {
    const { data, error } = await apiClient.POST("/api/v1/auth/otp", {
      body: { action: "verify", phone, otp }
    });
    if (error || !data?.verified || !data.verification_token) {
      throw new Error("INVALID_OTP");
    }
    return data.verification_token;
  }, []);

  const loginOtp = useCallback(async (phone: string, otp: string) => {
    const { data, error } = await apiClient.POST("/api/v1/auth/login", {
      body: { mode: "otp", phone, otp }
    });
    if (error || !data) {
      throw new Error("INVALID_OTP");
    }
    setStoredTokens({
      accessToken: data.access_token,
      refreshToken: data.refresh_token
    });
    const me: AuthUser = {
      id: data.user_id,
      username: data.username,
      role: data.role,
      admin_level: data.admin_level ?? null,
      staff_id: data.staff_id ?? null,
      patient_id: data.patient_id ?? null,
      permissions: data.permissions,
      must_change_password: data.must_change_password ?? false
    };
    setUser(me);
    return me;
  }, []);

  const signupPatient = useCallback(async (payload: PatientSignupInput) => {
    const { data, error } = await apiClient.POST("/api/v1/auth/signup", {
      body: payload
    });
    if (error || !data) {
      throw new Error("SIGNUP_FAILED");
    }
    setStoredTokens({
      accessToken: data.access_token,
      refreshToken: data.refresh_token
    });
    const me: AuthUser = {
      id: data.user_id,
      username: data.username,
      role: data.role,
      admin_level: data.admin_level ?? null,
      staff_id: data.staff_id ?? null,
      patient_id: data.patient_id ?? null,
      permissions: data.permissions,
      must_change_password: data.must_change_password ?? false
    };
    setUser(me);
    return me;
  }, []);

  const changePassword = useCallback(async (currentPassword: string, newPassword: string) => {
    const { data, error } = await apiClient.POST("/api/v1/auth/change-password", {
      body: { current_password: currentPassword, new_password: newPassword }
    });
    if (error || !data) {
      throw new Error("CHANGE_PASSWORD_FAILED");
    }
    setStoredTokens({
      accessToken: data.access_token,
      refreshToken: data.refresh_token
    });
    const me: AuthUser = {
      id: data.user_id,
      username: data.username,
      role: data.role,
      admin_level: data.admin_level ?? null,
      staff_id: data.staff_id ?? null,
      patient_id: data.patient_id ?? null,
      permissions: data.permissions,
      must_change_password: data.must_change_password ?? false
    };
    setUser(me);
    return me;
  }, []);

  const logout = useCallback(() => {
    const tokens = getStoredTokens();
    if (tokens?.accessToken || tokens?.refreshToken) {
      void apiClient
        .POST("/api/v1/auth/logout", {
          body: { refresh_token: tokens?.refreshToken ?? null }
        })
        .catch(() => undefined)
        .finally(() => {
          setStoredTokens(null);
          setUser(null);
        });
      return;
    }
    setStoredTokens(null);
    setUser(null);
  }, []);

  const hasPermission = useCallback(
    (perm: string) => {
      if (!user) return false;
      if (user.role === "admin" && user.admin_level === "super_admin") return true;
      return user.permissions.includes(perm);
    },
    [user]
  );

  const value = useMemo(
    () => ({
      user,
      isLoading,
      loginPassword,
      signupPatient,
      sendOtp,
      verifySignupOtp,
      loginOtp,
      changePassword,
      logout,
      hasPermission,
      refreshMe
    }),
    [
      user,
      isLoading,
      loginPassword,
      signupPatient,
      sendOtp,
      verifySignupOtp,
      loginOtp,
      changePassword,
      logout,
      hasPermission,
      refreshMe
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}

export function RouteGuard({
  children,
  allowedRoles,
  requiredPermission
}: {
  children: ReactNode;
  allowedRoles?: string[];
  requiredPermission?: string;
}) {
  const { user, isLoading, hasPermission } = useAuth();
  const router = useRouter();
  const t = useTranslations("common");

  const isAuthorized = useMemo(() => {
    if (!user) return false;
    if (user.role === "admin" && user.admin_level === "super_admin") return true;
    if (allowedRoles && !allowedRoles.includes(user.role)) return false;
    if (requiredPermission && !hasPermission(requiredPermission)) return false;
    return true;
  }, [user, allowedRoles, requiredPermission, hasPermission]);

  useEffect(() => {
    if (!isLoading && (!user || user.must_change_password)) {
      router.replace("/login");
    }
  }, [isLoading, user, router]);

  if (isLoading) {
    return (
      <div className="flex min-h-[50vh] items-center justify-center text-sm text-muted-foreground">
        {t("loading")}
      </div>
    );
  }

  if (!user || user.must_change_password) return null;

  if (!isAuthorized) {
    return (
      <div className="mx-auto my-12 max-w-md rounded-xl border border-destructive/30 bg-card p-6 text-center shadow-sm">
        <h2 className="text-lg font-semibold text-destructive">{t("accessDeniedTitle")}</h2>
        <p className="mt-2 text-sm text-muted-foreground">{t("accessDeniedDesc")}</p>
      </div>
    );
  }

  return <>{children}</>;
}
