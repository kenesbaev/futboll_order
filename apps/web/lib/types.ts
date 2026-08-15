export type Locale = "ru" | "kaa";

export type Pitch = {
  id: string;
  name_ru: string;
  name_kaa: string;
  capacity: string;
  surface: string;
  roof: string;
};

export type Venue = {
  id: string;
  slug: string;
  name_ru: string;
  name_kaa: string;
  description_ru: string;
  description_kaa: string;
  address_ru: string;
  address_kaa: string;
  latitude: string;
  longitude: string;
  amenities: string[];
  region: { id: number; slug: string; name_ru: string; name_kaa: string };
  pitches: Pitch[];
  images: Array<{ id: string; url: string; alt_ru: string; alt_kaa: string }>;
};

export type Slot = {
  starts_at: string;
  ends_at: string;
  price_uzs: number;
  available: boolean;
  unavailable_reason: string | null;
};
