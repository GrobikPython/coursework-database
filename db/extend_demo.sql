BEGIN;
CREATE TEMP TABLE demo_accounts ON COMMIT DROP AS
SELECT a.id AS account_id, p.id AS apartment_id
FROM accounts a JOIN apartments p ON p.id=a.apartment_id
JOIN buildings b ON b.id=p.building_id
WHERE b.address ~ '^г[.] Белгород, ул[.] Примерная, д[.] [1-5]$'
  AND a.account_number='20260'||right(b.address,1)||lpad(p.id::text,6,'0');

INSERT INTO payments (account_id,payment_date,amount,purpose)
SELECT a.account_id, make_date(2026,m,10), 500+(a.account_id%41)*25, 'Демо: регулярная оплата ЖКУ'
FROM demo_accounts a CROSS JOIN generate_series(3,5) m
WHERE NOT EXISTS (SELECT 1 FROM payments p
    WHERE p.account_id=a.account_id AND p.payment_date=make_date(2026,m,10));

INSERT INTO resident_requests (apartment_id,created_at,status,category,description,closed_at)
SELECT a.apartment_id, timestamp '2026-07-01' + (a.apartment_id % 28) * interval '1 day',
       'closed', v.category, v.description,
       timestamp '2026-07-01' + (a.apartment_id % 28) * interval '1 day' + v.duration
FROM demo_accounts a CROSS JOIN (VALUES
    ('Сантехника','Демо: протекает кран на кухне.',interval '4 hours'),
    ('Электрика','Демо: погасло освещение на лестнице.',interval '8 hours'),
    ('Уборка','Демо: требуется уборка лестничной площадки.',interval '2 hours')
) AS v(category,description,duration)
WHERE NOT EXISTS (SELECT 1 FROM resident_requests r
    WHERE r.apartment_id=a.apartment_id AND r.description=v.description);
COMMIT;
