"use client";

import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { API_URL } from "@/lib/api";
import type { Locale } from "@/lib/types";
import { Icon } from "./icons";

export function SandboxPayment({ locale }: { locale: Locale }) {
  const search = useSearchParams(); const router = useRouter(); const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  const payment = search.get("payment");
  async function complete() { if (!payment) return; setBusy(true); const response = await fetch(`${API_URL}/payments/sandbox/${payment}/complete`, { method: "POST" }); if (response.ok) router.push(`/${locale}/bookings?paid=1`); else { setError((await response.json()).detail ?? "Payment error"); setBusy(false); } }
  return <div className="payment-card"><span className="sandbox-badge">SANDBOX</span><div className="payment-logo">SG</div><h1>{locale === "ru" ? "Тестовая оплата" : "Test tólemi"}</h1><p>{locale === "ru" ? "В production этот экран заменят защищённые страницы CLICK или Payme." : "Productionda bul ekrandı CLICK yamasa Payme qorǵalǵan beti almastıradı."}</p><button className="primary wide" onClick={complete} disabled={!payment || busy}>{busy ? "…" : locale === "ru" ? "Подтвердить оплату" : "Tólemdi tastıyıqlaw"}<Icon name="shield" /></button>{error && <p className="form-error">{error}</p>}<small>{locale === "ru" ? "Возврат на сайт сам по себе не подтверждает бронь." : "Saytqa qaytıw ózi bronlawdı tastıyıqlamaydı."}</small></div>;
}
