import { createContext, useContext } from "react";
import type { UserProfile } from "@/types/domain";

export interface AuthContextValue {
  currentUser: UserProfile | null;
  botUsername: string;
  refreshUser: () => Promise<unknown>;
  onSignOut: (() => Promise<void>) | null;
}

export const AuthContext = createContext<AuthContextValue>({
  currentUser: null,
  botUsername: "",
  refreshUser: async () => {},
  onSignOut: null,
});

export function useCurrentUser(): AuthContextValue {
  return useContext(AuthContext);
}
