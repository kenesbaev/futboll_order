import type { MetadataRoute } from "next";

export default function robots(): MetadataRoute.Robots { const base = process.env.NEXT_PUBLIC_WEB_URL ?? "http://localhost:3000"; return { rules: [{ userAgent: "*", allow: ["/ru/", "/kaa/"], disallow: ["/ru/admin", "/kaa/admin", "/ru/bookings", "/kaa/bookings"] }], sitemap: `${base}/sitemap.xml` }; }
