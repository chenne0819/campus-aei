-- Synthetic administrator fixture for run_workflow_checks.py only.

INSERT INTO user_account(user_id,email,display_name,can_claim,account_status) VALUES
 (1,'audit1@example.test','Claimant 1',true,'ACTIVE'),
 (2,'audit2@example.test','Claimant 2',true,'ACTIVE'),
 (10,'audit10@example.test','Authorised staff',true,'ACTIVE'),
 (11,'audit11@example.test','Other provider staff',true,'ACTIVE'),
 (12,'audit12@example.test','Suspended claimant',true,'SUSPENDED'),
 (13,'audit13@example.test','Ineligible claimant',false,'ACTIVE'),
 (14,'audit14@example.test','Claimant 14',true,'ACTIVE'),
 (15,'audit15@example.test','Claimant 15',true,'ACTIVE'),
 (16,'audit16@example.test','Claimant 16',true,'ACTIVE');
INSERT INTO provider VALUES (1,'Audit event society','STUDENT_ORGANISATION'),(2,'Audit cafe','FOOD_BUSINESS');
INSERT INTO provider_membership VALUES (1,10,'STAFF'),(2,10,'STAFF'),(2,11,'STAFF');
INSERT INTO pickup_location VALUES (1,'Audit building','Audit desk','Synthetic only');
INSERT INTO food_source VALUES
 (1,1,'EVENT','Audit event',now()-interval '4 hours',now()-interval '2 hours'),
 (2,2,'OUTLET','Audit cafe',NULL,NULL);
INSERT INTO food_batch(batch_id,source_id,location_id,title,total_portions,unit_price,reference_price,
 published_at,pickup_start,pickup_end,safe_until,handling_notes,status)
SELECT x,CASE WHEN x=2 THEN 2 ELSE 1 END,1,'Audit batch '||x,
 CASE WHEN x=8 THEN 1 ELSE 4 END,CASE WHEN x=2 THEN 4 ELSE 0 END,
 CASE WHEN x=2 THEN 10 ELSE NULL END,
 CASE WHEN x=3 THEN now()-interval '3 hours' WHEN x=6 THEN now()+interval '1 hour' ELSE now()-interval '1 hour' END,
 CASE WHEN x=3 THEN now()-interval '2 hours' WHEN x=6 THEN now()+interval '2 hours' WHEN x=7 THEN now()+interval '30 minutes' ELSE now()-interval '30 minutes' END,
 CASE WHEN x=3 THEN now()-interval '1 hour' WHEN x=6 THEN now()+interval '3 hours' WHEN x=7 THEN now()+interval '1 hour' ELSE now()+interval '30 minutes' END,
 CASE WHEN x=3 THEN now()-interval '1 hour' WHEN x=6 THEN now()+interval '4 hours' WHEN x=7 THEN now()+interval '2 hours' ELSE now()+interval '1 hour' END,
 'Synthetic handling',CASE WHEN x=4 THEN 'WITHDRAWN' WHEN x=5 THEN 'CLOSED' ELSE 'OPEN' END
FROM generate_series(1,8) x;
INSERT INTO reservation(reservation_id,user_id,batch_id,quantity,status) VALUES
 (1,1,1,1,'CONFIRMED'),(2,2,2,1,'CONFIRMED'),(3,14,8,1,'CONFIRMED'),
 (4,15,3,1,'CONFIRMED'),(5,15,7,1,'CONFIRMED'),(6,16,5,2,'COLLECTED');
INSERT INTO pickup_record(reservation_id,confirmed_by,collected_at) VALUES (6,10,now()-interval '10 minutes');

INSERT INTO user_account(user_id,email,display_name) VALUES(17,'audit17@example.test','Second authorised staff');
INSERT INTO provider_membership VALUES(1,17,'STAFF');
SELECT setval(pg_get_serial_sequence('user_account','user_id'),COALESCE((SELECT max(user_id) FROM user_account),1),EXISTS(SELECT 1 FROM user_account));
SELECT setval(pg_get_serial_sequence('provider','provider_id'),COALESCE((SELECT max(provider_id) FROM provider),1),EXISTS(SELECT 1 FROM provider));
SELECT setval(pg_get_serial_sequence('pickup_location','location_id'),COALESCE((SELECT max(location_id) FROM pickup_location),1),EXISTS(SELECT 1 FROM pickup_location));
SELECT setval(pg_get_serial_sequence('food_source','source_id'),COALESCE((SELECT max(source_id) FROM food_source),1),EXISTS(SELECT 1 FROM food_source));
SELECT setval(pg_get_serial_sequence('food_batch','batch_id'),COALESCE((SELECT max(batch_id) FROM food_batch),1),EXISTS(SELECT 1 FROM food_batch));
SELECT setval(pg_get_serial_sequence('reservation','reservation_id'),COALESCE((SELECT max(reservation_id) FROM reservation),1),EXISTS(SELECT 1 FROM reservation));
SELECT setval(pg_get_serial_sequence('payment_record','payment_id'),COALESCE((SELECT max(payment_id) FROM payment_record),1),EXISTS(SELECT 1 FROM payment_record));
SELECT setval(pg_get_serial_sequence('batch_disposition','disposition_id'),COALESCE((SELECT max(disposition_id) FROM batch_disposition),1),EXISTS(SELECT 1 FROM batch_disposition));
