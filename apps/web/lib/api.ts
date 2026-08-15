import type { Slot, Venue } from "./types";

const API_URL =
  process.env.NEXT_PUBLIC_API_URL ??
  (process.env.NODE_ENV === "production"
    ? "/api/v1"
    : "http://127.0.0.1:8000/api/v1");

export const fallbackVenue: Venue = {
  id: "00000000-0000-0000-0000-000000000001",
  slug: "aral-arena",
  name_ru: "Aral Arena",
  name_kaa: "Aral Arena",
  description_ru: "Современное поле с вечерним освещением и раздевалкой.",
  description_kaa: "Keshki jaqtılandırıwı hám kiyim almastırıw bólimi bar zamanagóy maydan.",
  address_ru: "Нукус, улица Амира Темура, 12",
  address_kaa: "Nókis, Amir Temur kóshesi, 12",
  latitude: "42.461100",
  longitude: "59.616600",
  amenities: ["lighting", "changing_room", "parking", "shower"],
  region: { id: 1, slug: "nukus", name_ru: "Нукус", name_kaa: "Nókis" },
  pitches: [
    {
      id: "00000000-0000-0000-0000-000000000002",
      name_ru: "Основное поле",
      name_kaa: "Tiykarǵı maydan",
      capacity: "6x6",
      surface: "artificial",
      roof: "open",
    },
  ],
  images: [
    {
      id: "00000000-0000-0000-0000-000000000003",
      url: "https://images.unsplash.com/photo-1574629810360-7efbbe195018?auto=format&fit=crop&w=1600&q=85",
      alt_ru: "Футбольное поле Aral Arena",
      alt_kaa: "Aral Arena futbol maydanı",
    },
  ],
};

async function fetchJson<T>(path: string): Promise<T | null> {
  try {
    const response = await fetch(`${API_URL}${path}`, { next: { revalidate: 30 } });
    return response.ok ? ((await response.json()) as T) : null;
  } catch {
    return null;
  }
}

export async function getVenues(filters: Record<string, string | undefined> = {}): Promise<Venue[]> {
  const params = new URLSearchParams({ region: "nukus" });
  for (const [key, value] of Object.entries(filters)) {
    if (value) params.set(key, value);
  }
  return (await fetchJson<Venue[]>(`/public/venues?${params}`)) ?? [fallbackVenue];
}

export async function getVenue(slug: string): Promise<Venue | null> {
  if (slug === fallbackVenue.slug) {
    return (await fetchJson<Venue>(`/public/venues/${slug}`)) ?? fallbackVenue;
  }
  return fetchJson<Venue>(`/public/venues/${slug}`);
}

export async function getAvailability(pitchId: string, date: string): Promise<Slot[]> {
  const fetched = await fetchJson<Slot[]>(`/public/pitches/${pitchId}/availability?date=${date}`);
  if (fetched) return fetched;
  return [18, 19, 20, 21].map((hour, index) => ({
    starts_at: `${date}T${String(hour).padStart(2, "0")}:00:00+05:00`,
    ends_at: `${date}T${String(hour + 1).padStart(2, "0")}:00:00+05:00`,
    price_uzs: index === 0 || index === 3 ? 220000 : 240000,
    available: true,
    unavailable_reason: null,
  }));
}

export async function getPaymentProviders(): Promise<string[]> {
  const config = await fetchJson<{ payment_providers: string[] }>("/public/config");
  return config?.payment_providers ?? ["sandbox"];
}

export { API_URL };
