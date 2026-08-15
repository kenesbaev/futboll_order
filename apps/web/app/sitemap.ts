import type { MetadataRoute } from "next";
import { getVenues } from "@/lib/api";

export default async function sitemap(): Promise<MetadataRoute.Sitemap> { const base = process.env.NEXT_PUBLIC_WEB_URL ?? "http://localhost:3000"; const venues = await getVenues(); const pages = ["", "/fields", "/login", "/owner"]; return ["ru","kaa"].flatMap((locale) => [...pages.map((page) => ({ url: `${base}/${locale}${page}`, changeFrequency: page === "" ? "daily" as const : "weekly" as const, priority: page === "" ? 1 : .7 })), ...venues.map((venue) => ({ url: `${base}/${locale}/fields/${venue.slug}`, changeFrequency: "daily" as const, priority: .9 }))]); }
