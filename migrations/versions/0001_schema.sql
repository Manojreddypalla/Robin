
CREATE TABLE documents (
	id UUID NOT NULL, 
	path TEXT NOT NULL, 
	title TEXT NOT NULL, 
	format VARCHAR(16) NOT NULL, 
	current_version_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (path)
)

;

CREATE TABLE embedding_models (
	id UUID NOT NULL, 
	identity TEXT NOT NULL, 
	dimension INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (identity)
)

;

CREATE TABLE document_versions (
	id UUID NOT NULL, 
	document_id UUID NOT NULL, 
	sha256 VARCHAR(64) NOT NULL, 
	parser_version VARCHAR(80) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (document_id, sha256), 
	FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE
)

;
CREATE INDEX ix_document_versions_document_id ON document_versions (document_id);

CREATE TABLE document_pages (
	id UUID NOT NULL, 
	version_id UUID NOT NULL, 
	page_number INTEGER NOT NULL, 
	text TEXT NOT NULL, 
	search_vector TSVECTOR, 
	PRIMARY KEY (id), 
	UNIQUE (version_id, page_number), 
	FOREIGN KEY(version_id) REFERENCES document_versions (id) ON DELETE CASCADE
)

;
CREATE INDEX ix_document_pages_version_id ON document_pages (version_id);

CREATE TABLE document_embeddings_768 (
	id UUID NOT NULL, 
	page_id UUID NOT NULL, 
	model_id UUID NOT NULL, 
	vector VECTOR(768) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (page_id, model_id), 
	FOREIGN KEY(page_id) REFERENCES document_pages (id) ON DELETE CASCADE, 
	FOREIGN KEY(model_id) REFERENCES embedding_models (id)
)

;
CREATE INDEX ix_document_embeddings_768_model_id ON document_embeddings_768 (model_id);
CREATE INDEX ix_document_embeddings_768_page_id ON document_embeddings_768 (page_id);
ALTER TABLE documents ADD CONSTRAINT fk_documents_current_version FOREIGN KEY(current_version_id) REFERENCES document_versions (id);
