import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest { return { name: "StadionGo", short_name: "StadionGo", description: "Football field booking in Karakalpakstan", start_url: "/kaa", display: "standalone", background_color: "#f4f6ef", theme_color: "#0b3d2e" }; }
