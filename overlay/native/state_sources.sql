-- Run inside the generation writer's transaction. Readers keep seeing the
-- previous complete report while the native article table is being scanned.
CREATE TABLE IF NOT EXISTS public.jl_reader_state_sources (source text PRIMARY KEY);
DELETE FROM public.jl_reader_state_sources;
INSERT INTO public.jl_reader_state_sources (source)
SELECT DISTINCT source
FROM legal_article
WHERE jurisdiction = 'BR' AND searchable AND source ~ '^[a-z]{2}_estadual$';
