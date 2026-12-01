BEGIN;

DO $$
DECLARE
    sample_cluster_id INTEGER;
    sample_first_reported_at TIMESTAMPTZ := TIMESTAMPTZ '2026-01-01 12:00:00+00';
BEGIN
    SELECT cluster_id
    INTO sample_cluster_id
    FROM clusters
    WHERE category = 'Pothole'
      AND latitude = -1.2921
      AND longitude = 36.8219
      AND first_reported_at = sample_first_reported_at
    ORDER BY cluster_id
    LIMIT 1;

    IF sample_cluster_id IS NULL THEN
        INSERT INTO clusters (
            category,
            latitude,
            longitude,
            geom,
            frequency_count,
            first_reported_at,
            urgency_score,
            status
        )
        VALUES (
            'Pothole',
            -1.2921,
            36.8219,
            ST_SetSRID(ST_MakePoint(36.8219, -1.2921), 4326)::geography,
            2,
            sample_first_reported_at,
            10.00,
            'Assigned'
        )
        RETURNING cluster_id INTO sample_cluster_id;
    END IF;

    INSERT INTO reports (
        cluster_id, category, description, latitude, longitude, geom, photo_url, created_at
    )
    SELECT
        sample_cluster_id,
        'Pothole',
        'Synthetic test report A: road-surface damage near the sample location.',
        -1.2921,
        36.8219,
        ST_SetSRID(ST_MakePoint(36.8219, -1.2921), 4326)::geography,
        NULL,
        TIMESTAMPTZ '2026-01-01 12:05:00+00'
    WHERE NOT EXISTS (
        SELECT 1
        FROM reports
        WHERE cluster_id = sample_cluster_id
          AND description = 'Synthetic test report A: road-surface damage near the sample location.'
    );

    INSERT INTO reports (
        cluster_id, category, description, latitude, longitude, geom, photo_url, created_at
    )
    SELECT
        sample_cluster_id,
        'Pothole',
        'Synthetic test report B: nearby road-surface damage for clustering tests.',
        -1.2923,
        36.8220,
        ST_SetSRID(ST_MakePoint(36.8220, -1.2923), 4326)::geography,
        NULL,
        TIMESTAMPTZ '2026-01-01 12:10:00+00'
    WHERE NOT EXISTS (
        SELECT 1
        FROM reports
        WHERE cluster_id = sample_cluster_id
          AND description = 'Synthetic test report B: nearby road-surface damage for clustering tests.'
    );

    INSERT INTO work_orders (
        cluster_id, assigned_crew, notes, status, created_at, updated_at
    )
    SELECT
        sample_cluster_id,
        'Synthetic Test Crew',
        'Synthetic demonstration work order; no real crew data.',
        'Assigned',
        TIMESTAMPTZ '2026-01-01 13:00:00+00',
        TIMESTAMPTZ '2026-01-01 13:00:00+00'
    WHERE NOT EXISTS (
        SELECT 1
        FROM work_orders
        WHERE cluster_id = sample_cluster_id
          AND assigned_crew = 'Synthetic Test Crew'
          AND notes = 'Synthetic demonstration work order; no real crew data.'
    );
END;
$$;

COMMIT;
