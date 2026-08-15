"use client";

import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import type { Dictionary } from "@/lib/i18n";
import type { Locale } from "@/lib/types";
import { API_URL } from "@/lib/api";
import { Icon } from "./icons";

const TELEGRAM_SESSION_KEY = "stadiongo_telegram_session";

type StoredTelegramSession = {
  sessionToken: string;
  botUrl: string;
  expiresAt: string;
};

export function TelegramLogin({ locale, dict }: { locale: Locale; dict: Dictionary }) {
  const [sessionToken, setSessionToken] = useState("");
  const [botUrl, setBotUrl] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  const search = useSearchParams();

  useEffect(() => {
    if (window.localStorage.getItem("stadiongo_token")) {
      router.replace(`/${locale}/bookings`);
      return;
    }
    const saved = window.sessionStorage.getItem(TELEGRAM_SESSION_KEY);
    if (!saved) return;
    try {
      const session = JSON.parse(saved) as StoredTelegramSession;
      if (new Date(session.expiresAt).getTime() <= Date.now()) {
        window.sessionStorage.removeItem(TELEGRAM_SESSION_KEY);
        return;
      }
      Promise.resolve().then(() => {
        setSessionToken(session.sessionToken);
        setBotUrl(session.botUrl);
      });
    } catch {
      window.sessionStorage.removeItem(TELEGRAM_SESSION_KEY);
    }
  }, [locale, router]);

  async function continueAfterLogin(accessToken: string) {
    window.sessionStorage.removeItem(TELEGRAM_SESSION_KEY);
    window.dispatchEvent(new Event("stadiongo-auth-changed"));
    if (search.get("next") !== "booking") {
      router.push(`/${locale}/bookings`);
      return;
    }
    const rawSelection = window.sessionStorage.getItem("stadiongo_selection");
    if (!rawSelection) {
      router.push(`/${locale}/fields`);
      return;
    }
    const selection = JSON.parse(rawSelection) as {
      pitchId: string;
      date: string;
      hours: number[];
      provider: string;
    };
    const holdResponse = await fetch(`${API_URL}/client/holds`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({
        pitch_id: selection.pitchId,
        date: selection.date,
        hours: selection.hours,
        idempotency_key: crypto.randomUUID(),
      }),
    });
    if (!holdResponse.ok) {
      throw new Error((await holdResponse.json()).detail ?? "Booking error");
    }
    const hold = await holdResponse.json();
    const paymentResponse = await fetch(`${API_URL}/client/payments/checkout`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({
        hold_id: hold.id,
        provider: selection.provider,
        idempotency_key: crypto.randomUUID(),
      }),
    });
    if (!paymentResponse.ok) {
      throw new Error((await paymentResponse.json()).detail ?? "Payment error");
    }
    window.sessionStorage.removeItem("stadiongo_selection");
    window.location.href = (await paymentResponse.json()).redirect_url;
  }

  async function openTelegram() {
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${API_URL}/auth/telegram/session`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ locale }),
      });
      if (!response.ok) throw new Error(dict.telegramSessionError);
      const data = await response.json();
      setSessionToken(data.session_token);
      setBotUrl(data.bot_url);
      window.sessionStorage.setItem(
        TELEGRAM_SESSION_KEY,
        JSON.stringify({
          sessionToken: data.session_token,
          botUrl: data.bot_url,
          expiresAt: data.expires_at,
        } satisfies StoredTelegramSession),
      );
      window.open(data.bot_url, "_blank", "noopener,noreferrer");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : dict.genericError);
    } finally {
      setBusy(false);
    }
  }

  async function verify() {
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${API_URL}/auth/telegram/verify`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_token: sessionToken, code }),
      });
      if (!response.ok) {
        const detail = (await response.json()).detail;
        throw new Error(
          detail === "Challenge expired" ? dict.codeExpired : dict.invalidCode,
        );
      }
      const data = await response.json();
      window.localStorage.setItem("stadiongo_token", data.access_token);
      await continueAfterLogin(data.access_token);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : dict.genericError);
    } finally {
      setBusy(false);
    }
  }

  function restartTelegramLogin() {
    window.sessionStorage.removeItem(TELEGRAM_SESSION_KEY);
    setSessionToken("");
    setBotUrl("");
    setCode("");
    setError("");
  }

  async function demoLogin() {
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${API_URL}/auth/dev-login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ role: "customer" }),
      });
      if (!response.ok) throw new Error("Demo login is available only locally");
      const data = await response.json();
      window.localStorage.setItem("stadiongo_token", data.access_token);
      await continueAfterLogin(data.access_token);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : dict.genericError);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-card">
      <div className="telegram-icon">✈</div>
      <h1>{dict.authTitle}</h1>
      <p>{dict.authText}</p>
      {!sessionToken ? (
        <button className="telegram-button" onClick={openTelegram} disabled={busy}>
          {dict.openBot}
          <Icon name="arrow" />
        </button>
      ) : (
        <div className="code-form">
          <p className="code-hint">{dict.returnFromBot}</p>
          <label>
            {dict.enterCode}
            <input
              inputMode="numeric"
              autoComplete="one-time-code"
              value={code}
              onChange={(event) =>
                setCode(event.target.value.replace(/\D/g, "").slice(0, 6))
              }
              placeholder="• • • • • •"
            />
          </label>
          <button
            className="primary wide"
            onClick={verify}
            disabled={busy || code.length !== 6}
          >
            {dict.confirm}
          </button>
          <div className="code-actions">
            {botUrl && (
              <a href={botUrl} target="_blank" rel="noreferrer">
                {dict.openBotAgain}
              </a>
            )}
            <button type="button" onClick={restartTelegramLogin}>
              {dict.restartLogin}
            </button>
          </div>
        </div>
      )}
      {process.env.NODE_ENV !== "production" && (
        <button className="demo-link" onClick={demoLogin}>
          Demo: customer login
        </button>
      )}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <p className="secure-note">
        <Icon name="shield" />
        {dict.secureLogin}
      </p>
    </div>
  );
}
