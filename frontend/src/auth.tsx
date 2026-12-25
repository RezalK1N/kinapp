import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, ensureCsrf, type Me, type NotifLevel } from "./api";

type AuthState = {
  me: Me | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  updateMe: (changes: MeChanges) => Promise<void>;
  acceptTerms: () => Promise<void>;
  deleteMe: () => Promise<void>;
  /** Envoie une photo de profil, ou l'enlève (null). */
  setAvatar: (photo: File | null) => Promise<void>;
  /** Relit /api/me (après un changement de droits). */
  refresh: () => Promise<void>;
};

export type MeChanges = {
  hide_phone?: boolean;
  notif_level?: NotifLevel;
  notif_balance?: boolean;
  lise_id?: string;
  custom_bucque?: string;
  custom_first_name?: string;
  custom_last_name?: string;
  kgibs?: string;
  custom_fams?: string;
  custom_proms?: string;
};

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    (async () => {
      try {
        await ensureCsrf();
        setMe(await api<Me>("me"));
      } catch (e) {
        if (!(e instanceof ApiError && (e.status === 401 || e.status === 403))) console.error(e);
        setMe(null);
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    await ensureCsrf();
    const user = await api<Me>("auth/login", { method: "POST", json: { username, password } });
    await ensureCsrf(); // Django change le jeton CSRF à la connexion
    setMe(user);
  }, []);

  const logout = useCallback(async () => {
    await api("auth/logout", { method: "POST" });
    await ensureCsrf();
    setMe(null);
  }, []);

  const updateMe = useCallback(async (changes: MeChanges) => {
    setMe(await api<Me>("me", { method: "PATCH", json: changes }));
  }, []);

  const setAvatar = useCallback(async (photo: File | null) => {
    if (!photo) return setMe(await api<Me>("me/avatar", { method: "DELETE" }));
    const body = new FormData();
    body.append("photo", photo);
    setMe(await api<Me>("me/avatar", { method: "POST", body }));
  }, []);

  const refresh = useCallback(async () => {
    setMe(await api<Me>("me"));
  }, []);

  const acceptTerms = useCallback(async () => {
    setMe(await api<Me>("me/accept-terms", { method: "POST" }));
  }, []);

  /** Supprime le profil Kinapp (jamais niki ni la Kfet) ; la session est fermée côté serveur. */
  const deleteMe = useCallback(async () => {
    await api("me/delete", { method: "POST", json: { confirm: true } });
    await ensureCsrf();
    setMe(null);
  }, []);

  return <AuthContext.Provider value={{ me, loading, login, logout, updateMe, acceptTerms, deleteMe, setAvatar, refresh }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth hors de AuthProvider");
  return ctx;
}

/** Utilisateur connecté (à n'utiliser que sous une route protégée). */
export function useMe(): Me {
  const { me } = useAuth();
  if (!me) throw new Error("non connecté");
  return me;
}
