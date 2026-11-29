import { createContext, useContext } from "react";

export const AuthContext = createContext({
  currentUser: null,
  botUsername: "",
  refreshUser: async () => {},
  onSignOut: null,
});

export function useCurrentUser() {
  return useContext(AuthContext);
}
