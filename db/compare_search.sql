-- Одинаковая предметная выборка для поиска по русской морфологии и подстроке.
SELECT count(*) AS morphology_matches
FROM resident_requests
WHERE to_tsvector('russian', category || ' ' || description)
      @@ plainto_tsquery('russian', 'краны');
SELECT count(*) AS substring_matches
FROM resident_requests WHERE (category || ' ' || description) ILIKE '%краны%';
EXPLAIN (ANALYZE, BUFFERS)
SELECT id FROM resident_requests
WHERE to_tsvector('russian', category || ' ' || description)
      @@ plainto_tsquery('russian', 'краны');
EXPLAIN (ANALYZE, BUFFERS)
SELECT id FROM resident_requests WHERE (category || ' ' || description) ILIKE '%краны%';
