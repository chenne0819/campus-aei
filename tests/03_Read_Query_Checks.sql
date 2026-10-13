-- Read-only validation examples. Expected outputs: Q1 batch40 available5; Q2 used2 remaining0; Q5 batch42 unaccounted1.

-- Q1
WITH allocated AS (
  SELECT batch_id, SUM(quantity) AS portions
  FROM reservation WHERE status IN ('CONFIRMED','COLLECTED')
  GROUP BY batch_id
)
SELECT b.batch_id, b.title, s.source_kind, s.title AS source_title,
       p.name AS provider, l.building_name, l.room_or_spot,
       b.unit_price, b.pickup_start, b.pickup_end,
       b.total_portions - COALESCE(a.portions,0) AS available_portions
FROM food_batch b
JOIN food_source s ON s.source_id=b.source_id
JOIN provider p ON p.provider_id=s.provider_id
JOIN pickup_location l ON l.location_id=b.location_id
LEFT JOIN allocated a ON a.batch_id=b.batch_id
WHERE b.status='OPEN' AND b.published_at <= TIMESTAMPTZ '2026-10-07 18:30+11'
  AND TIMESTAMPTZ '2026-10-07 18:30+11' < b.pickup_end
  AND b.total_portions > COALESCE(a.portions,0)
ORDER BY b.pickup_end, b.batch_id;

-- Q2
SELECT COALESCE(SUM(r.quantity),0) AS used_portions,
       GREATEST(0, 2 - COALESCE(SUM(r.quantity),0)) AS remaining_portions
FROM reservation r JOIN food_batch b ON b.batch_id=r.batch_id
WHERE r.user_id=1
  AND (b.pickup_start AT TIME ZONE 'Australia/Sydney')::date=DATE '2026-10-07'
  AND r.status IN ('CONFIRMED','COLLECTED','NO_SHOW');

-- Q5
WITH collected AS (
  SELECT r.batch_id,SUM(r.quantity) AS portions
  FROM reservation r JOIN pickup_record k USING(reservation_id)
  WHERE r.status='COLLECTED' GROUP BY r.batch_id
), disposed AS (
  SELECT batch_id,SUM(quantity) AS portions,
    SUM(CASE WHEN method='UNKNOWN' THEN quantity ELSE 0 END) AS unknown_portions
  FROM batch_disposition GROUP BY batch_id
)
SELECT b.batch_id,b.title,b.total_portions,
       COALESCE(c.portions,0) AS collected_portions,
       COALESCE(d.portions,0) AS disposition_portions,
       COALESCE(d.unknown_portions,0) AS recorded_unknown_portions,
       b.total_portions-COALESCE(c.portions,0)-COALESCE(d.portions,0) AS unaccounted_portions
FROM food_batch b
LEFT JOIN collected c ON c.batch_id=b.batch_id
LEFT JOIN disposed d ON d.batch_id=b.batch_id
WHERE b.status IN ('CLOSED','WITHDRAWN')
  AND b.total_portions-COALESCE(c.portions,0)-COALESCE(d.portions,0)>0
ORDER BY unaccounted_portions DESC,b.batch_id;
