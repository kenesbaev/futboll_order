"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { API_URL } from "@/lib/api";
import type { Dictionary } from "@/lib/i18n";
import type { Locale } from "@/lib/types";
import { Icon } from "./icons";

type Booking = {
  id: string;
  status: string;
  public_code: string;
  starts_at: string;
  ends_at: string;
  gross_amount_uzs: number;
  pitch: { name_ru: string; name_kaa: string };
};

type LoadState = "loading" | "guest" | "ready" | "error";

export function BookingsView({ locale, dict }: { locale: Locale; dict: Dictionary }) {
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [state, setState] = useState<LoadState>("loading");

  useEffect(() => {
    let active = true;
    const token = window.localStorage.getItem("stadiongo_token");
    if (!token) {
      Promise.resolve().then(() => active && setState("guest"));
      return () => {
        active = false;
      };
    }

    fetch(`${API_URL}/client/bookings`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(async (response) => {
        if (response.status === 401) {
          window.localStorage.removeItem("stadiongo_token");
          window.dispatchEvent(new Event("stadiongo-auth-changed"));
          if (active) setState("guest");
          return null;
        }
        if (!response.ok) throw new Error("Bookings request failed");
        return response.json() as Promise<Booking[]>;
      })
      .then((data) => {
        if (!active || !data) return;
        setBookings(data);
        setState("ready");
      })
      .catch(() => {
        if (active) setState("error");
      });

    return () => {
      active = false;
    };
  }, []);

  if (state === "loading") return <div className="loading-line" />;

  if (state === "guest") {
    return (
      <div className="empty-state">
        <span>
          <Icon name="user" />
        </span>
        <h2>
          {locale === "ru"
            ? "Войдите через Telegram, чтобы увидеть свои бронирования."
            : "Bronlarıńızdı kóriw ushın Telegram arqalı kiriń."}
        </h2>
        <Link className="primary" href={`/${locale}/login`}>
          {dict.login}
          <Icon name="arrow" />
        </Link>
      </div>
    );
  }

  if (state === "error") {
    return (
      <p className="form-error" role="alert">
        {locale === "ru"
          ? "Не удалось загрузить бронирования. Обновите страницу."
          : "Bronlardı júklew múmkin bolmadı. Betti jańalań."}
      </p>
    );
  }

  if (!bookings.length) {
    return (
      <div className="empty-state">
        <span>
          <Icon name="calendar" />
        </span>
        <h2>{dict.noBookings}</h2>
        <Link className="primary" href={`/${locale}/fields`}>
          {dict.findField}
          <Icon name="arrow" />
        </Link>
      </div>
    );
  }

  return (
    <div className="booking-list">
      {bookings.map((booking) => (
        <article key={booking.id}>
          <div className="booking-date">
            <strong>{new Date(booking.starts_at).getDate()}</strong>
            <span>
              {new Date(booking.starts_at).toLocaleDateString(locale, {
                month: "short",
              })}
            </span>
          </div>
          <div>
            <span className="status-chip">{booking.status}</span>
            <h2>{locale === "ru" ? booking.pitch.name_ru : booking.pitch.name_kaa}</h2>
            <p>
              {new Date(booking.starts_at).toLocaleTimeString("ru-RU", {
                hour: "2-digit",
                minute: "2-digit",
              })}
              {" — "}
              {new Date(booking.ends_at).toLocaleTimeString("ru-RU", {
                hour: "2-digit",
                minute: "2-digit",
              })}
            </p>
          </div>
          <div className="booking-code">
            <span>CODE</span>
            <strong>{booking.public_code}</strong>
          </div>
        </article>
      ))}
    </div>
  );
}
