import Image from "next/image";
import Link from "next/link";
import { notFound } from "next/navigation";
import { BookingPanel } from "@/components/booking-panel";
import { Icon } from "@/components/icons";
import { getAvailability, getPaymentProviders, getVenue } from "@/lib/api";
import { getDictionary, isLocale, localized } from "@/lib/i18n";

function tashkentDate() { return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Tashkent", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date()); }

export default async function FieldDetail({ params, searchParams }: { params: Promise<{ locale: string; slug: string }>; searchParams: Promise<{ date?: string }> }) {
  const { locale, slug } = await params; if (!isLocale(locale)) notFound();
  const venue = await getVenue(slug); if (!venue || !venue.pitches.length) notFound();
  const dict = getDictionary(locale); const pitch = venue.pitches[0]; const today = tashkentDate(); const requestedDate = (await searchParams).date; const date = requestedDate && /^\d{4}-\d{2}-\d{2}$/.test(requestedDate) && requestedDate >= today ? requestedDate : today; const [slots, paymentProviders] = await Promise.all([getAvailability(pitch.id, date), getPaymentProviders()]); const image = venue.images[0];
  const schema = { "@context": "https://schema.org", "@type": "SportsActivityLocation", name: localized(venue,"name",locale), address: localized(venue,"address",locale), geo: { "@type": "GeoCoordinates", latitude: venue.latitude, longitude: venue.longitude } };
  return <div className="detail-page"><script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(schema) }} /><div className="shell"><Link className="back-link" href={`/${locale}/fields`}>← {dict.back}</Link>
    <div className="detail-hero">{image && <Image src={image.url} alt={localized(image,"alt",locale)} fill priority sizes="100vw" />}</div>
    <form className="date-picker"><label>{dict.date}<input type="date" name="date" defaultValue={date} min={today} /></label><button type="submit">{dict.chooseTime}</button></form>
    <div className="detail-layout"><article className="detail-copy"><div className="detail-title"><div><p className="eyebrow">{venue.region[`name_${locale}`]}</p><h1>{localized(venue,"name",locale)}</h1><p><Icon name="pin" />{localized(venue,"address",locale)}</p></div><span className="rating large">★ 4.9</span></div><p className="description">{localized(venue,"description",locale)}</p><div className="pitch-facts"><span><strong>{pitch.capacity}</strong>{dict.capacity}</span><span><strong>{dict.artificial}</strong>{dict.surface}</span><span><strong>{dict.open}</strong>{dict.roof}</span></div><h2>{dict.amenities}</h2><div className="amenity-grid">{venue.amenities.map((item) => <span key={item}><Icon name="check" />{item.replaceAll("_", " ")}</span>)}</div><h2>{dict.rules}</h2><p>{dict.ruleText}</p><a className="map-link" href={`https://www.openstreetmap.org/?mlat=${venue.latitude}&mlon=${venue.longitude}#map=17/${venue.latitude}/${venue.longitude}`} target="_blank" rel="noreferrer"><Icon name="pin" />{dict.openMap}<Icon name="arrow" /></a></article><BookingPanel slots={slots} pitchId={pitch.id} date={date} locale={locale} dict={dict} paymentProviders={paymentProviders} /></div>
  </div></div>;
}
