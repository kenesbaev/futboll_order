"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import type { Dictionary } from "@/lib/i18n";
import type { Locale, Slot } from "@/lib/types";
import { API_URL } from "@/lib/api";
import { Icon } from "./icons";

const money = new Intl.NumberFormat("ru-RU");

export function BookingPanel({ slots, pitchId, date, locale, dict, paymentProviders }: { slots: Slot[]; pitchId: string; date: string; locale: Locale; dict: Dictionary; paymentProviders: string[] }) {
  const [selected, setSelected] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [provider, setProvider] = useState(paymentProviders[0] ?? "");
  const router = useRouter();
  const total = useMemo(() => selected.reduce((sum, i) => sum + slots[i].price_uzs, 0), [selected, slots]);

  function toggle(index: number) {
    if (!slots[index].available) return;
    const next = selected.includes(index) ? selected.filter((value) => value !== index) : [...selected, index].sort();
    if (next.length > 1 && next[next.length - 1] - next[0] + 1 !== next.length) {
      setError(locale === "ru" ? "Выберите последовательные часы" : "Izbe-iz saatlardı saylań");
      return;
    }
    setError("");
    setSelected(next);
  }

  async function reserve() {
    if (!selected.length) return;
    setBusy(true);
    setError("");
    const token = window.localStorage.getItem("stadiongo_token");
    if (!token) {
      window.sessionStorage.setItem("stadiongo_selection", JSON.stringify({ pitchId, date, hours: selected.map((i) => new Date(slots[i].starts_at).getHours()), provider }));
      router.push(`/${locale}/login?next=booking`);
      return;
    }
    try {
      const response = await fetch(`${API_URL}/client/holds`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({ pitch_id: pitchId, date, hours: selected.map((i) => new Date(slots[i].starts_at).getHours()), idempotency_key: crypto.randomUUID() }),
      });
      if (!response.ok) throw new Error((await response.json()).detail ?? "Booking error");
      const hold = await response.json();
      const payment = await fetch(`${API_URL}/client/payments/checkout`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({ hold_id: hold.id, provider, idempotency_key: crypto.randomUUID() }),
      });
      if (!payment.ok) throw new Error((await payment.json()).detail ?? "Payment error");
      const data = await payment.json();
      window.location.href = data.redirect_url;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Booking error");
      setBusy(false);
    }
  }

  return <aside className="booking-panel">
    <div className="booking-head"><div><span>{dict.chooseTime}</span><strong>{new Date(`${date}T12:00:00`).toLocaleDateString(locale === "ru" ? "ru-RU" : "kaa", { weekday: "long", day: "numeric", month: "long" })}</strong></div><Icon name="calendar" /></div>
    <p className="muted"><Icon name="clock" />{dict.slotHint}</p>
    <div className="slot-grid">
      {slots.map((slot, index) => <button key={slot.starts_at} type="button" className={`slot ${selected.includes(index) ? "selected" : ""}`} disabled={!slot.available} onClick={() => toggle(index)}>
        <strong>{new Date(slot.starts_at).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Tashkent" })}</strong>
        <small>{slot.available ? `${money.format(slot.price_uzs)} so'm` : dict.unavailable}</small>
      </button>)}
    </div>
    <div className="provider-row" aria-label={locale === "ru" ? "Способ оплаты" : "Tólem usılı"}>
      {["click", "payme", "sandbox"].map((item) => <button key={item} type="button" className={provider === item ? "active" : ""} disabled={!paymentProviders.includes(item)} onClick={() => setProvider(item)}>{item === "sandbox" ? "TEST" : item.toUpperCase()}</button>)}
    </div>
    {error && <p className="form-error" role="alert">{error}</p>}
    <div className="booking-total"><span>{dict.total}</span><strong>{money.format(total)} so&apos;m</strong></div>
    <button className="primary wide" type="button" onClick={reserve} disabled={!selected.length || busy || !provider}>{busy ? "…" : dict.continue}<Icon name="arrow" /></button>
    <p className="payment-note"><Icon name="shield" />{dict.trusted}</p>
  </aside>;
}
