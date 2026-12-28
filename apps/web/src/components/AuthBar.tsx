import { useEffect, useState, type FormEvent } from "react";
import {
  ApiError,
  deleteMeApi,
  fetchMeApi,
  loginApi,
  logoutApi,
  registerApi,
  type AuthUserResponse,
} from "../api/client";

interface AuthBarProps {
  onAuthChange: () => void;
  onUserChange?: (authenticated: boolean) => void;
}

export function AuthBar({ onAuthChange, onUserChange }: AuthBarProps) {
  const [user, setUser] = useState<AuthUserResponse | null>(null);
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  useEffect(() => {
    fetchMeApi()
      .then((u) => {
        setUser(u);
        onUserChange?.(true);
      })
      .catch(() => {
        setUser(null);
        onUserChange?.(false);
      });
  }, [onUserChange]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    setErrorMsg(null);
    try {
      const fn = mode === "login" ? loginApi : registerApi;
      const logged = await fn({ email, password });
      setUser(logged);
      setOpen(false);
      setPassword("");
      onUserChange?.(true);
      onAuthChange();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Falha na autenticação.");
    } finally {
      setLoading(false);
    }
  }

  async function handleLogout() {
    await logoutApi();
    setUser(null);
    setConfirmDelete(false);
    onUserChange?.(false);
    onAuthChange();
  }

  async function handleDeleteAccount() {
    setLoading(true);
    setErrorMsg(null);
    try {
      await deleteMeApi();
      setUser(null);
      setConfirmDelete(false);
      onUserChange?.(false);
      onAuthChange();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Falha ao excluir conta.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-bar">
      {user ? (
        <div className="auth-row">
          <span className="field-hint">
            Sessão ativa: <strong>{user.email}</strong>
          </span>
          <div className="actions-row">
            <button type="button" className="btn-secondary" onClick={() => void handleLogout()}>
              Sair
            </button>
            {!confirmDelete ? (
              <button
                type="button"
                className="btn-danger"
                onClick={() => setConfirmDelete(true)}
              >
                Excluir conta
              </button>
            ) : (
              <>
                <button
                  type="button"
                  className="btn-danger"
                  disabled={loading}
                  onClick={() => void handleDeleteAccount()}
                >
                  {loading ? "Excluindo..." : "Confirmar exclusão (LGPD)"}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={loading}
                  onClick={() => setConfirmDelete(false)}
                >
                  Cancelar
                </button>
              </>
            )}
          </div>
        </div>
      ) : (
        <div className="auth-row">
          <span className="field-hint">Modo anônimo (opcional: entre para isolar seu histórico)</span>
          <button type="button" className="btn-secondary" onClick={() => setOpen((o) => !o)}>
            {open ? "Fechar" : "Entrar / Criar conta"}
          </button>
        </div>
      )}

      {open && !user && (
        <form onSubmit={(e) => void handleSubmit(e)} className="auth-form" noValidate>
          <div className="field">
            <label htmlFor="auth-email">E-mail</label>
            <input
              id="auth-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="auth-pass">Senha (mín. 8 caracteres)</label>
            <input
              id="auth-pass"
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          <div className="actions-row">
            <button type="submit" className="btn-primary" disabled={loading}>
              {loading ? "Aguarde..." : mode === "login" ? "Entrar" : "Criar conta"}
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setMode((m) => (m === "login" ? "register" : "login"))}
            >
              {mode === "login" ? "Quero criar conta" : "Já tenho conta"}
            </button>
          </div>
          {errorMsg && (
            <div className="state-box state-error" role="alert">
              <span>{errorMsg}</span>
            </div>
          )}
        </form>
      )}
    </div>
  );
}
