import { Suspense } from "react";
import { notFound } from "next/navigation";
import { SandboxPayment } from "@/components/sandbox-payment";
import { isLocale } from "@/lib/i18n";

export default async function PaymentPage({ params }: { params: Promise<{ locale: string }> }) { const { locale } = await params; if (!isLocale(locale)) notFound(); return <section className="auth-page"><Suspense fallback={<div className="payment-card" />}><SandboxPayment locale={locale} /></Suspense></section>; }
