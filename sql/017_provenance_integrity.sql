BEGIN;

SET LOCAL lock_timeout = '5s';

-- Preserve the original identifiers and make the redundant provenance fields agree.
CREATE UNIQUE INDEX IF NOT EXISTS retrieval_results_run_rank_chunk_uidx
    ON retrieval_results (run_id, rank, chunk_id);

CREATE UNIQUE INDEX IF NOT EXISTS generated_answers_answer_run_uidx
    ON generated_answers (answer_id, run_id);

DO $migration$
BEGIN
    IF NOT EXISTS (
        SELECT FROM pg_constraint
        WHERE conrelid = 'relevance_judgments'::regclass
          AND conname = 'relevance_judgments_exact_result_fk'
    ) THEN
        ALTER TABLE relevance_judgments ADD CONSTRAINT relevance_judgments_exact_result_fk
            FOREIGN KEY (run_id, rank, chunk_id)
            REFERENCES retrieval_results (run_id, rank, chunk_id) ON DELETE CASCADE;
    END IF;

    IF NOT EXISTS (
        SELECT FROM pg_constraint
        WHERE conrelid = 'answer_sources'::regclass
          AND conname = 'answer_sources_exact_result_fk'
    ) THEN
        ALTER TABLE answer_sources ADD CONSTRAINT answer_sources_exact_result_fk
            FOREIGN KEY (run_id, rank, chunk_id)
            REFERENCES retrieval_results (run_id, rank, chunk_id) ON DELETE CASCADE;
    END IF;

    IF NOT EXISTS (
        SELECT FROM pg_constraint
        WHERE conrelid = 'answer_sources'::regclass
          AND conname = 'answer_sources_answer_run_fk'
    ) THEN
        ALTER TABLE answer_sources ADD CONSTRAINT answer_sources_answer_run_fk
            FOREIGN KEY (answer_id, run_id)
            REFERENCES generated_answers (answer_id, run_id) ON DELETE CASCADE;
    END IF;

    IF NOT EXISTS (
        SELECT FROM pg_constraint
        WHERE conrelid = 'knowledge_graph_relations'::regclass
          AND conname = 'knowledge_graph_relations_evidence_page_fk'
    ) THEN
        ALTER TABLE knowledge_graph_relations ADD CONSTRAINT knowledge_graph_relations_evidence_page_fk
            FOREIGN KEY (source_document_sha256, source_page_number)
            REFERENCES pages (document_sha256, page_number) ON DELETE CASCADE;
    END IF;
END
$migration$;

CREATE INDEX IF NOT EXISTS answer_sources_result_idx ON answer_sources (run_id, rank, chunk_id);

COMMIT;
