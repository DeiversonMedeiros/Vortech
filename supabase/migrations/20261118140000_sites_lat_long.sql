-- LAT e LONG (Latitude / Longitude) na tabela sites, após municipio.
ALTER TABLE sites ADD COLUMN IF NOT EXISTS lat double precision;
ALTER TABLE sites ADD COLUMN IF NOT EXISTS long double precision;
