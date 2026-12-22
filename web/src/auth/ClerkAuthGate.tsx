import { ClerkProvider, SignIn, SignUp, useAuth, useClerk } from "@clerk/react";
import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from "react";
import { api, clearApiCache } from "@/api/api";
import { setAuthTokenGetter } from "@/api/authToken";
import { useLanguage } from "@/i18n";
import type { UserProfile } from "@/types/domain";
import { BrandMark, IconLogOut, IconMoon, IconSun } from "@/ui/Icons";
import { Button, Field, Input } from "@/ui/ui";
import { AuthContext } from "./AuthContext";

const HANDLE_RE = /^[a-z0-9_]{3,20}$/;

function AuthChrome({ children, onSignOut }: { children: ReactNode; onSignOut?: () => void }) {
  const { lang, setLang, resolvedTheme, setTheme, t } = useLanguage();
  return (
    <div className="min-h-dvh bg-ground text-ink flex flex-col justify-between p-4 sm:p-8">
      <header className="max-w-md w-full mx-auto flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <BrandMark className="w-6 h-6 text-ink" />
          <div>
            <div className="text-sm font-bold text-ink leading-tight">{t.brand}</div>
            <div className="text-xs text-faint">{t.brandCode}</div>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => void setLang(lang === "ar" ? "en" : "ar")}
            className="h-8 px-2.5 rounded-control border border-border bg-surface text-xs font-medium text-muted hover:text-ink pressable cursor-pointer"
          >
            {lang === "ar" ? "English" : "العربية"}
          </button>
          <button
            type="button"
            onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
            aria-label={t.themeLabel}
            className="h-8 w-8 rounded-control border border-border bg-surface inline-flex items-center justify-center text-muted hover:text-ink pressable cursor-pointer"
          >
            {resolvedTheme === "dark" ? (
              <IconSun className="w-4 h-4" />
            ) : (
              <IconMoon className="w-4 h-4" />
            )}
          </button>
          {onSignOut && (
            <button
              type="button"
              onClick={onSignOut}
              title={t.authUi.signOut}
              className="h-8 px-2.5 rounded-control border border-border bg-surface text-xs text-muted hover:text-ink inline-flex items-center gap-1.5 pressable cursor-pointer"
            >
              <IconLogOut className="w-3.5 h-3.5" />
              <span>{t.authUi.signOut}</span>
            </button>
          )}
        </div>
      </header>

      <main className="my-auto py-6 flex flex-col items-center justify-center">{children}</main>

      <footer className="text-center text-xs text-faint">{t.subtitle}</footer>
    </div>
  );
}

function OnboardHandleCard({
  user,
  onCompleted,
  onSignOut,
}: {
  user: UserProfile;
  onCompleted: (u: UserProfile) => void;
  onSignOut: () => void;
}) {
  const { t } = useLanguage();
  const [handle, setHandle] = useState(user?.handle || "");
  const [displayName, setDisplayName] = useState(user?.display_name || "");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    const cleaned = handle.trim().replace(/^@+/, "").toLowerCase();
    if (!HANDLE_RE.test(cleaned)) {
      setErr(t.authUi.handleInvalid);
      return;
    }
    setSaving(true);
    setErr("");
    try {
      const updated = await api<UserProfile>("me/onboard", {
        method: "POST",
        body: { handle: cleaned, display_name: displayName.trim() || cleaned },
      });
      onCompleted(updated);
    } catch (error) {
      const msg = error instanceof Error ? error.message : "";
      setErr(msg === "handle_taken" ? t.authUi.handleTaken : t.authUi.handleInvalid);
    } finally {
      setSaving(false);
    }
  }

  return (
    <AuthChrome onSignOut={onSignOut}>
      <form
        onSubmit={submit}
        className="max-w-md w-full rounded-panel border border-border bg-surface p-6 space-y-4"
      >
        <div className="space-y-1">
          <h1 className="text-lg font-bold text-ink">{t.authUi.onboardTitle}</h1>
          <p className="text-xs text-muted">{t.authUi.onboardSubtitle}</p>
        </div>

        <Field label={t.authUi.handleLabel}>
          <div className="relative">
            <span
              dir="ltr"
              className="absolute inset-y-0 start-3 flex items-center text-sm font-mono text-faint pointer-events-none"
            >
              @
            </span>
            <Input
              dir="ltr"
              required
              autoFocus
              value={handle}
              onChange={(e) => setHandle(e.target.value.replace(/^@+/, "").toLowerCase())}
              placeholder="sara_eg"
              className="ps-7 font-mono"
            />
          </div>
          <p className="text-xs text-faint mt-1">{t.authUi.handleHint}</p>
        </Field>

        <Field label={t.authUi.displayNameLabel}>
          <Input
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            placeholder={t.authUi.displayNamePlaceholder}
          />
        </Field>

        {err && <p className="text-xs text-negative font-medium">{err}</p>}

        <Button type="submit" variant="primary" disabled={saving} className="w-full justify-center">
          {saving ? t.saving : t.authUi.continueToApp}
        </Button>
      </form>
    </AuthChrome>
  );
}

