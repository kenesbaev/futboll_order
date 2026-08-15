import Link from "next/link";
import Image from "next/image";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Icon } from "@/components/icons";
import { VenueCard } from "@/components/venue-card";
import { getVenues } from "@/lib/api";
import { getDictionary, isLocale } from "@/lib/i18n";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  const languages = { ru: "/ru", kaa: "/kaa" } as NonNullable<
    NonNullable<Metadata["alternates"]>["languages"]
  >;
  return { title: locale === "kaa" ? "Futbol maydanın bronlaw" : "Бронирование футбольных полей", alternates: { languages } };
}

export default async function Home({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const dict = getDictionary(locale);
  const venues = await getVenues();
  return <>
    <section className="hero">
      <Image src="https://images.unsplash.com/photo-1551958219-acbc608c6377?auto=format&fit=crop&w=2000&q=85" alt="" fill priority className="hero-image" />
      <div className="hero-overlay" />
      <div className="shell hero-content"><p className="kicker"><span />{dict.heroKicker}</p><h1>{dict.heroTitle}</h1><p className="hero-copy">{dict.heroText}</p>
        <form action={`/${locale}/fields`} className="search-bar">
          <label><span><Icon name="pin" />{dict.location}</span><strong>{dict.nukus}</strong></label>
          <label><span><Icon name="calendar" />{dict.date}</span><strong>{dict.tonight}</strong></label>
          <label><span><Icon name="clock" />{dict.time}</span><strong>{dict.evening}</strong></label>
          <button type="submit"><Icon name="search" />{dict.findField}</button>
        </form>
      </div>
      <div className="trust-strip"><div className="shell"><span><Icon name="shield" />{dict.trusted}</span><span>{dict.feature1}</span><span>{dict.feature2}</span><span>{dict.feature3}</span></div></div>
    </section>
    <section className="section shell"><div className="section-heading"><div><p className="eyebrow">STADIONGO</p><h2>{dict.availableNow}</h2></div><Link href={`/${locale}/fields`}>{dict.allFields}<Icon name="arrow" /></Link></div><div className="venue-grid">{venues.slice(0,3).map((venue) => <VenueCard key={venue.id} venue={venue} locale={locale} dict={dict} />)}</div></section>
    <section className="how"><div className="shell"><p className="eyebrow">01 — 02 — 03</p><h2>{dict.howTitle}</h2><div className="step-grid">{[["01",dict.step1,dict.step1Text,"pin"],["02",dict.step2,dict.step2Text,"shield"],["03",dict.step3,dict.step3Text,"check"]].map(([num,title,text,icon]) => <article key={num}><span className="step-num">{num}</span><div className="step-icon"><Icon name={icon} /></div><h3>{title}</h3><p>{text}</p></article>)}</div></div></section>
    <section className="owner-banner shell"><div><p className="eyebrow">STADIONGO BUSINESS</p><h2>{dict.ownerTitle}</h2><p>{dict.ownerText}</p></div><Link href={`/${locale}/owner`}>{dict.ownerCta}<Icon name="arrow" /></Link></section>
  </>;
}
