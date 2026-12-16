-- Add composite index for the slow query on accommodation_blocked_dates
-- Query: WHERE reason = $1 AND created_at < $2::timestamptz AND id > $3 ORDER BY id ASC LIMIT $4
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_accommodation_blocked_dates_reason_created_id 
ON accommodation_blocked_dates (reason, created_at, id);