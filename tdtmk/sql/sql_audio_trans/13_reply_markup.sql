ALTER TABLE audio_trans.telegram_outbox
ADD COLUMN IF NOT EXISTS reply_markup jsonb;
