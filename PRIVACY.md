# Local data handling

Keep .env and .local private. The latter contains the database files, server log and local cluster administrator secret. Share only source files and placeholder configuration. Never upload a whole working directory. The application connects with the non-superuser commute role. Development and tests use separate databases with the same local role.

The application stores operation names, timestamps, outcomes and latency only. Never include identifiers, coordinates, URLs or tokens in operation names. Readiness returns a generic error. The launcher disables HTTP access logging. No user profiles, OAuth credentials or location records exist yet. Automated retention, deletion and export remain future work.
