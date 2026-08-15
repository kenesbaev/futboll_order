import Link from "next/link";
import type { Dictionary } from "@/lib/i18n";
import type { Locale } from "@/lib/types";
import { Icon } from "./icons";

export function Footer({ locale, dict }: { locale: Locale; dict: Dictionary }) {
  return <footer className="site-footer"><div className="shell footer-inner">
    <Link href={`/${locale}`} className="brand light"><span className="brand-mark"><Icon name="ball" /></span><span>STADION<span>GO</span></span></Link>
    <p>{dict.footer}</p><p>© {new Date().getFullYear()} StadionGo</p>
  </div></footer>;
}
