-- Negative checks must reject each invalid write. A mismatch raises an error.
BEGIN;
SELECT setval(pg_get_serial_sequence('user_account','user_id'),8,true);
SELECT setval(pg_get_serial_sequence('provider','provider_id'),11,true);
SELECT setval(pg_get_serial_sequence('pickup_location','location_id'),20,true);
SELECT setval(pg_get_serial_sequence('food_source','source_id'),32,true);
SELECT setval(pg_get_serial_sequence('food_batch','batch_id'),43,true);
SELECT setval(pg_get_serial_sequence('reservation','reservation_id'),57,true);
SELECT setval(pg_get_serial_sequence('payment_record','payment_id'),71,true);
SELECT setval(pg_get_serial_sequence('batch_disposition','disposition_id'),61,true);
-- lowercase email
DO $test$ BEGIN BEGIN INSERT INTO user_account(email,display_name) VALUES ('CAPS@example.test','Invalid'); RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN check_violation THEN NULL; END; END $test$;
-- unique email
DO $test$ BEGIN BEGIN INSERT INTO user_account(email,display_name) VALUES ('user1@example.test','Invalid'); RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN unique_violation THEN NULL; END; END $test$;
-- membership composite key
DO $test$ BEGIN BEGIN INSERT INTO provider_membership VALUES (10,3,'STAFF'); RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN unique_violation THEN NULL; END; END $test$;
-- membership FK
DO $test$ BEGIN BEGIN INSERT INTO provider_membership VALUES (999,3,'STAFF'); RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN foreign_key_violation THEN NULL; END; END $test$;
-- event timestamps required
DO $test$ BEGIN BEGIN INSERT INTO food_source(provider_id,source_kind,title) VALUES (11,'EVENT','Invalid'); RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN check_violation THEN NULL; END; END $test$;
-- outlet timestamps absent
DO $test$ BEGIN BEGIN UPDATE food_source SET event_start=now() WHERE source_id=30; RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN check_violation THEN NULL; END; END $test$;
-- event chronology
DO $test$ BEGIN BEGIN UPDATE food_source SET event_end=event_start WHERE source_id=31; RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN check_violation THEN NULL; END; END $test$;
-- positive batch portions
DO $test$ BEGIN BEGIN UPDATE food_batch SET total_portions=0 WHERE batch_id=40; RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN check_violation THEN NULL; END; END $test$;
-- discount below reference
DO $test$ BEGIN BEGIN UPDATE food_batch SET unit_price=10 WHERE batch_id=41; RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN check_violation THEN NULL; END; END $test$;
-- paid reference required
DO $test$ BEGIN BEGIN UPDATE food_batch SET reference_price=NULL WHERE batch_id=41; RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN check_violation THEN NULL; END; END $test$;
-- valid batch window
DO $test$ BEGIN BEGIN UPDATE food_batch SET pickup_end=pickup_start WHERE batch_id=40; RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN check_violation THEN NULL; END; END $test$;
-- safe cutoff
DO $test$ BEGIN BEGIN UPDATE food_batch SET safe_until=pickup_start WHERE batch_id=40; RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN check_violation THEN NULL; END; END $test$;
-- positive booking quantity
DO $test$ BEGIN BEGIN INSERT INTO reservation(user_id,batch_id,quantity) VALUES (3,40,0); RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN check_violation THEN NULL; END; END $test$;
-- unique claimant batch
DO $test$ BEGIN BEGIN INSERT INTO reservation(user_id,batch_id,quantity) VALUES (1,40,1); RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN unique_violation THEN NULL; END; END $test$;
-- booking FK
DO $test$ BEGIN BEGIN INSERT INTO reservation(user_id,batch_id,quantity) VALUES (3,999,1); RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN foreign_key_violation THEN NULL; END; END $test$;
-- reservation state domain
DO $test$ BEGIN BEGIN UPDATE reservation SET status='INVALID' WHERE reservation_id=50; RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN check_violation THEN NULL; END; END $test$;
-- one pickup
DO $test$ BEGIN BEGIN INSERT INTO pickup_record(reservation_id,confirmed_by) VALUES (52,3); RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN unique_violation THEN NULL; END; END $test$;
-- one payment
DO $test$ BEGIN BEGIN INSERT INTO payment_record(reservation_id,amount_paid,payment_method,recorded_by) VALUES (52,8,'CASH',3); RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN unique_violation THEN NULL; END; END $test$;
-- positive payment
DO $test$ BEGIN BEGIN UPDATE payment_record SET amount_paid=0 WHERE payment_id=70; RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN check_violation THEN NULL; END; END $test$;
-- positive disposition
DO $test$ BEGIN BEGIN UPDATE batch_disposition SET quantity=0 WHERE disposition_id=60; RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN check_violation THEN NULL; END; END $test$;
-- disposition domain
DO $test$ BEGIN BEGIN UPDATE batch_disposition SET method='INVALID' WHERE disposition_id=60; RAISE EXCEPTION 'Constraint failed to reject invalid data'; EXCEPTION WHEN check_violation THEN NULL; END; END $test$;
COMMIT;
