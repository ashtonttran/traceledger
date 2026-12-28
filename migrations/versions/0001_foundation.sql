CREATE TABLE dataset_snapshot (
    id text PRIMARY KEY CHECK (id ~ '^[a-f0-9]{64}$'),
    file_sha256 text NOT NULL CHECK (file_sha256 ~ '^[a-f0-9]{64}$'),
    input_filename text NOT NULL,
    origin text NOT NULL CHECK (origin IN ('PUBLIC', 'SYNTHETIC')),
    citation text NOT NULL,
    license text NOT NULL,
    rules_version text NOT NULL,
    selection jsonb NOT NULL,
    source_count bigint NOT NULL CHECK (source_count > 0),
    accepted_count bigint NOT NULL CHECK (accepted_count >= 0),
    quarantined_count bigint NOT NULL CHECK (quarantined_count >= 0),
    excluded_count bigint NOT NULL CHECK (excluded_count >= 0),
    profile jsonb NOT NULL,
    manifest jsonb NOT NULL,
    manifest_sha256 text NOT NULL CHECK (manifest_sha256 ~ '^[a-f0-9]{64}$'),
    sealed boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (source_count = accepted_count + quarantined_count + excluded_count)
);

CREATE TABLE source_row (
    snapshot_id text NOT NULL REFERENCES dataset_snapshot(id),
    id text NOT NULL CHECK (id ~ '^[a-f0-9]{64}$'),
    sheet_name text NOT NULL,
    sheet_ordinal integer NOT NULL CHECK (sheet_ordinal > 0),
    row_ordinal integer NOT NULL CHECK (row_ordinal >= 2),
    selection_ordinal bigint NOT NULL CHECK (selection_ordinal > 0),
    raw_values jsonb NOT NULL,
    payload_sha256 text NOT NULL CHECK (payload_sha256 ~ '^[a-f0-9]{64}$'),
    disposition text NOT NULL CHECK (disposition IN ('ACCEPTED', 'QUARANTINED', 'EXCLUDED')),
    flags jsonb NOT NULL,
    PRIMARY KEY (snapshot_id, id),
    UNIQUE (snapshot_id, sheet_name, row_ordinal),
    UNIQUE (snapshot_id, selection_ordinal)
);
CREATE INDEX ix_source_payload ON source_row(snapshot_id, payload_sha256);

CREATE TABLE normalized_line (
    snapshot_id text NOT NULL,
    source_row_id text NOT NULL,
    invoice_number text NOT NULL CHECK (length(invoice_number) > 0),
    stock_code text NOT NULL CHECK (length(stock_code) > 0),
    description text,
    quantity bigint NOT NULL CHECK (quantity > 0),
    unit_price numeric(24,6) NOT NULL CHECK (unit_price > 0),
    amount_gbp numeric(26,2) NOT NULL CHECK (amount_gbp >= 0),
    invoice_at timestamp NOT NULL,
    customer_id text,
    customer_status text NOT NULL CHECK (customer_status IN ('KNOWN', 'UNKNOWN')),
    country text,
    currency text NOT NULL DEFAULT 'GBP' CHECK (currency = 'GBP'),
    PRIMARY KEY (snapshot_id, source_row_id),
    FOREIGN KEY (snapshot_id, source_row_id) REFERENCES source_row(snapshot_id, id),
    CHECK ((customer_status = 'UNKNOWN' AND customer_id IS NULL)
        OR (customer_status = 'KNOWN' AND customer_id IS NOT NULL)),
    CHECK (amount_gbp = round(quantity * unit_price, 2))
);
CREATE INDEX ix_normalized_invoice ON normalized_line(snapshot_id, invoice_number);

CREATE TABLE quarantine_record (
    snapshot_id text NOT NULL,
    source_row_id text NOT NULL,
    reasons jsonb NOT NULL CHECK (jsonb_typeof(reasons) = 'array' AND jsonb_array_length(reasons) > 0),
    PRIMARY KEY (snapshot_id, source_row_id),
    FOREIGN KEY (snapshot_id, source_row_id) REFERENCES source_row(snapshot_id, id)
);

-- Sealing checks the actual stored population, not just application-supplied counters.
CREATE FUNCTION guard_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE n bigint; a bigint; q bigint; e bigint;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Snapshots are append-only';
    END IF;
    IF TG_OP = 'INSERT' THEN
        IF NEW.sealed THEN RAISE EXCEPTION 'Insert unsealed snapshot first'; END IF;
        RETURN NEW;
    END IF;
    IF OLD.sealed THEN RAISE EXCEPTION 'Sealed snapshot is immutable'; END IF;
    IF NEW.sealed THEN
        SELECT count(*), count(*) FILTER (WHERE disposition='ACCEPTED'),
               count(*) FILTER (WHERE disposition='QUARANTINED'),
               count(*) FILTER (WHERE disposition='EXCLUDED') INTO n,a,q,e
        FROM source_row WHERE snapshot_id=NEW.id;
        IF (n,a,q,e) IS DISTINCT FROM
            (NEW.source_count,NEW.accepted_count,NEW.quarantined_count,NEW.excluded_count)
        THEN RAISE EXCEPTION 'Population counters do not match stored rows'; END IF;
        IF a <> (SELECT count(*) FROM normalized_line WHERE snapshot_id=NEW.id)
           OR q <> (SELECT count(*) FROM quarantine_record WHERE snapshot_id=NEW.id)
           OR EXISTS (
             SELECT 1 FROM normalized_line l JOIN source_row r
             ON (r.snapshot_id,r.id)=(l.snapshot_id,l.source_row_id)
             WHERE l.snapshot_id=NEW.id AND r.disposition <> 'ACCEPTED'
           ) OR EXISTS (
             SELECT 1 FROM quarantine_record l JOIN source_row r
             ON (r.snapshot_id,r.id)=(l.snapshot_id,l.source_row_id)
             WHERE l.snapshot_id=NEW.id AND r.disposition <> 'QUARANTINED'
           ) THEN RAISE EXCEPTION 'Disposition children do not match'; END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER snapshot_guard BEFORE INSERT OR UPDATE OR DELETE ON dataset_snapshot
FOR EACH ROW EXECUTE FUNCTION guard_snapshot();

CREATE FUNCTION guard_source_population() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN RAISE EXCEPTION 'Source population is append-only'; END IF;
    -- Lock parent so inserts cannot race a concurrent seal.
    PERFORM 1 FROM dataset_snapshot WHERE id=NEW.snapshot_id AND NOT sealed FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Snapshot is missing or sealed'; END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER raw_guard BEFORE INSERT OR UPDATE OR DELETE ON source_row
FOR EACH ROW EXECUTE FUNCTION guard_source_population();
CREATE TRIGGER normalized_guard BEFORE INSERT OR UPDATE OR DELETE ON normalized_line
FOR EACH ROW EXECUTE FUNCTION guard_source_population();
CREATE TRIGGER quarantine_guard BEFORE INSERT OR UPDATE OR DELETE ON quarantine_record
FOR EACH ROW EXECUTE FUNCTION guard_source_population();