function ClerkSessionBridge({
  botUsername,
  children,
}: {
  botUsername: string;
  children: ReactNode;
}) {
  const { t } = useLanguage();
  const { isLoaded, isSignedIn, getToken } = useAuth();
  const { signOut } = useClerk();
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [reason, setReason] = useState("");
  const [checking, setChecking] = useState(false);

  useEffect(() => {
    if (!isSignedIn) {
      setAuthTokenGetter(null);
      clearApiCache();
      setProfile(null);
      setReason("");
      return;
    }
    setAuthTokenGetter(() => getToken());
    return () => setAuthTokenGetter(null);
  }, [isSignedIn, getToken]);

  const syncProfile = useCallback(async () => {
    if (!isSignedIn) return null;
    setChecking(true);
    try {
      const token = await getToken();
      const res = await fetch("/api/auth/status", {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      const data = (await res.json()) as {
        authenticated?: boolean;
        user?: UserProfile;
        reason?: string;
      };
      if (data.authenticated && data.user) {
        setProfile(data.user);
        setReason("");
        return data.user;
      }
      setProfile(null);
      setReason(data.reason || "not_invited");
      return null;
    } catch {
      setReason("error");
      return null;
    } finally {
      setChecking(false);
    }
  }, [isSignedIn, getToken]);

  useEffect(() => {
    if (isLoaded && isSignedIn) {
      void syncProfile();
    }
  }, [isLoaded, isSignedIn, syncProfile]);

  const handleSignOut = useCallback(async () => {
    setAuthTokenGetter(null);
    clearApiCache();
    await signOut();
  }, [signOut]);

  if (!isLoaded || (isSignedIn && checking && !profile && !reason)) {
    return (
      <div className="min-h-dvh bg-ground text-ink flex items-center justify-center p-6">
        <BrandMark className="w-8 h-8 text-ink animate-pulse" />
      </div>
    );
  }

  if (!isSignedIn) {
    const hasInviteTicket =
      typeof window !== "undefined" && window.location.search.includes("__clerk_ticket");
    return (
      <AuthChrome>
        <div className="w-full max-w-md flex flex-col items-center gap-4">
          <div className="text-center space-y-1">
            <h1 className="text-xl font-bold text-ink">{t.authUi.signInTitle}</h1>
            <p className="text-xs text-muted">{t.authUi.signInSubtitle}</p>
          </div>
          {hasInviteTicket ? <SignUp routing="hash" /> : <SignIn routing="hash" />}
        </div>
      </AuthChrome>
    );
  }

  if (reason === "not_invited" || reason === "suspended") {
    const isSusp = reason === "suspended";
    return (
      <AuthChrome onSignOut={handleSignOut}>
        <div className="max-w-md w-full rounded-panel border border-border bg-surface p-6 space-y-4 text-center">
          <h1 className="text-lg font-bold text-ink">
            {isSusp ? t.authUi.suspendedTitle : t.authUi.notInvitedTitle}
          </h1>
          <p className="text-xs text-muted leading-relaxed">
            {isSusp ? t.authUi.suspendedBody : t.authUi.notInvitedBody}
          </p>
          <Button variant="secondary" onClick={handleSignOut} className="w-full justify-center">
            <IconLogOut className="w-4 h-4" />
            <span>{t.authUi.signOut}</span>
          </Button>
        </div>
      </AuthChrome>
    );
  }

  if (!profile) {
    return (
      <AuthChrome onSignOut={handleSignOut}>
        <Button variant="secondary" onClick={() => void syncProfile()}>
          {t.retry}
        </Button>
      </AuthChrome>
    );
  }

  if (profile.needs_onboarding) {
    return <OnboardHandleCard user={profile} onCompleted={setProfile} onSignOut={handleSignOut} />;
  }

  return (
    <AuthContext.Provider
      value={{
        currentUser: profile,
        botUsername,
        refreshUser: syncProfile,
        onSignOut: handleSignOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function ClerkAuthGate({
  publishableKey,
  botUsername,
  children,
}: {
  publishableKey: string;
  botUsername: string;
  children: ReactNode;
}) {
  return (
    <ClerkProvider publishableKey={publishableKey}>
      <ClerkSessionBridge botUsername={botUsername}>{children}</ClerkSessionBridge>
    </ClerkProvider>
  );
}
