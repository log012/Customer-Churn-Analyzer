import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import {
  authApi,
  setUnauthenticatedHandler,
  type BusinessMembership,
  type LoginPayload,
  type RegisterPayload,
  type UserOut,
} from "../lib/api";

interface AuthContextValue {
  user: UserOut | null;
  businesses: BusinessMembership[];
  isLoading: boolean;
  login: (payload: LoginPayload) => Promise<void>;
  register: (payload: RegisterPayload) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserOut | null>(null);
  const [businesses, setBusinesses] = useState<BusinessMembership[]>([]);
  // Starts true and only flips false once GET /auth/me has actually
  // resolved - a protected route must wait for this, not just check
  // `user`, or a hard refresh briefly looks "logged out" and redirects
  // before the cookie-based session had a chance to be confirmed.
  const [isLoading, setIsLoading] = useState(true);

  const refetch = useCallback(async () => {
    try {
      const me = await authApi.me();
      setUser(me.user);
      setBusinesses(me.businesses);
    } catch {
      setUser(null);
      setBusinesses([]);
    }
  }, []);

  useEffect(() => {
    setUnauthenticatedHandler(() => {
      setUser(null);
      setBusinesses([]);
    });
  }, []);

  useEffect(() => {
    void (async () => {
      await refetch();
      setIsLoading(false);
    })();
  }, [refetch]);

  const login = useCallback(
    async (payload: LoginPayload) => {
      await authApi.login(payload);
      await refetch(); // login only returns the user; refetch also gets businesses
    },
    [refetch],
  );

  const register = useCallback(
    async (payload: RegisterPayload) => {
      await authApi.register(payload);
      await refetch();
    },
    [refetch],
  );

  const logout = useCallback(async () => {
    await authApi.logout();
    setUser(null);
    setBusinesses([]);
  }, []);

  return (
    <AuthContext.Provider value={{ user, businesses, isLoading, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
