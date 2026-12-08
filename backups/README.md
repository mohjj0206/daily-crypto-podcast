# Historical archive only

Files in this directory are retained for manual rollback and historical review. They are not application source, runtime data, test fixtures, dependency inputs, or routine code-search targets.

Do not import, glob, parse, index, or load files from this directory in any production workflow or normal architecture audit. Read an archived file only when a specific restoration or historical comparison is explicitly requested.

The Docker build context is default-deny and admits only Dockerfile and declared requirements files. This directory is never copied into the production image. GitHub checkout may still fetch tracked files, but no runtime component reads them.
