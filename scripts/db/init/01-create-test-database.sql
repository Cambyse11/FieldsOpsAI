-- Runs once, when the Docker volume is first initialised (docker-entrypoint-initdb.d).
-- Creates the integration-test database next to the main one, owned by the same role,
-- and enables pgvector in both (the image ships the extension; migrations also ensure it).
CREATE DATABASE fieldops_test;  -- owned by the role running the init scripts
CREATE EXTENSION IF NOT EXISTS vector;
\connect fieldops_test
CREATE EXTENSION IF NOT EXISTS vector;
