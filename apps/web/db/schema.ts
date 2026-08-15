import {
  index,
  integer,
  primaryKey,
  sqliteTable,
  text,
  uniqueIndex,
} from "drizzle-orm/sqlite-core";

export const users = sqliteTable(
  "users",
  {
    id: text("id").primaryKey(),
    telegramId: text("telegram_id").notNull(),
    phone: text("phone").notNull(),
    preferredLocale: text("preferred_locale").notNull().default("kaa"),
    createdAt: integer("created_at").notNull(),
  },
  (table) => [
    uniqueIndex("idx_users_telegram_id").on(table.telegramId),
    uniqueIndex("idx_users_phone").on(table.phone),
  ],
);

export const telegramChallenges = sqliteTable(
  "telegram_challenges",
  {
    id: text("id").primaryKey(),
    publicTokenHash: text("public_token_hash").notNull(),
    telegramId: text("telegram_id"),
    phone: text("phone"),
    codeHash: text("code_hash"),
    locale: text("locale").notNull().default("kaa"),
    expiresAt: integer("expires_at").notNull(),
    usedAt: integer("used_at"),
    attempts: integer("attempts").notNull().default(0),
  },
  (table) => [
    uniqueIndex("idx_telegram_challenges_token").on(table.publicTokenHash),
    index("idx_telegram_challenges_chat_expiry").on(table.telegramId, table.expiresAt),
  ],
);

export const sessions = sqliteTable(
  "sessions",
  {
    tokenHash: text("token_hash").primaryKey(),
    userId: text("user_id")
      .notNull()
      .references(() => users.id, { onDelete: "cascade" }),
    expiresAt: integer("expires_at").notNull(),
    createdAt: integer("created_at").notNull(),
  },
  (table) => [index("idx_sessions_user_id").on(table.userId)],
);

export const bookingHolds = sqliteTable(
  "booking_holds",
  {
    id: text("id").primaryKey(),
    userId: text("user_id")
      .notNull()
      .references(() => users.id, { onDelete: "cascade" }),
    pitchId: text("pitch_id").notNull(),
    bookingDate: text("booking_date").notNull(),
    hoursJson: text("hours_json").notNull(),
    grossAmountUzs: integer("gross_amount_uzs").notNull(),
    expiresAt: integer("expires_at").notNull(),
    status: text("status").notNull().default("held"),
    idempotencyKey: text("idempotency_key").notNull(),
    createdAt: integer("created_at").notNull(),
  },
  (table) => [
    uniqueIndex("idx_booking_holds_user_idempotency").on(
      table.userId,
      table.idempotencyKey,
    ),
    index("idx_booking_holds_expiry_status").on(table.expiresAt, table.status),
  ],
);

export const bookingSlots = sqliteTable(
  "booking_slots",
  {
    pitchId: text("pitch_id").notNull(),
    startsAt: text("starts_at").notNull(),
    holdId: text("hold_id").references(() => bookingHolds.id, { onDelete: "cascade" }),
    bookingId: text("booking_id"),
    kind: text("kind").notNull(),
  },
  (table) => [primaryKey({ columns: [table.pitchId, table.startsAt] })],
);

export const payments = sqliteTable(
  "payments",
  {
    id: text("id").primaryKey(),
    holdId: text("hold_id")
      .notNull()
      .references(() => bookingHolds.id),
    userId: text("user_id")
      .notNull()
      .references(() => users.id),
    provider: text("provider").notNull(),
    status: text("status").notNull().default("pending"),
    grossAmountUzs: integer("gross_amount_uzs").notNull(),
    idempotencyKey: text("idempotency_key").notNull(),
    createdAt: integer("created_at").notNull(),
    completedAt: integer("completed_at"),
  },
  (table) => [
    uniqueIndex("idx_payments_hold_id").on(table.holdId),
    uniqueIndex("idx_payments_user_idempotency").on(table.userId, table.idempotencyKey),
  ],
);

export const bookings = sqliteTable(
  "bookings",
  {
    id: text("id").primaryKey(),
    userId: text("user_id")
      .notNull()
      .references(() => users.id),
    pitchId: text("pitch_id").notNull(),
    startsAt: text("starts_at").notNull(),
    endsAt: text("ends_at").notNull(),
    grossAmountUzs: integer("gross_amount_uzs").notNull(),
    platformFeePercent: integer("platform_fee_percent").notNull(),
    platformFeeUzs: integer("platform_fee_uzs").notNull(),
    providerFeeUzs: integer("provider_fee_uzs").notNull().default(0),
    ownerNetUzs: integer("owner_net_uzs").notNull(),
    providerFeePayer: text("provider_fee_payer").notNull().default("owner"),
    status: text("status").notNull().default("paid"),
    publicCode: text("public_code").notNull(),
    paymentId: text("payment_id")
      .notNull()
      .references(() => payments.id),
    createdAt: integer("created_at").notNull(),
  },
  (table) => [
    uniqueIndex("idx_bookings_public_code").on(table.publicCode),
    index("idx_bookings_user_starts_at").on(table.userId, table.startsAt),
  ],
);
