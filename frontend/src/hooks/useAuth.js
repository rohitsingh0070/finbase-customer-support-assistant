import { useCallback, useEffect, useState } from "react";
import {
  fetchCurrentUser,
  loginUser,
  logoutUser,
  refreshAuthSession,
  registerUser,
} from "../services/api.js";

/**
 * Restores and manages authenticated user state using HttpOnly cookies.
 * Never stores tokens or passwords in localStorage.
 */
export function useAuth() {
  const [user, setUser] = useState(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [authError, setAuthError] = useState(null);

  const restoreSession = useCallback(async () => {
    setAuthLoading(true);
    try {
      const profile = await fetchCurrentUser();
      setUser(profile);
    } catch (err) {
      if (err?.status === 401) {
        try {
          const refreshed = await refreshAuthSession();
          setUser(refreshed.user);
        } catch {
          setUser(null);
        }
      } else {
        setUser(null);
      }
    } finally {
      setAuthLoading(false);
    }
  }, []);

  useEffect(() => {
    restoreSession();
  }, [restoreSession]);

  const login = useCallback(async (email, password) => {
    setAuthError(null);
    const data = await loginUser({ email, password });
    setUser(data.user);
    return data.user;
  }, []);

  const register = useCallback(async (full_name, email, password) => {
    setAuthError(null);
    const data = await registerUser({ full_name, email, password });
    // Require explicit sign-in after registration instead of auto-login.
    try {
      await logoutUser();
    } catch {
      // Ignore logout failure; user state remains unauthenticated.
    }
    setUser(null);
    return data.user;
  }, []);

  const logout = useCallback(async () => {
    try {
      await logoutUser();
    } catch {
      // Clear local state regardless of network failure.
    } finally {
      setUser(null);
      setAuthError(null);
    }
  }, []);

  return {
    user,
    authLoading,
    authError,
    setAuthError,
    login,
    register,
    logout,
    restoreSession,
  };
}
