import { notFound } from "next/navigation";
import { VenueCard } from "@/components/venue-card";
import { Icon } from "@/components/icons";
import { getVenues } from "@/lib/api";
import { getDictionary, isLocale } from "@/lib/i18n";

export default async function Fields({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<Record<string, string | undefined>> }) {
  const { locale } = await params; if (!isLocale(locale)) notFound();
  const filters = await searchParams;
  const dict = getDictionary(locale); const venues = await getVenues(filters);
  return <div className="catalog-page shell"><div className="page-intro"><p className="eyebrow">NÓKIS · NUKUS</p><h1>{dict.catalogTitle}</h1><p>{dict.catalogText}</p></div>
    <form className="filter-bar"><label className="search-input"><Icon name="search" /><input name="search" defaultValue={filters.search} placeholder={dict.search} /></label><label><span>{dict.capacity}</span><select name="capacity" defaultValue={filters.capacity ?? ""}><option value="">{dict.any}</option><option>5x5</option><option>6x6</option><option>11x11</option></select></label><label><span>{dict.surface}</span><select name="surface" defaultValue={filters.surface ?? ""}><option value="">{dict.any}</option><option value="artificial">{dict.artificial}</option><option value="grass">{dict.grass}</option></select></label><label><span>{dict.roof}</span><select name="roof" defaultValue={filters.roof ?? ""}><option value="">{dict.any}</option><option value="open">{dict.open}</option><option value="covered">{dict.covered}</option></select></label><button type="submit" aria-label={dict.findField}><Icon name="search" /></button></form>
    <div className="catalog-layout"><div className="venue-list">{venues.map((venue) => <VenueCard key={venue.id} venue={venue} locale={locale} dict={dict} />)}</div><aside className="map-card"><iframe title={dict.map} loading="lazy" src="https://www.openstreetmap.org/export/embed.html?bbox=59.55%2C42.41%2C59.70%2C42.52&amp;layer=mapnik&amp;marker=42.4611%2C59.6166" /><div><strong><Icon name="pin" />{dict.map}</strong><span>{venues.length} {dict.navFields.toLowerCase()}</span></div></aside></div>
  </div>;
}
