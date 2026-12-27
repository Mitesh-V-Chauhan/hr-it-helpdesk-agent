-- Every person and number here is invented.
INSERT INTO employees VALUES
('E100','Meera Iyer','People Operations','HR Manager','Bengaluru','confirmed','2021-02-01',NULL,'hr','meera.iyer@example.com','+91 90000 00100','AAAPI1000A',210000),
('E101','Arjun Nair','Engineering','Engineering Manager','Bengaluru','confirmed','2020-06-15',NULL,'employee','arjun.nair@example.com','+91 90000 00101','AAAPN1001B',260000),
('E102','Priya Sharma','Engineering','Software Engineer','Bengaluru','confirmed','2023-08-01','E101','employee','priya.sharma@example.com','+91 90000 00102','AAAPS1002C',140000),
('E103','Rahul Verma','Engineering','Software Engineer','Delhi','probation','2026-09-14','E101','employee','rahul.verma@example.com','+91 90000 00103','AAAPV1003D',115000),
('E104','Sana Khan','Sales','Account Executive','Delhi','confirmed','2022-11-21','E105','employee','sana.khan@example.com','+91 90000 00104','AAAPK1004E',120000),
('E105','Vikram Rao','Sales','Sales Director','Delhi','confirmed','2019-04-08',NULL,'employee','vikram.rao@example.com','+91 90000 00105','AAAPR1005F',300000);

INSERT INTO leave_balances (employee_id, year, leave_type, entitled, used) VALUES
('E100',2026,'annual',24,15),('E100',2026,'sick',12,1),('E100',2026,'casual',6,2),
('E101',2026,'annual',24,20),('E101',2026,'sick',12,0),('E101',2026,'casual',6,4),
('E102',2026,'annual',24,11),('E102',2026,'sick',12,3),('E102',2026,'casual',6,1.5),
('E103',2026,'annual',8,0),('E103',2026,'sick',4,1),('E103',2026,'casual',2,1),
('E104',2026,'annual',24,17),('E104',2026,'sick',12,5),('E104',2026,'casual',6,6),
('E105',2026,'annual',24,9),('E105',2026,'sick',12,2),('E105',2026,'casual',6,0);

INSERT INTO leave_requests (employee_id, leave_type, starts_on, ends_on, status) VALUES
('E102','annual','2026-12-30','2026-12-31','approved'),
('E102','casual','2027-01-15','2027-01-15','pending'),
('E103','sick','2026-11-03','2026-11-03','approved'),
('E104','annual','2026-12-28','2026-12-29','pending');

INSERT INTO assets VALUES
('LT-2201','E102','laptop','MacBook Pro 14','2023-08-01'),
('MN-0417','E102','monitor','Dell U2723QE','2023-08-03'),
('LT-2519','E103','laptop','ThinkPad T14','2026-09-14'),
('LT-2098','E104','laptop','ThinkPad X1','2022-11-21'),
('PH-0088','E105','phone','iPhone 15','2024-01-10');

INSERT INTO tickets (employee_id, category, priority, summary, status, request_key) VALUES
('E102','IT','medium','VPN disconnects every hour when working from home','in_progress','seed-1'),
('E104','IT','low','Request for a second monitor','open','seed-2');
