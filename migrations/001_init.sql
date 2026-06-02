CREATE TABLE targets (
  id SERIAL PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  url TEXT NOT NULL,
  enabled BOOLEAN NOT NULL DEFAULT TRUE,
  check_interval_s INTEGER NOT NULL DEFAULT 60,
  fail_threshold INTEGER NOT NULL DEFAULT 2,
  timeout_s INTEGER NOT NULL DEFAULT 10,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE checks (
  id BIGSERIAL PRIMARY KEY,
  target_id INTEGER NOT NULL REFERENCES targets(id) ON DELETE CASCADE,
  checked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  status_code INTEGER,
  response_time_ms INTEGER,
  is_up BOOLEAN NOT NULL,
  error TEXT
);
CREATE INDEX idx_checks_target_time ON checks (target_id, checked_at DESC);

CREATE TABLE incidents (
  id SERIAL PRIMARY KEY,
  target_id INTEGER NOT NULL REFERENCES targets(id) ON DELETE CASCADE,
  started_at TIMESTAMPTZ NOT NULL,
  ended_at TIMESTAMPTZ,
  last_status_code INTEGER,
  last_error TEXT
);
CREATE INDEX idx_incidents_target_active ON incidents (target_id) WHERE ended_at IS NULL;

CREATE TABLE target_state (
  target_id INTEGER PRIMARY KEY REFERENCES targets(id) ON DELETE CASCADE,
  is_up BOOLEAN NOT NULL DEFAULT TRUE,
  consecutive_failures INTEGER NOT NULL DEFAULT 0,
  current_incident_id INTEGER REFERENCES incidents(id),
  last_check_at TIMESTAMPTZ
);
