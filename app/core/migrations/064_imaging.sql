-- Scans (medical imaging): a study is one visit to a scanner, a series is one pass through it. The images themselves are
-- not in this database: each is a file under <data dir>/imaging/objects, encrypted with a key of its own
-- (app.store.imaging_objects), and imaging_objects says which files belong to what. A study brought in from a disc or
-- a download belongs to a person and to the source it was filed under, and goes when either does.
CREATE TABLE IF NOT EXISTS imaging_studies (
    id                TEXT PRIMARY KEY,
    profile_id        TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    connection_id     TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    study_uid         TEXT NOT NULL,          -- the scanner's own id for the study: the same disc brought in twice is one study
    accession         TEXT,                   -- the order number, which the radiologist's report carries too
    study_date        TEXT,                   -- YYYY-MM-DD
    description       TEXT,                   -- as the scanner wrote it: "CT HEAD WO CONTRAST"
    place             TEXT,
    modalities_json   TEXT,
    body_area         TEXT,                   -- one of the app's body areas; suggested from the files until the person confirms
    side              TEXT,                   -- 'left' or 'right', for a limb, joint or breast
    confirmed_at      REAL,                   -- when the person confirmed whose it is, the area and the side
    person_json       TEXT,                   -- the name, birth date and sex written in the files
    record_id         TEXT,                   -- this study among the person's records (clinical_records)
    report_record_id  TEXT,                   -- the radiologist's report, when one in Records matches
    details_json      TEXT,
    created_at        REAL NOT NULL,
    updated_at        REAL NOT NULL,
    UNIQUE (profile_id, study_uid)
);
CREATE INDEX IF NOT EXISTS idx_imaging_studies_profile ON imaging_studies(profile_id, study_date DESC);
CREATE INDEX IF NOT EXISTS idx_imaging_studies_connection ON imaging_studies(connection_id);

CREATE TABLE IF NOT EXISTS imaging_series (
    id            TEXT PRIMARY KEY,
    study_id      TEXT NOT NULL REFERENCES imaging_studies(id) ON DELETE CASCADE,
    series_uid    TEXT NOT NULL,
    number        INTEGER,
    modality      TEXT,
    kind          TEXT NOT NULL,              -- volume, slab, projection, cine, localizer, document, dose, other
    name          TEXT NOT NULL,              -- in plain words: "Side view · T2"
    scanner_name  TEXT,                       -- as the scanner wrote it: "SAG T2 TSE"
    plane         TEXT,                       -- axial, coronal or sagittal, for slices
    images        INTEGER NOT NULL DEFAULT 0,
    details_json  TEXT,                       -- size, spacing, the brightness range the scanner suggested, notes on gaps
    UNIQUE (study_id, series_uid)
);

-- Every file kept for a study: the originals byte for byte, and what the viewer shows (a volume, pictures, a poster).
CREATE TABLE IF NOT EXISTS imaging_objects (
    id            TEXT PRIMARY KEY,
    study_id      TEXT NOT NULL REFERENCES imaging_studies(id) ON DELETE CASCADE,
    series_id     TEXT REFERENCES imaging_series(id) ON DELETE CASCADE,
    role          TEXT NOT NULL,              -- original, volume, volume_small, picture, poster
    position      INTEGER NOT NULL DEFAULT 0, -- order within the series
    name          TEXT,                       -- an original's path on the disc; a picture's file name
    media_type    TEXT NOT NULL,
    size          INTEGER NOT NULL,           -- bytes, before encryption
    object        TEXT NOT NULL,              -- the file's name in the object store
    details_json  TEXT                        -- a picture's width and height; an original's own id
);
CREATE INDEX IF NOT EXISTS idx_imaging_objects_study ON imaging_objects(study_id, role);
CREATE INDEX IF NOT EXISTS idx_imaging_objects_series ON imaging_objects(series_id, role, position);
CREATE INDEX IF NOT EXISTS idx_imaging_objects_object ON imaging_objects(object);
