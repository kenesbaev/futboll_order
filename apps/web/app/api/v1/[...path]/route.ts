import { getRuntimeEnv, type D1Database } from "@/lib/sites-runtime";

export const dynamic = "force-dynamic";

const PITCH_ID = "00000000-0000-0000-0000-000000000002";
const SESSION_SECONDS = 7 * 24 * 60 * 60;
const HOLD_SECONDS = 10 * 60;

type RouteContext = { params: Promise<{ path: string[] }> };
type UserSession = {
  id: string;
  telegram_id: string;
  phone: string;
  preferred_locale: string;
};

const venue = {
  id: "00000000-0000-0000-0000-000000000001",
  slug: "aral-arena",
  name_ru: "Aral Arena",
  name_kaa: "Aral Arena",
  description_ru:
    "Современное футбольное поле с вечерним освещением, раздевалкой и парковкой.",
  description_kaa:
    "Keshki jaqtılandırıwı, kiyim almastırıw bólimi hám parkingi bar zamanagóy maydan.",
  address_ru: "Нукус, улица Амира Темура, 12",
  address_kaa: "Nókis, Amir Temur kóshesi, 12",
  latitude: "42.461100",
  longitude: "59.616600",
  amenities: ["lighting", "changing_room", "parking", "shower"],
  region: { id: 1, slug: "nukus", name_ru: "Нукус", name_kaa: "Nókis" },
  pitches: [
    {
      id: PITCH_ID,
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

function json(data: unknown, status = 200): Response {
  return Response.json(data, {
    status,
    headers: { "Cache-Control": "no-store" },
  });
}

async function body(request: Request): Promise<Record<string, unknown>> {
  try {
    return (await request.json()) as Record<string, unknown>;
  } catch {
    return {};
  }
}

function randomToken(bytes = 24): string {
  const values = crypto.getRandomValues(new Uint8Array(bytes));
  return Array.from(values, (value) => value.toString(16).padStart(2, "0")).join("");
}

function randomCode(): string {
  const values = crypto.getRandomValues(new Uint32Array(1));
  return String(100000 + (values[0] % 900000));
}

async function sha256(value: string): Promise<string> {
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(value),
  );
  return Array.from(new Uint8Array(digest), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}

function bearer(request: Request): string | null {
  const header = request.headers.get("authorization");
  return header?.startsWith("Bearer ") ? header.slice(7) : null;
}

async function currentUser(request: Request, db: D1Database): Promise<UserSession | null> {
  const token = bearer(request);
  if (!token) return null;
  return db
    .prepare(
      `SELECT u.id, u.telegram_id, u.phone, u.preferred_locale
       FROM sessions s
       JOIN users u ON u.id = s.user_id
       WHERE s.token_hash = ? AND s.expires_at > ?`,
    )
    .bind(await sha256(token), Math.floor(Date.now() / 1000))
    .first<UserSession>();
}

async function telegramSend(
  chatId: string,
  text: string,
  replyMarkup?: Record<string, unknown>,
): Promise<void> {
  const runtime = getRuntimeEnv();
  if (!runtime.TELEGRAM_BOT_TOKEN) throw new Error("Telegram is not configured");
  const payload: Record<string, unknown> = { chat_id: chatId, text };
  if (replyMarkup) payload.reply_markup = replyMarkup;
  const response = await fetch(
    `https://api.telegram.org/bot${runtime.TELEGRAM_BOT_TOKEN}/sendMessage`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!response.ok) throw new Error("Telegram delivery failed");
}

function priceForHour(hour: number): number {
  return hour === 18 || hour === 21 ? 220_000 : 240_000;
}

function slotStart(date: string, hour: number): string {
  return `${date}T${String(hour).padStart(2, "0")}:00:00+05:00`;
}

function isDate(value: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(Date.parse(value));
}

function isSequential(hours: number[]): boolean {
  return hours.every((hour, index) => index === 0 || hour === hours[index - 1] + 1);
}

async function publicAvailability(
  db: D1Database,
  pitchId: string,
  date: string,
): Promise<Response> {
  if (pitchId !== PITCH_ID || !isDate(date)) return json({ detail: "Not found" }, 404);
  const now = Math.floor(Date.now() / 1000);
  const rows = await db
    .prepare(
      `SELECT s.starts_at
       FROM booking_slots s
       LEFT JOIN booking_holds h ON h.id = s.hold_id
       WHERE s.pitch_id = ?
         AND s.starts_at LIKE ?
         AND (s.kind = 'booking' OR (h.status = 'held' AND h.expires_at > ?))`,
    )
    .bind(pitchId, `${date}%`, now)
    .all<{ starts_at: string }>();
  const blocked = new Set(rows.results.map((row) => row.starts_at));
  return json(
    [18, 19, 20, 21].map((hour) => {
      const startsAt = slotStart(date, hour);
      return {
        starts_at: startsAt,
        ends_at: slotStart(date, hour + 1),
        price_uzs: priceForHour(hour),
        available: !blocked.has(startsAt),
        unavailable_reason: blocked.has(startsAt) ? "booked" : null,
      };
    }),
  );
}

async function createTelegramSession(request: Request, db: D1Database): Promise<Response> {
  const payload = await body(request);
  const locale = payload.locale === "ru" ? "ru" : "kaa";
  const token = randomToken();
  const now = Math.floor(Date.now() / 1000);
  const expiresAt = now + HOLD_SECONDS;
  await db
    .prepare(
      `INSERT INTO telegram_challenges
       (id, public_token_hash, locale, expires_at, attempts)
       VALUES (?, ?, ?, ?, 0)`,
    )
    .bind(crypto.randomUUID(), await sha256(token), locale, expiresAt)
    .run();
  const username = getRuntimeEnv().TELEGRAM_BOT_USERNAME || "StadionGoBot";
  return json({
    session_token: token,
    bot_url: `https://t.me/${username}?start=${token}`,
    expires_at: new Date(expiresAt * 1000).toISOString(),
  });
}

async function telegramWebhook(request: Request, db: D1Database): Promise<Response> {
  const runtime = getRuntimeEnv();
  if (
    runtime.TELEGRAM_WEBHOOK_SECRET &&
    request.headers.get("x-telegram-bot-api-secret-token") !==
      runtime.TELEGRAM_WEBHOOK_SECRET
  ) {
    return json({ detail: "Invalid Telegram webhook secret" }, 401);
  }
  const update = await body(request);
  const message = (update.message ?? {}) as Record<string, unknown>;
  const chat = (message.chat ?? {}) as Record<string, unknown>;
  const sender = (message.from ?? {}) as Record<string, unknown>;
  if (chat.type !== "private" || !sender.id) return json({ ok: true });

  const chatId = String(chat.id);
  const senderId = String(sender.id);
  const text = String(message.text ?? "");
  const now = Math.floor(Date.now() / 1000);

  if (text.startsWith("/start")) {
    const token = text.split(/\s+/, 2)[1];
    if (!token) {
      await telegramSend(
        chatId,
        "Начните вход на сайте StadionGo / StadionGo saytında kiriwdi baslań",
      );
      return json({ ok: true });
    }
    const challenge = await db
      .prepare(
        `SELECT id FROM telegram_challenges
         WHERE public_token_hash = ? AND expires_at > ? AND used_at IS NULL`,
      )
      .bind(await sha256(token), now)
      .first<{ id: string }>();
    if (!challenge) {
      await telegramSend(chatId, "Ссылка истекла / Silteme eskirgen");
      return json({ ok: true });
    }
    await db
      .prepare("UPDATE telegram_challenges SET telegram_id = ? WHERE id = ?")
      .bind(senderId, challenge.id)
      .run();
    await telegramSend(chatId, "Выберите язык / Tildi tańlań", {
      keyboard: [[{ text: "Qaraqalpaqsha" }, { text: "Русский" }]],
      resize_keyboard: true,
    });
    return json({ ok: true });
  }

  const challenge = await db
    .prepare(
      `SELECT id, locale FROM telegram_challenges
       WHERE telegram_id = ? AND expires_at > ? AND used_at IS NULL
       ORDER BY expires_at DESC LIMIT 1`,
    )
    .bind(senderId, now)
    .first<{ id: string; locale: string }>();
  if (!challenge) return json({ ok: true });

  if (text === "Qaraqalpaqsha" || text === "Русский") {
    const locale = text === "Русский" ? "ru" : "kaa";
    await db
      .prepare("UPDATE telegram_challenges SET locale = ? WHERE id = ?")
      .bind(locale, challenge.id)
      .run();
    const prompt =
      locale === "ru" ? "Отправьте свой номер телефона" : "Telefon nomerińizdi jiberiń";
    await telegramSend(chatId, prompt, {
      keyboard: [[{ text: prompt, request_contact: true }]],
      resize_keyboard: true,
      one_time_keyboard: true,
    });
    return json({ ok: true });
  }

  const contact = (message.contact ?? {}) as Record<string, unknown>;
  if (contact.user_id) {
    if (String(contact.user_id) !== senderId) {
      await telegramSend(
        chatId,
        "Отправьте только собственный номер / Tek óz nomerińizdi jiberiń",
      );
      return json({ ok: true });
    }
    const phone = `+${String(contact.phone_number ?? "").replace(/^\+/, "")}`;
    if (!/^\+998\d{9}$/.test(phone)) {
      await telegramSend(chatId, "Нужен номер +998 / +998 nomeri kerek");
      return json({ ok: true });
    }
    const code = randomCode();
    await db
      .prepare(
        "UPDATE telegram_challenges SET phone = ?, code_hash = ? WHERE id = ?",
      )
      .bind(phone, await sha256(code), challenge.id)
      .run();
    await telegramSend(chatId, `Код StadionGo: ${code}`, {
      remove_keyboard: true,
    });
  }
  return json({ ok: true });
}

async function verifyTelegram(request: Request, db: D1Database): Promise<Response> {
  const payload = await body(request);
  const token = String(payload.session_token ?? "");
  const code = String(payload.code ?? "");
  const now = Math.floor(Date.now() / 1000);
  if (!/^[0-9]{6}$/.test(code) || !token) return json({ detail: "Invalid code" }, 400);

  const challenge = await db
    .prepare(
      `SELECT id, telegram_id, phone, code_hash, locale, expires_at, used_at, attempts
       FROM telegram_challenges WHERE public_token_hash = ?`,
    )
    .bind(await sha256(token))
    .first<{
      id: string;
      telegram_id: string | null;
      phone: string | null;
      code_hash: string | null;
      locale: string;
      expires_at: number;
      used_at: number | null;
      attempts: number;
    }>();
  if (!challenge || challenge.used_at || challenge.expires_at <= now) {
    return json({ detail: "Challenge expired" }, 400);
  }
  const attempts = challenge.attempts + 1;
  await db
    .prepare("UPDATE telegram_challenges SET attempts = ? WHERE id = ?")
    .bind(attempts, challenge.id)
    .run();
  if (attempts > 5) return json({ detail: "Too many attempts" }, 429);
  if (
    !challenge.telegram_id ||
    !challenge.phone ||
    !challenge.code_hash ||
    challenge.code_hash !== (await sha256(code))
  ) {
    return json({ detail: "Invalid code" }, 400);
  }

  const matches = await db
    .prepare("SELECT id FROM users WHERE telegram_id = ? OR phone = ?")
    .bind(challenge.telegram_id, challenge.phone)
    .all<{ id: string }>();
  const uniqueIds = [...new Set(matches.results.map((row) => row.id))];
  if (uniqueIds.length > 1) return json({ detail: "Account conflict" }, 409);
  const userId = uniqueIds[0] ?? crypto.randomUUID();
  const accessToken = randomToken(32);
  const statements = [];
  if (uniqueIds.length) {
    statements.push(
      db
        .prepare(
          "UPDATE users SET telegram_id = ?, phone = ?, preferred_locale = ? WHERE id = ?",
        )
        .bind(challenge.telegram_id, challenge.phone, challenge.locale, userId),
    );
  } else {
    statements.push(
      db
        .prepare(
          `INSERT INTO users
           (id, telegram_id, phone, preferred_locale, created_at)
           VALUES (?, ?, ?, ?, ?)`,
        )
        .bind(userId, challenge.telegram_id, challenge.phone, challenge.locale, now),
    );
  }
  statements.push(
    db
      .prepare("UPDATE telegram_challenges SET used_at = ? WHERE id = ?")
      .bind(now, challenge.id),
    db
      .prepare(
        "INSERT INTO sessions (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
      )
      .bind(await sha256(accessToken), userId, now + SESSION_SECONDS, now),
  );
  await db.batch(statements);
  return json({
    access_token: accessToken,
    token_type: "bearer",
    user: {
      id: userId,
      role: "customer",
      display_name: "Telegram user",
      phone: challenge.phone,
      preferred_locale: challenge.locale,
    },
  });
}

async function createHold(request: Request, db: D1Database): Promise<Response> {
  const user = await currentUser(request, db);
  if (!user) return json({ detail: "Not authenticated" }, 401);
  const payload = await body(request);
  const pitchId = String(payload.pitch_id ?? "");
  const date = String(payload.date ?? "");
  const hours = Array.isArray(payload.hours)
    ? payload.hours.map(Number).sort((a, b) => a - b)
    : [];
  const idempotencyKey = String(payload.idempotency_key ?? "");
  if (
    pitchId !== PITCH_ID ||
    !isDate(date) ||
    !hours.length ||
    !hours.every((hour) => [18, 19, 20, 21].includes(hour)) ||
    !isSequential(hours) ||
    !idempotencyKey
  ) {
    return json({ detail: "Invalid booking selection" }, 422);
  }

  const existing = await db
    .prepare(
      `SELECT id, pitch_id, booking_date, hours_json, gross_amount_uzs, expires_at, status
       FROM booking_holds WHERE user_id = ? AND idempotency_key = ?`,
    )
    .bind(user.id, idempotencyKey)
    .first<Record<string, unknown>>();
  if (existing) return json(existing);

  const now = Math.floor(Date.now() / 1000);
  const holdId = crypto.randomUUID();
  const expiresAt = now + HOLD_SECONDS;
  const starts = hours.map((hour) => slotStart(date, hour));
  const placeholders = starts.map(() => "?").join(", ");
  const gross = hours.reduce((sum, hour) => sum + priceForHour(hour), 0);
  const statements = [
    db
      .prepare(
        `DELETE FROM booking_slots
         WHERE pitch_id = ? AND starts_at IN (${placeholders})
           AND hold_id IN (
             SELECT id FROM booking_holds WHERE status = 'held' AND expires_at <= ?
           )`,
      )
      .bind(pitchId, ...starts, now),
    db
      .prepare(
        `INSERT INTO booking_holds
         (id, user_id, pitch_id, booking_date, hours_json, gross_amount_uzs,
          expires_at, status, idempotency_key, created_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, 'held', ?, ?)`,
      )
      .bind(
        holdId,
        user.id,
        pitchId,
        date,
        JSON.stringify(hours),
        gross,
        expiresAt,
        idempotencyKey,
        now,
      ),
    ...starts.map((startsAt) =>
      db
        .prepare(
          `INSERT INTO booking_slots
           (pitch_id, starts_at, hold_id, kind) VALUES (?, ?, ?, 'hold')`,
        )
        .bind(pitchId, startsAt, holdId),
    ),
  ];
  try {
    await db.batch(statements);
  } catch {
    return json({ detail: "Selected time is no longer available" }, 409);
  }
  return json({
    id: holdId,
    pitch_id: pitchId,
    booking_date: date,
    hours,
    gross_amount_uzs: gross,
    expires_at: new Date(expiresAt * 1000).toISOString(),
    status: "held",
  });
}

async function createCheckout(request: Request, db: D1Database): Promise<Response> {
  const user = await currentUser(request, db);
  if (!user) return json({ detail: "Not authenticated" }, 401);
  const payload = await body(request);
  const holdId = String(payload.hold_id ?? "");
  const provider = String(payload.provider ?? "");
  const idempotencyKey = String(payload.idempotency_key ?? "");
  if (provider !== "sandbox" || !holdId || !idempotencyKey) {
    return json({ detail: "Payment provider is unavailable" }, 422);
  }
  const existing = await db
    .prepare(
      "SELECT id FROM payments WHERE user_id = ? AND idempotency_key = ?",
    )
    .bind(user.id, idempotencyKey)
    .first<{ id: string }>();
  if (existing) {
    return json({
      id: existing.id,
      redirect_url: `${new URL(request.url).origin}/${user.preferred_locale}/payment/sandbox?payment=${existing.id}`,
    });
  }
  const now = Math.floor(Date.now() / 1000);
  const hold = await db
    .prepare(
      `SELECT id, gross_amount_uzs, expires_at, status
       FROM booking_holds WHERE id = ? AND user_id = ?`,
    )
    .bind(holdId, user.id)
    .first<{
      id: string;
      gross_amount_uzs: number;
      expires_at: number;
      status: string;
    }>();
  if (!hold || hold.status !== "held" || hold.expires_at <= now) {
    return json({ detail: "Booking hold expired" }, 409);
  }
  const paymentId = crypto.randomUUID();
  await db
    .prepare(
      `INSERT INTO payments
       (id, hold_id, user_id, provider, status, gross_amount_uzs,
        idempotency_key, created_at)
       VALUES (?, ?, ?, 'sandbox', 'pending', ?, ?, ?)`,
    )
    .bind(paymentId, holdId, user.id, hold.gross_amount_uzs, idempotencyKey, now)
    .run();
  return json({
    id: paymentId,
    redirect_url: `${new URL(request.url).origin}/${user.preferred_locale}/payment/sandbox?payment=${paymentId}`,
  });
}

async function completeSandbox(paymentId: string, db: D1Database): Promise<Response> {
  const now = Math.floor(Date.now() / 1000);
  const payment = await db
    .prepare(
      `SELECT p.id, p.status AS payment_status, p.gross_amount_uzs,
              h.id AS hold_id, h.user_id, h.pitch_id, h.booking_date,
              h.hours_json, h.expires_at, h.status AS hold_status
       FROM payments p JOIN booking_holds h ON h.id = p.hold_id
       WHERE p.id = ? AND p.provider = 'sandbox'`,
    )
    .bind(paymentId)
    .first<{
      id: string;
      payment_status: string;
      gross_amount_uzs: number;
      hold_id: string;
      user_id: string;
      pitch_id: string;
      booking_date: string;
      hours_json: string;
      expires_at: number;
      hold_status: string;
    }>();
  if (!payment) return json({ detail: "Payment not found" }, 404);
  if (payment.payment_status === "paid") return json({ status: "paid" });
  if (payment.hold_status !== "held" || payment.expires_at <= now) {
    return json({ detail: "Booking hold expired" }, 409);
  }
  const hours = JSON.parse(payment.hours_json) as number[];
  const bookingId = crypto.randomUUID();
  const publicCode = `SG${String(
    crypto.getRandomValues(new Uint32Array(1))[0] % 100000000,
  ).padStart(8, "0")}`;
  const platformFeePercent = 10;
  const platformFee = Math.round(
    (payment.gross_amount_uzs * platformFeePercent) / 100,
  );
  const startsAt = slotStart(payment.booking_date, hours[0]);
  const endsAt = slotStart(payment.booking_date, hours[hours.length - 1] + 1);
  await db.batch([
    db
      .prepare("UPDATE payments SET status = 'paid', completed_at = ? WHERE id = ?")
      .bind(now, payment.id),
    db
      .prepare("UPDATE booking_holds SET status = 'paid' WHERE id = ?")
      .bind(payment.hold_id),
    db
      .prepare(
        `INSERT INTO bookings
         (id, user_id, pitch_id, starts_at, ends_at, gross_amount_uzs,
          platform_fee_percent, platform_fee_uzs, provider_fee_uzs,
          owner_net_uzs, provider_fee_payer, status, public_code,
          payment_id, created_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 'owner', 'paid', ?, ?, ?)`,
      )
      .bind(
        bookingId,
        payment.user_id,
        payment.pitch_id,
        startsAt,
        endsAt,
        payment.gross_amount_uzs,
        platformFeePercent,
        platformFee,
        payment.gross_amount_uzs - platformFee,
        publicCode,
        payment.id,
        now,
      ),
    db
      .prepare(
        `UPDATE booking_slots
         SET booking_id = ?, hold_id = NULL, kind = 'booking'
         WHERE hold_id = ?`,
      )
      .bind(bookingId, payment.hold_id),
  ]);
  return json({ status: "paid", booking_id: bookingId });
}

async function listBookings(request: Request, db: D1Database): Promise<Response> {
  const user = await currentUser(request, db);
  if (!user) return json({ detail: "Not authenticated" }, 401);
  const rows = await db
    .prepare(
      `SELECT id, status, public_code, starts_at, ends_at, gross_amount_uzs
       FROM bookings WHERE user_id = ? ORDER BY starts_at DESC`,
    )
    .bind(user.id)
    .all<{
      id: string;
      status: string;
      public_code: string;
      starts_at: string;
      ends_at: string;
      gross_amount_uzs: number;
    }>();
  return json(
    rows.results.map((booking) => ({
      ...booking,
      pitch: { name_ru: "Основное поле", name_kaa: "Tiykarǵı maydan" },
    })),
  );
}

async function handle(request: Request, context: RouteContext): Promise<Response> {
  const db = getRuntimeEnv().DB;
  if (!db) return json({ detail: "Database is unavailable" }, 503);
  const path = `/${(await context.params).path.join("/")}`;
  const url = new URL(request.url);

  if (request.method === "GET" && path === "/health") return json({ status: "ok" });
  if (request.method === "GET" && path === "/public/config") {
    return json({ locales: ["ru", "kaa"], payment_providers: ["sandbox"] });
  }
  if (request.method === "GET" && path === "/public/venues") return json([venue]);
  if (request.method === "GET" && path === "/public/venues/aral-arena") {
    return json(venue);
  }
  const availability = path.match(/^\/public\/pitches\/([^/]+)\/availability$/);
  if (request.method === "GET" && availability) {
    return publicAvailability(db, availability[1], url.searchParams.get("date") ?? "");
  }
  if (request.method === "POST" && path === "/auth/telegram/session") {
    return createTelegramSession(request, db);
  }
  if (request.method === "POST" && path === "/auth/telegram/webhook") {
    return telegramWebhook(request, db);
  }
  if (request.method === "POST" && path === "/auth/telegram/verify") {
    return verifyTelegram(request, db);
  }
  if (request.method === "POST" && path === "/client/holds") {
    return createHold(request, db);
  }
  if (request.method === "POST" && path === "/client/payments/checkout") {
    return createCheckout(request, db);
  }
  if (request.method === "GET" && path === "/client/bookings") {
    return listBookings(request, db);
  }
  const sandbox = path.match(/^\/payments\/sandbox\/([^/]+)\/complete$/);
  if (request.method === "POST" && sandbox) {
    return completeSandbox(sandbox[1], db);
  }
  return json({ detail: "Not found" }, 404);
}

export function GET(request: Request, context: RouteContext) {
  return handle(request, context);
}

export function POST(request: Request, context: RouteContext) {
  return handle(request, context);
}
