import { notFound } from "next/navigation";
import { BookingsView } from "@/components/bookings-view";
import { getDictionary, isLocale } from "@/lib/i18n";

export default async function BookingsPage({ params }: { params: Promise<{ locale: string }> }) { const { locale } = await params; if (!isLocale(locale)) notFound(); const dict = getDictionary(locale); return <section className="dashboard-page shell"><div className="page-intro"><p className="eyebrow">STADIONGO PLAY</p><h1>{dict.bookingsTitle}</h1></div><BookingsView locale={locale} dict={dict} /></section>; }
