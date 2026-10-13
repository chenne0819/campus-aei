-- Entirely synthetic campus example. No real provider inventory or payments.
-- Administrator-only initial seed, relative to installation time.
INSERT INTO user_account(user_id,email,display_name,can_claim,account_status) VALUES
 (1,'alex@example.test','Alex Student',true,'ACTIVE'),
 (2,'sam@example.test','Sam Student',true,'ACTIVE'),
 (3,'lee@example.test','Lee Student',true,'ACTIVE'),
 (4,'robin@example.test','Robin Student',true,'ACTIVE'),
 (10,'cafe.staff@example.test','Demo Cafe Member',true,'ACTIVE'),
 (11,'event.staff@example.test','Demo Event Member',true,'ACTIVE'),
 (12,'unit.staff@example.test','Demo Unit Member',true,'ACTIVE'),
 (13,'suspended@example.test','Suspended Example',true,'SUSPENDED');
INSERT INTO provider VALUES
 (1,'Demo Campus Cafe','FOOD_BUSINESS'),
 (2,'Demo Student Society','STUDENT_ORGANISATION'),
 (3,'Demo University Unit','UNIVERSITY_UNIT');
INSERT INTO provider_membership VALUES (1,10,'MANAGER'),(2,11,'STAFF'),(3,12,'STAFF');
INSERT INTO pickup_location VALUES
 (1,'Demo Student Centre','Ground floor desk','Use the main entrance and ask the provider member'),
 (2,'Demo Learning Building','Event foyer','Collect at the signed catering desk');
INSERT INTO food_source VALUES
 (1,1,'OUTLET','Demo Cafe Counter',NULL,NULL),
 (2,2,'EVENT','Demo Society Workshop',now()-interval '2 hours',now()-interval '15 minutes'),
 (3,3,'EVENT','Demo Unit Seminar',now()-interval '2 days 3 hours',now()-interval '2 days 1 hour'),
 (4,1,'OUTLET','Demo Cafe Bakery Counter',NULL,NULL);
INSERT INTO food_batch(batch_id,source_id,location_id,title,total_portions,unit_price,reference_price,
 published_at,pickup_start,pickup_end,safe_until,handling_notes,status) VALUES
 (1,1,1,'Demo discounted lunch',6,4.50,12.00,now()-interval '20 minutes',now()-interval '10 minutes',now()+interval '3 hours',now()+interval '4 hours','Synthetic demo. Ask staff for ingredients and storage information.','OPEN'),
 (2,2,2,'Demo free workshop meals',5,0,NULL,now()-interval '20 minutes',now()-interval '10 minutes',now()+interval '3 hours',now()+interval '4 hours','Synthetic demo. Provider checks suitability before release.','OPEN'),
 (3,4,1,'Demo bakery portions',4,2.00,6.00,now()-interval '20 minutes',now()-interval '10 minutes',now()+interval '3 hours',now()+interval '4 hours','Synthetic demo. Ingredient information available at collection.','OPEN'),
 (4,2,2,'Demo expired workshop batch',5,0,NULL,now()-interval '3 hours',now()-interval '2 hours',now()-interval '1 minute',now()+interval '1 hour','Synthetic expired fixture for explicit close and NO_SHOW.','OPEN'),
 (5,3,2,'Demo completed seminar',10,0,NULL,now()-interval '2 days 2 hours',now()-interval '2 days 1 hour',now()-interval '2 days',now()-interval '2 days','Synthetic historical fixture.','CLOSED'),
 (6,1,1,'Demo previous cafe lunch',8,4.50,12.00,now()-interval '1 day 2 hours',now()-interval '1 day 1 hour',now()-interval '1 day',now()-interval '1 day','Synthetic historical fixture.','CLOSED'),
 (7,2,2,'Demo cancelled catering',4,0,NULL,now()-interval '2 days 2 hours',now()-interval '2 days 1 hour',now()-interval '2 days',now()-interval '2 days','Synthetic withdrawn fixture.','WITHDRAWN'),
 (8,4,1,'Demo single remaining portion',1,0,NULL,now()-interval '20 minutes',now()-interval '10 minutes',now()+interval '3 hours',now()+interval '4 hours','Synthetic stock-limit example.','OPEN');
INSERT INTO reservation(reservation_id,user_id,batch_id,quantity,created_at,status) VALUES
 (1,3,4,1,now()-interval '2 hours','CONFIRMED'),
 (2,1,5,2,now()-interval '2 days 1 hour','COLLECTED'),
 (3,2,5,1,now()-interval '2 days 1 hour','NO_SHOW'),
 (4,2,6,2,now()-interval '1 day 1 hour','COLLECTED'),
 (5,4,7,1,now()-interval '2 days 1 hour','CANCELLED');
INSERT INTO pickup_record VALUES (2,12,now()-interval '2 days 30 minutes'),(4,10,now()-interval '1 day 30 minutes');
INSERT INTO payment_record(payment_id,reservation_id,amount_paid,payment_method,paid_at,recorded_by)
 VALUES (1,4,9.00,'CARD',now()-interval '1 day 30 minutes',10);
INSERT INTO batch_disposition(disposition_id,batch_id,quantity,method,recorded_at,recorded_by) VALUES
 (1,5,4,'DONATED_OTHER',now()-interval '2 days',12),
 (2,5,1,'UNKNOWN',now()-interval '2 days',12),
 (3,6,3,'COMPOSTED',now()-interval '1 day',10),
 (4,7,4,'DONATED_OTHER',now()-interval '2 days',11);
DO $$ DECLARE t text; k text; BEGIN
 FOR t,k IN SELECT * FROM (VALUES ('user_account','user_id'),('provider','provider_id'),
 ('pickup_location','location_id'),('food_source','source_id'),('food_batch','batch_id'),
 ('reservation','reservation_id'),('payment_record','payment_id'),('batch_disposition','disposition_id')) x(t,k)
 LOOP EXECUTE format('SELECT setval(pg_get_serial_sequence(%L,%L),max(%I),true) FROM %I',t,k,k,t); END LOOP;
END $$;
