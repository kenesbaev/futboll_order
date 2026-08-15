"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { Dictionary } from "@/lib/i18n";
import type { Locale } from "@/lib/types";
import { Icon } from "./icons";

export function Header({ locale, dict }: { locale: Locale; dict: Dictionary }) {
  const other = locale === "ru" ? "kaa" : "ru";
  const pathname = usePathname();
  const [loggedIn, setLoggedIn] = useState(false);

  useEffect(() => {
    const refreshAuthState = () => {
      setLoggedIn(Boolean(window.localStorage.getItem("stadiongo_token")));
    };
    refreshAuthState();
    window.addEventListener("stadiongo-auth-changed", refreshAuthState);
    return () => window.removeEventListener("stadiongo-auth-changed", refreshAuthState);
  }, [pathname]);

  return (
    <header className="site-header">
      <div className="shell header-inner">
        <Link href={`/${locale}`} className="brand" aria-label="StadionGo">
          <span className="brand-mark">
            <Icon name="ball" />
          </span>
          <span>
            STADION<span>GO</span>
          </span>
        </Link>
        <nav className="desktop-nav" aria-label="Main navigation">
          <Link href={`/${locale}/fields`}>{dict.navFields}</Link>
          <Link href={`/${locale}/bookings`}>{dict.navBookings}</Link>
          <Link href={`/${locale}/owner`}>{dict.navOwners}</Link>
        </nav>
        <div className="header-actions">
          <Link href={`/${other}`} className="language-switch">
            {other.toUpperCase()}
          </Link>
          <Link
            href={loggedIn ? `/${locale}/bookings` : `/${locale}/login`}
            className="login-button"
          >
            <Icon name={loggedIn ? "check" : "user"} />
            {loggedIn ? dict.navBookings : dict.login}
          </Link>
        </div>
      </div>
    </header>
  );
}
