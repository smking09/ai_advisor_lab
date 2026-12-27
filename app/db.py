import json
from fastapi import Header, HTTPException
from psycopg_pool import ConnectionPool

from app.config import cfg

pool = ConnectionPool(conninfo=cfg.database_url, min_size=1, max_size=10, open=False)
PGVECTOR_ENABLED = False


def _init_pgvector(cursor) -> bool:
    """Enable pgvector and create the vector-indexed knowledge_chunks table if available."""
    try:
        cursor.execute("SAVEPOINT sp_pgvector")
        cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")
        cursor.execute("RELEASE SAVEPOINT sp_pgvector")
    except Exception:
        cursor.execute("ROLLBACK TO SAVEPOINT sp_pgvector")
        return False

    dim = int(cfg.embed_dim)
    cursor.execute(
        f"""
        CREATE TABLE IF NOT EXISTS knowledge_chunks(
            id BIGSERIAL PRIMARY KEY,
            doc_id TEXT NOT NULL,
            chunk_index INT NOT NULL,
            title TEXT NOT NULL,
            jurisdiction TEXT,
            topic TEXT,
            source_urls JSONB DEFAULT '[]'::jsonb,
            authority_type TEXT DEFAULT 'synthesized_guidance',
            content TEXT NOT NULL,
            tsv TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', title || ' ' || content)) STORED,
            embedding vector({dim}),
            embedding_jsonb JSONB,
            metadata JSONB DEFAULT '{{}}'::jsonb,
            created_at TIMESTAMPTZ DEFAULT NOW(),
            UNIQUE(doc_id, chunk_index)
        )
        """
    )
    cursor.execute("ALTER TABLE knowledge_chunks ADD COLUMN IF NOT EXISTS embedding_jsonb JSONB")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_tsv ON knowledge_chunks USING GIN (tsv)")
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_hnsw ON knowledge_chunks "
        "USING hnsw (embedding vector_cosine_ops)"
    )
    return True


def _init_knowledge_fallback(cursor) -> None:
    """Create knowledge_chunks without pgvector when the extension is not installed."""
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS knowledge_chunks(
            id BIGSERIAL PRIMARY KEY,
            doc_id TEXT NOT NULL,
            chunk_index INT NOT NULL,
            title TEXT NOT NULL,
            jurisdiction TEXT,
            topic TEXT,
            source_urls JSONB DEFAULT '[]'::jsonb,
            authority_type TEXT DEFAULT 'synthesized_guidance',
            content TEXT NOT NULL,
            tsv TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', title || ' ' || content)) STORED,
            embedding_jsonb JSONB,
            metadata JSONB DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ DEFAULT NOW(),
            UNIQUE(doc_id, chunk_index)
        )
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_tsv ON knowledge_chunks USING GIN (tsv)")


def db_init() -> None:
    """Open the PostgreSQL pool and ensure required tables, columns, and pgvector indexes exist."""
    global PGVECTOR_ENABLED
    if pool.closed:
        pool.open()
    ddl = [
        "CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, created_at TIMESTAMPTZ DEFAULT NOW())",
        "CREATE TABLE IF NOT EXISTS conversations(id BIGSERIAL PRIMARY KEY,user_id TEXT REFERENCES users(id) ON DELETE CASCADE,assistant TEXT NOT NULL,title TEXT,created_at TIMESTAMPTZ DEFAULT NOW(),updated_at TIMESTAMPTZ DEFAULT NOW())",
        "CREATE TABLE IF NOT EXISTS messages(id BIGSERIAL PRIMARY KEY,conversation_id BIGINT REFERENCES conversations(id) ON DELETE CASCADE,role TEXT NOT NULL,content TEXT NOT NULL,metadata JSONB DEFAULT '{}'::jsonb,created_at TIMESTAMPTZ DEFAULT NOW())",
        "CREATE TABLE IF NOT EXISTS memories(id BIGSERIAL PRIMARY KEY,user_id TEXT REFERENCES users(id) ON DELETE CASCADE,fact TEXT NOT NULL,category TEXT DEFAULT 'general',created_at TIMESTAMPTZ DEFAULT NOW())",
        "CREATE TABLE IF NOT EXISTS documents(id BIGSERIAL PRIMARY KEY,user_id TEXT REFERENCES users(id) ON DELETE CASCADE,filename TEXT NOT NULL,content_type TEXT,parsed_markdown TEXT,metadata JSONB DEFAULT '{}'::jsonb,created_at TIMESTAMPTZ DEFAULT NOW())",
        "CREATE TABLE IF NOT EXISTS document_chunks(id BIGSERIAL PRIMARY KEY,document_id BIGINT REFERENCES documents(id) ON DELETE CASCADE,user_id TEXT REFERENCES users(id) ON DELETE CASCADE,chunk_index INT,content TEXT,embedding JSONB,pdf_page INT,irb_page TEXT,item_id TEXT,section_path TEXT,citation TEXT,metadata JSONB DEFAULT '{}'::jsonb)",
        "CREATE TABLE IF NOT EXISTS tasks(id BIGSERIAL PRIMARY KEY,user_id TEXT REFERENCES users(id) ON DELETE CASCADE,title TEXT NOT NULL,description TEXT,due_date DATE,status TEXT DEFAULT 'pending',created_at TIMESTAMPTZ DEFAULT NOW())",
        "CREATE TABLE IF NOT EXISTS audit_logs(id BIGSERIAL PRIMARY KEY,user_id TEXT,event_type TEXT,details JSONB DEFAULT '{}'::jsonb,created_at TIMESTAMPTZ DEFAULT NOW())",
        "ALTER TABLE documents ADD COLUMN IF NOT EXISTS parsed_markdown TEXT",
        "ALTER TABLE documents ADD COLUMN IF NOT EXISTS metadata JSONB DEFAULT '{}'::jsonb",
        "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS pdf_page INT",
        "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS irb_page TEXT",
        "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS item_id TEXT",
        "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS section_path TEXT",
        "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS citation TEXT",
        "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS metadata JSONB DEFAULT '{}'::jsonb",
        "ALTER TABLE messages ADD COLUMN IF NOT EXISTS metadata JSONB DEFAULT '{}'::jsonb",
    ]
    with pool.connection() as c:
        with c.cursor() as q:
            for sql in ddl:
                q.execute(sql)
            PGVECTOR_ENABLED = _init_pgvector(q)
            if not PGVECTOR_ENABLED:
                _init_knowledge_fallback(q)
            q.execute("INSERT INTO users(id) VALUES('demo-user') ON CONFLICT DO NOTHING")
        c.commit()


def db_close() -> None:
    """Close the PostgreSQL connection pool if still open."""
    if not pool.closed:
        pool.close()


def user_id(x_user_id: str | None = Header(default="demo-user")) -> str:
    """Resolve and upsert the current user from the X-User-Id header."""
    uid = (x_user_id or "demo-user").strip()
    if not uid or len(uid) > 100:
        raise HTTPException(400, "Invalid user ID")
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute("INSERT INTO users(id) VALUES(%s) ON CONFLICT DO NOTHING", (uid,))
        c.commit()
    return uid


def log_audit(uid: str, event_type: str, details: dict) -> None:
    """Persist a structured guardrail or system audit event."""
    with pool.connection() as c:
        with c.cursor() as q:
            q.execute(
                "INSERT INTO audit_logs(user_id,event_type,details) VALUES(%s,%s,%s::jsonb)",
                (uid, event_type, json.dumps(details)),
            )
        c.commit()
