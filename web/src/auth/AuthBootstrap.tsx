import { lazy, type ReactNode, Suspense, useCallback, useEffect, useState } from "react";
import { api } from "@/api/api";
import { getDataMode } from "@/api/dataMode";
import { useLanguage } from "@/i18n";
import type { UserProfile } from "@/types/domain";
import { BrandMark } from "@/ui/Icons";
import { AuthContext } from "./AuthContext";

const ClerkAuthGate = lazy(() =>
  import("./ClerkAuthGate").then((m) => ({ default: m.ClerkAuthGate })),
);

interface AuthStatus {
  authenticated?: boolean;
  clerk_publishable_key?: string;
  bot_username?: string;
  user?: UserProfile;
}

function LoadingScreen() {
  return (
    <div className="min-h-dvh bg-ground text-ink flex items-center justify-center p-6">
      <BrandMark className="w-8 h-8 text-ink animate-pulse" />
    </div>
  );
}

export function AuthBootstrap({ children }: { children: ReactNode }) {
  const { t } = useLanguage();
  const [state, setState] = useState<{ loading: boolean; status: AuthStatus | null }>({
    loading: true,
    status: null,
  });

  const loadStatus = useCallback(async () => {
    try {
      const status = await api<AuthStatus>("auth/status");
      setState({ loading: false, status });
      return status;
    } catch {
      setState({ loading: false, status: { authenticated: false } });
      return null;
    }
  }, []);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  const envPubKey = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY || "";
  const publishableKey = state.status?.clerk_publishable_key || envPubKey;
  const botUsername = state.status?.bot_username || "";

  if (state.loading && !getDataMode()) {
    return <LoadingScreen />;
  }

  // If Clerk publishable key is configured (and not in preview fixture mode), delegate to ClerkAuthGate
  if (publishableKey && !getDataMode()) {
    return (
      <Suspense fallback={<LoadingScreen />}>
        <ClerkAuthGate publishableKey={publishableKey} botUsername={botUsername}>
          {children}
        </ClerkAuthGate>
      </Suspense>
    );
  }

  // Cookie / smoke / demo session without Clerk publishable key
  if (state.status?.authenticated && state.status?.user) {
    return (
      <AuthContext.Provider
        value={{
          currentUser: state.status.user,
          botUsername,
          refreshUser: loadStatus,
          onSignOut: null,
        }}
      >
        {children}
      </AuthContext.Provider>
    );
  }

  return (
    <div className="min-h-dvh bg-ground text-ink flex items-center justify-center p-6">
      <div className="max-w-md w-full rounded-panel border border-border bg-surface p-6 space-y-3 text-center">
        <BrandMark className="w-8 h-8 text-ink mx-auto" />
        <h1 className="text-base font-bold text-ink">{t.brand}</h1>
        <p className="text-xs text-muted leading-relaxed">{t.authUi.unconfiguredBody}</p>
      </div>
    </div>
  );
}
