-- Synthetic validation records only. Run after the DDL in a fresh database.
BEGIN;

INSERT INTO user_account(user_id,email,display_name) SELECT x,'user'||x||'@example.test','Synthetic User '||x FROM generate_series(1,8) x;
INSERT INTO provider VALUES (10,'Synthetic Cafe','FOOD_BUSINESS'),(11,'Synthetic Event Society','STUDENT_ORGANISATION');
INSERT INTO provider_membership VALUES (10,3,'MANAGER'),(11,3,'STAFF');
INSERT INTO pickup_location VALUES (20,'Demo Building','Demo Desk','Synthetic location');
INSERT INTO food_source VALUES
 (30,10,'OUTLET','Synthetic Outlet',NULL,NULL),
 (31,11,'EVENT','Synthetic Event','2026-10-07 12:00+11','2026-10-07 17:00+11'),
 (32,11,'EVENT','Synthetic Previous Event','2026-10-06 12:00+11','2026-10-06 17:00+11');
INSERT INTO food_batch VALUES
 (40,31,20,'Free event meals',8,0,NULL,'2026-10-07 17:00+11','2026-10-07 18:00+11','2026-10-07 20:00+11','2026-10-07 20:00+11','Synthetic safe handling','OPEN'),
 (41,30,20,'Discounted outlet meals',4,4,10,'2026-10-07 17:00+11','2026-10-07 18:00+11','2026-10-07 20:00+11','2026-10-07 20:00+11','Synthetic safe handling','OPEN'),
 (42,32,20,'Closed event meals',10,0,NULL,'2026-10-06 17:00+11','2026-10-06 18:00+11','2026-10-06 20:00+11','2026-10-06 20:00+11','Synthetic safe handling','CLOSED'),
 (43,30,20,'One discounted portion',1,4,10,'2026-10-07 17:00+11','2026-10-07 18:00+11','2026-10-07 20:00+11','2026-10-07 20:00+11','Synthetic safe handling','OPEN');
INSERT INTO reservation(reservation_id,user_id,batch_id,quantity,status) VALUES
 (50,1,40,1,'CONFIRMED'),(51,2,40,2,'CONFIRMED'),
 (52,7,41,2,'COLLECTED'),(54,8,41,2,'COLLECTED'),
 (53,4,42,2,'COLLECTED'),(55,5,42,2,'COLLECTED'),(56,6,42,2,'COLLECTED'),
 (57,1,43,1,'CONFIRMED');
INSERT INTO pickup_record VALUES (52,3,'2026-10-07 18:10+11'),(54,3,'2026-10-07 18:10+11'),
 (53,3,'2026-10-06 18:10+11'),(55,3,'2026-10-06 18:10+11'),(56,3,'2026-10-06 18:10+11');
INSERT INTO payment_record VALUES (70,52,8,'CASH','2026-10-07 18:10+11',3),(71,54,8,'CARD','2026-10-07 18:10+11',3);
INSERT INTO batch_disposition VALUES (60,42,2,'DONATED_OTHER','2026-10-06 20:10+11',3),(61,42,1,'COMPOSTED','2026-10-06 20:10+11',3);

COMMIT;
