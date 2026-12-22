import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { api, clearTokens, setUnauthenticatedHandler, storeTokens } from "../api/client";
import type { TokenPair, UserDetail } from "../api/types";

interface AuthState {
  user: UserDetail | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, fullName: string) => Promise<void>;
  logout: () => Promise<void>;
  reload: () => Promise<void>;
  hasPermission: (code: string) => boolean;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserDetail | null>(null);
  const [loading, setLoading] = useState(true);

  const reload = useCallback(async () => {
    try {
      const me = await api.get<UserDetail>("/auth/me");
      setUser(me);
    } catch {
      clearTokens();
      setUser(null);
    }
  }, []);

  useEffect(() => {
    setUnauthenticatedHandler(() => setUser(null));
    let cancelled = false;
    (async () => {
      if (sessionStorage.getItem("sfd_access_token")) {
        await reload();
      }
      if (!cancelled) setLoading(false);
    })();
    return () => {
      cancelled = true;
      setUnauthenticatedHandler(null);
    };
  }, [reload]);

  const login = useCallback(async (email: string, password: string) => {
    const pair = await api.post<TokenPair>("/auth/login", { email, password });
    storeTokens(pair);
    setUser(pair.user);
  }, []);

  const register = useCallback(async (email: string, password: string, fullName: string) => {
    const pair = await api.post<TokenPair>("/auth/register", {
      email,
      password,
      full_name: fullName,
    });
    storeTokens(pair);
    setUser(pair.user);
  }, []);

  const logout = useCallback(async () => {
    try {
      const refresh = sessionStorage.getItem("sfd_refresh_token");
      if (refresh) {
        await api.post("/auth/logout", { refresh_token: refresh });
      }
    } catch {
      /* logout is best effort */
    }
    clearTokens();
    setUser(null);
  }, []);

  const hasPermission = useCallback(
    (code: string) => Boolean(user?.permissions.includes(code)),
    [user],
  );

  const value = useMemo<AuthState>(
    () => ({ user, loading, login, register, logout, reload, hasPermission }),
    [user, loading, login, register, logout, reload, hasPermission],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
