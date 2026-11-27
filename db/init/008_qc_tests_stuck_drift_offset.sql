-- Migration 008 (Phase 5 fixes): register the four QC tests added in qc_config 0.3.0, so every flag can name the test that set it.
-- Migrations 001-007 are not edited. qc_flag.test_id references qc_test(test_id), so without these rows an ingest that finds a stuck value,
-- a drift or an offset would fail on the foreign key.
INSERT INTO qc_test VALUES
  ('stuck_value',           'instrument', 'soft', 'The same value repeated for longer than natural variability allows.'),
  ('salinity_drift',        'instrument', 'soft', 'Deep salinity of a platform drifts away from its neighbours.'),
  ('pressure_offset',       'instrument', 'soft', 'Deepest pressure of a platform shifts against its own earlier profiles.'),
  ('sea_temperature_drift', 'instrument', 'soft', 'Sea temperature of a moored sensor drifts away from its own first half-record.')
ON CONFLICT (test_id) DO NOTHING;
