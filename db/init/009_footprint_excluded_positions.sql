-- Phase 5 fixes, item 4: the map footprint leaves out positions that carry QC flag 3 or 4.
-- The ingest step now writes geospatial_excluded_positions into the dataset attributes; the catalogue shows it so
-- the map and the dataset table can say "footprint excludes N flagged positions".
-- Additive: one column appended at the end of the view. Older datasets (no attribute) show 0.
CREATE OR REPLACE VIEW catalogue_dataset AS
SELECT d.dataset_id, d.dataset_key, d.title, d.dataset_type, d.source, d.instrument, d.is_synthetic, d.license,
       d.attributes->>'platform_type'  AS platform_type,
       d.attributes->>'platform_id'    AS platform_id,
       d.time_start, d.time_end,
       NULLIF(d.attributes->>'geospatial_lat_min','')::DOUBLE PRECISION AS lat_min,
       NULLIF(d.attributes->>'geospatial_lat_max','')::DOUBLE PRECISION AS lat_max,
       NULLIF(d.attributes->>'geospatial_lon_min','')::DOUBLE PRECISION AS lon_min,
       NULLIF(d.attributes->>'geospatial_lon_max','')::DOUBLE PRECISION AS lon_max,
       (SELECT COALESCE(array_agg(v.variable_name ORDER BY v.variable_name), '{}'::TEXT[])
          FROM dataset_variable v WHERE v.dataset_id = d.dataset_id) AS variables,
       s.store_id, s.store_uri, s.zarr_format, s.content_sha256, s.manifest_sha256, s.n_objects, s.total_bytes,
       s.review_id, s.review_version, s.qc_config_version, s.published_at,
       COALESCE(NULLIF(d.attributes->>'geospatial_excluded_positions','')::DOUBLE PRECISION, 0)::INTEGER AS excluded_positions
  FROM dataset d JOIN dataset_store s ON s.dataset_id = d.dataset_id
 WHERE d.status = 'published';
