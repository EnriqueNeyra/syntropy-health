-- Slices a person marked in a scan, with a note if they wrote one. A mark names its series by the scanner's own id, so
-- it stays when the series is drawn again with images added (which gives the series a new row), and goes with the study.
CREATE TABLE IF NOT EXISTS imaging_marks (
    id          TEXT PRIMARY KEY,
    study_id    TEXT NOT NULL REFERENCES imaging_studies(id) ON DELETE CASCADE,
    series_uid  TEXT NOT NULL,
    plane       TEXT,                 -- for a volume cut another way: axial, coronal or sagittal
    position    INTEGER NOT NULL,     -- the slice or the picture, counted from the first (0)
    view_json   TEXT,                 -- the brightness range it was seen at
    note        TEXT,
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_imaging_marks_study ON imaging_marks(study_id, created_at);
