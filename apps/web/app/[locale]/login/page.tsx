import { Suspense } from "react";
import { notFound } from "next/navigation";
import { TelegramLogin } from "@/components/telegram-login";
import { getDictionary, isLocale } from "@/lib/i18n";

export default async function LoginPage({ params }: { params: Promise<{ locale: string }> }) { const { locale } = await params; if (!isLocale(locale)) notFound(); return <section className="auth-page"><Suspense fallback={<div className="auth-card" />}><TelegramLogin locale={locale} dict={getDictionary(locale)} /></Suspense></section>; }
