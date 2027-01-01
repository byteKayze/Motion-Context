# Native Streamable HTTP proof (local only)
Feature-gated prototype for MCP revision 2026-07-28, built on official rmcp
3.17.1 and Axum 0.8.9. The original default stdio server is retained.
Run on Linux with Rust 1.101.0 and FFmpeg:
```sh
cargo build --locked --release --features http-proof
export MOTION_NATIVE_BINARY="$PWD/target/release/motion-mcp"
python3 tools/http-proof/test_native_http.py
python3 tools/http-proof/test_native_staging.py
cargo build --release --locked --manifest-path tools/http-proof/sdk-client/Cargo.toml
export MOTION_SDK_CLIENT="$PWD/tools/http-proof/sdk-client/target/release/motion-http-sdk-client-proof"
python3 tools/http-proof/test_native_sdk.py
```
For manual testing, generate a fresh silent synthetic 128x128 MP4 and place
it as the only regular file `sample.mp4` (maximum 100,000 bytes) in an
operator-controlled private test folder. Generate a temporary local token
in your shell and pass it in MOTION_LOCAL_TOKEN, not on the command line.
`motion-mcp --http-proof /path/to/synthetic-fixture` binds to an ephemeral
127.0.0.1 endpoint and prints the address to stderr.
Only two tools are exposed: probe_video (strict sample.mp4) and
search_motion_knowledge (bounded query). The SDK handles mirrored headers
and complete results; middleware rejects duplicate mirror headers, sessions,
unknown Mcp-Param headers and other HTTP methods, requires an ephemeral
single-principal token, and limits concurrent HTTP requests. Origin/Host and
body-size validation are active. A shared work slot serializes native media work. Each allowed call
launches a fresh executable worker with a cleared environment, a 5-second
wall deadline and at most 1 MiB of serialized output. On Linux timeout or
cancellation signals the child process group; the leader is reaped.
At startup the fixture is opened through a pinned directory descriptor;
symlinks, non-regular files and hardlink aliases are rejected. At most
100,000 bytes are copied into an in-memory snapshot after checking the
opened file identity and metadata. Each request creates a fresh private
staging directory and a separate read-only copy; replacing the original
directory or source path after capture does not change subsequent results.
The job removes its staged fixture on return. The worker starts before the
Tokio runtime and lowers inherited per-process Linux rlimits (never raises
existing limits): CPU soft/hard 3/4 seconds, virtual address space 1 GiB,
64 open descriptors, regular file writes up to 1 MiB, core dumps disabled.
Decoder descendants inherit the caps, and the parent still enforces the
5-second group wall deadline. These ceilings are not aggregate CPU/RSS/PID
or disk quotas; separate UID/cgroup/OS sandbox remains required.
A same-UID attacker, abrupt
process termination leaving a synthetic staging directory, and hostile
filesystem or kernel behavior are outside this local proof. No cgroup or
UID isolation is provided. No arbitrary remote path, URL, upload or render is permitted.
This is **not production deployment**: no OAuth/TLS, tenant separation,
filesystem/OS sandbox, CPU/memory cgroups, public bind, real user media or
third-party app compatibility. This is process-per-call containment of the
restricted synthetic workload, not protection against arbitrary malicious
executables or hostile same-user filesystem changes. The worker currently
requires Linux; the default stdio server is unchanged. Do not reverse-proxy the proof or expose it publicly.
