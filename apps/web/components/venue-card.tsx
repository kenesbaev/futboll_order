import Image from "next/image";
import Link from "next/link";
import { localized, type Dictionary } from "@/lib/i18n";
import type { Locale, Venue } from "@/lib/types";
import { Icon } from "./icons";

export function VenueCard({ venue, locale, dict }: { venue: Venue; locale: Locale; dict: Dictionary }) {
  const image = venue.images[0];
  return <article className="venue-card">
    <Link href={`/${locale}/fields/${venue.slug}`} className="venue-image-wrap">
      {image && <Image src={image.url} alt={localized(image, "alt", locale)} fill sizes="(max-width: 720px) 100vw, 420px" className="venue-image" />}
      <span className="availability-pill"><span />{dict.availableNow}</span>
    </Link>
    <div className="venue-content">
      <div className="venue-heading"><div><h3>{localized(venue, "name", locale)}</h3><p><Icon name="pin" />{localized(venue, "address", locale)}</p></div><span className="rating">★ 4.9</span></div>
      <div className="tag-row"><span>{venue.pitches[0]?.capacity ?? "6x6"}</span><span>{dict.artificial}</span><span>{dict.open}</span></div>
      <div className="venue-bottom"><div><small>{dict.from}</small><strong>220 000 <em>so&apos;m / {dict.hour}</em></strong></div><Link href={`/${locale}/fields/${venue.slug}`}>{dict.details}<Icon name="arrow" /></Link></div>
    </div>
  </article>;
}
