import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { api } from "../api/api.js";
import { getDataMode } from "../api/dataMode.js";
import { useLanguage } from "../i18n/index.jsx";
import { BrandMark } from "../ui/Icons.jsx";
import { AuthContext } from "./AuthContext.jsx";

const ClerkAuthGate = lazy(() =>
  import("./ClerkAuthGate.jsx").then((m) => ({ default: m.ClerkAuthGate })),
);

function LoadingScreen() {
  return (
    <div className="min-h-dvh bg-ground text-ink flex items-center justify-center p-6">
      <BrandMark className="w-8 h-8 text-ink animate-pulse" />
    </div>
  );
}

export function AuthBootstrap({ children }) {
  const { t } = useLanguage();
  const [state, setState] = useState({ loading: true, status: null });

  const loadStatus = useCallback(async () => {
    try {
      const status = await api("auth/status");
      setState({ loading: false, status });
      return status;
    } catch {
      setState({ loading: false, status: { authenticated: false } });
      return null;
    }
  }, []);

  useEffect(() => {
    loadStatus();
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
