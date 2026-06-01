CREATE TABLE IF NOT EXISTS audio_trans.sellers (
    seller_id text PRIMARY KEY,
    seller_display_name text NOT NULL,
    seller_gender text NOT NULL DEFAULT 'unknown',
    created_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO audio_trans.sellers (
    seller_id,
    seller_display_name,
    seller_gender
)
VALUES (
    'seller_001',
    'Продавец 001',
    'female'
)
ON CONFLICT (seller_id)
DO UPDATE SET
    seller_display_name = EXCLUDED.seller_display_name,
    seller_gender = EXCLUDED.seller_gender;
