# Data handling and security

The core package reads local JSON and writes local workpapers. The optional Streamlit app serves a browser interface on localhost and receives uploaded CSV, Excel or JSON files into server-side session memory. Usage telemetry is disabled in the project configuration. The app has no external AI dependency, artifact downloader or credential requirement. Evidence references remain strings. No statement about evidence validity can be inferred from the existence of a reference or its hash.

Uploaded evidence is not placed in a shared application cache or automatically persisted to disk. Each browser session has separate data and notes. Downloaded workpapers include the input evidence and must be protected accordingly. Files are limited to 20 MB each; this is a convenience limit, not a complete defense against malicious or oversized decompressed spreadsheets. Keep the prototype local and restrict inputs to trusted engagement files. Do not expose it publicly without authentication, authorization, upload hardening and resource limits.

Use tokenized customer and account identifiers. Keep reversible token maps and source artifacts in approved bank systems. Outputs still reveal contact patterns, case tokens and internal reference paths and need appropriate access controls. The prototype does not provide encryption, authentication, role-based review, digital signatures or retention enforcement.

The repository's example is synthetic. Do not submit customer data, production evidence or credentials in issues, pull requests or fixtures. Before public release, maintainers should configure a private vulnerability reporting channel; none is configured in this local starter repository.
