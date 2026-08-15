CREATE TABLE `booking_holds` (
	`id` text PRIMARY KEY NOT NULL,
	`user_id` text NOT NULL,
	`pitch_id` text NOT NULL,
	`booking_date` text NOT NULL,
	`hours_json` text NOT NULL,
	`gross_amount_uzs` integer NOT NULL,
	`expires_at` integer NOT NULL,
	`status` text DEFAULT 'held' NOT NULL,
	`idempotency_key` text NOT NULL,
	`created_at` integer NOT NULL,
	FOREIGN KEY (`user_id`) REFERENCES `users`(`id`) ON UPDATE no action ON DELETE cascade
);
--> statement-breakpoint
CREATE UNIQUE INDEX `idx_booking_holds_user_idempotency` ON `booking_holds` (`user_id`,`idempotency_key`);--> statement-breakpoint
CREATE INDEX `idx_booking_holds_expiry_status` ON `booking_holds` (`expires_at`,`status`);--> statement-breakpoint
CREATE TABLE `booking_slots` (
	`pitch_id` text NOT NULL,
	`starts_at` text NOT NULL,
	`hold_id` text,
	`booking_id` text,
	`kind` text NOT NULL,
	PRIMARY KEY(`pitch_id`, `starts_at`),
	FOREIGN KEY (`hold_id`) REFERENCES `booking_holds`(`id`) ON UPDATE no action ON DELETE cascade
);
--> statement-breakpoint
CREATE TABLE `bookings` (
	`id` text PRIMARY KEY NOT NULL,
	`user_id` text NOT NULL,
	`pitch_id` text NOT NULL,
	`starts_at` text NOT NULL,
	`ends_at` text NOT NULL,
	`gross_amount_uzs` integer NOT NULL,
	`platform_fee_percent` integer NOT NULL,
	`platform_fee_uzs` integer NOT NULL,
	`provider_fee_uzs` integer DEFAULT 0 NOT NULL,
	`owner_net_uzs` integer NOT NULL,
	`provider_fee_payer` text DEFAULT 'owner' NOT NULL,
	`status` text DEFAULT 'paid' NOT NULL,
	`public_code` text NOT NULL,
	`payment_id` text NOT NULL,
	`created_at` integer NOT NULL,
	FOREIGN KEY (`user_id`) REFERENCES `users`(`id`) ON UPDATE no action ON DELETE no action,
	FOREIGN KEY (`payment_id`) REFERENCES `payments`(`id`) ON UPDATE no action ON DELETE no action
);
--> statement-breakpoint
CREATE UNIQUE INDEX `idx_bookings_public_code` ON `bookings` (`public_code`);--> statement-breakpoint
CREATE INDEX `idx_bookings_user_starts_at` ON `bookings` (`user_id`,`starts_at`);--> statement-breakpoint
CREATE TABLE `payments` (
	`id` text PRIMARY KEY NOT NULL,
	`hold_id` text NOT NULL,
	`user_id` text NOT NULL,
	`provider` text NOT NULL,
	`status` text DEFAULT 'pending' NOT NULL,
	`gross_amount_uzs` integer NOT NULL,
	`idempotency_key` text NOT NULL,
	`created_at` integer NOT NULL,
	`completed_at` integer,
	FOREIGN KEY (`hold_id`) REFERENCES `booking_holds`(`id`) ON UPDATE no action ON DELETE no action,
	FOREIGN KEY (`user_id`) REFERENCES `users`(`id`) ON UPDATE no action ON DELETE no action
);
--> statement-breakpoint
CREATE UNIQUE INDEX `idx_payments_hold_id` ON `payments` (`hold_id`);--> statement-breakpoint
CREATE UNIQUE INDEX `idx_payments_user_idempotency` ON `payments` (`user_id`,`idempotency_key`);--> statement-breakpoint
CREATE TABLE `sessions` (
	`token_hash` text PRIMARY KEY NOT NULL,
	`user_id` text NOT NULL,
	`expires_at` integer NOT NULL,
	`created_at` integer NOT NULL,
	FOREIGN KEY (`user_id`) REFERENCES `users`(`id`) ON UPDATE no action ON DELETE cascade
);
--> statement-breakpoint
CREATE INDEX `idx_sessions_user_id` ON `sessions` (`user_id`);--> statement-breakpoint
CREATE TABLE `telegram_challenges` (
	`id` text PRIMARY KEY NOT NULL,
	`public_token_hash` text NOT NULL,
	`telegram_id` text,
	`phone` text,
	`code_hash` text,
	`locale` text DEFAULT 'kaa' NOT NULL,
	`expires_at` integer NOT NULL,
	`used_at` integer,
	`attempts` integer DEFAULT 0 NOT NULL
);
--> statement-breakpoint
CREATE UNIQUE INDEX `idx_telegram_challenges_token` ON `telegram_challenges` (`public_token_hash`);--> statement-breakpoint
CREATE INDEX `idx_telegram_challenges_chat_expiry` ON `telegram_challenges` (`telegram_id`,`expires_at`);--> statement-breakpoint
CREATE TABLE `users` (
	`id` text PRIMARY KEY NOT NULL,
	`telegram_id` text NOT NULL,
	`phone` text NOT NULL,
	`preferred_locale` text DEFAULT 'kaa' NOT NULL,
	`created_at` integer NOT NULL
);
--> statement-breakpoint
CREATE UNIQUE INDEX `idx_users_telegram_id` ON `users` (`telegram_id`);--> statement-breakpoint
CREATE UNIQUE INDEX `idx_users_phone` ON `users` (`phone`);--> statement-breakpoint
PRAGMA optimize;
