//! Local-only modern Streamable HTTP feasibility proof. Not a hosted service.
use super::{encode_output, media, tool_failure};
use axum::{
    Router,
    extract::{Request, State},
    http::{Method, StatusCode, header},
    middleware::{self, Next},
    response::{IntoResponse, Response},
};
use rmcp::{
    ErrorData as McpError, ServerHandler,
    model::{
        CallToolRequestParams, CallToolResponse, CallToolResult, ContentBlock, Implementation,
        ListToolsResult, PaginatedRequestParams, ProtocolVersion, ServerCapabilities, ServerConfig,
        Tool,
    },
    service::{RequestContext, RoleServer},
    transport::streamable_http_server::{
        StreamableHttpServerConfig, StreamableHttpService, session::local::LocalSessionManager,
    },
};
use serde_json::Value;
use std::{borrow::Cow, path::PathBuf, sync::Arc};
use subtle::ConstantTimeEq;
use tokio::sync::Semaphore;

const SAFE: [&str; 2] = ["probe_video", "search_motion_knowledge"];
const MAX_BODY: usize = 8192;
const MAX_FIXTURE: u64 = 100_000;

#[derive(Clone)]
struct ProofServer {
    tools: Arc<Vec<Tool>>,
    work_slot: Arc<Semaphore>,
    fixture: Arc<Vec<u8>>,
}

impl ServerHandler for ProofServer {
    fn get_info(&self) -> ServerConfig {
        ServerConfig::new(ServerCapabilities::builder().enable_tools().build())
            .with_server_info(Implementation::new("motion-http-loopback-proof", "0.1.0"))
            .with_instructions(
                "Synthetic local fixture only. Two read-only tools. Not a public service.",
            )
    }

    fn supported_protocol_versions(&self) -> Cow<'static, [ProtocolVersion]> {
        Cow::Borrowed(&[ProtocolVersion::V_2026_07_28])
    }

    async fn list_tools(
        &self,
        request: Option<PaginatedRequestParams>,
        _context: RequestContext<RoleServer>,
    ) -> Result<ListToolsResult, McpError> {
        if request.as_ref().and_then(|r| r.cursor.as_ref()).is_some() {
            return Err(McpError::invalid_params(
                "tools/list has no continuation cursor",
                None,
            ));
        }
        Ok(ListToolsResult::with_all_items(self.tools.as_ref().clone()))
    }

    fn get_tool(&self, name: &str) -> Option<Tool> {
        self.tools.iter().find(|t| t.name.as_ref() == name).cloned()
    }

    async fn call_tool(
        &self,
        request: CallToolRequestParams,
        context: RequestContext<RoleServer>,
    ) -> Result<CallToolResponse, McpError> {
        let valid = request.arguments.as_ref().is_some_and(|args| {
            args.len() == 1
                && match request.name.as_ref() {
                    "probe_video" => {
                        args.get("path").and_then(|v| v.as_str()) == Some("sample.mp4")
                    }
                    "search_motion_knowledge" => args
                        .get("query")
                        .and_then(|v| v.as_str())
                        .is_some_and(|s| !s.is_empty() && s.chars().count() <= 256),
                    _ => false,
                }
        });
        if !valid {
            return Err(McpError::invalid_params(
                "Tool or arguments not allowed",
                None,
            ));
        }
        let permit = match self.work_slot.clone().try_acquire_owned() {
            Ok(permit) => permit,
            Err(_) => {
                return Ok(tool_failure(
                    "Server busy: wait for the current tool to finish.",
                ));
            }
        };
        let fixture = self.fixture.clone();
        let name = request.name.into_owned();
        let args = Value::Object(request.arguments.unwrap_or_default());
        let ct = context.ct;
        let result = tokio::task::spawn_blocking(move || {
            let _permit = permit;
            isolated::run_worker(&fixture, &name, &args, || ct.is_cancelled())
        })
        .await;
        Ok(match result {
            Ok(Ok(content)) => CallToolResult::success(content).into(),
            Ok(Err(err)) => tool_failure(err),
            Err(_) => tool_failure("Isolated worker failed"),
        })
    }
}

struct Guard {
    auth: Vec<u8>,
    slots: Semaphore,
    authority: String,
}

async fn guarded(State(g): State<Arc<Guard>>, req: Request, next: Next) -> Response {
    // Loopback only and a single ephemeral local principal. No OAuth claim.
    if req.method() != Method::POST {
        return (StatusCode::METHOD_NOT_ALLOWED, [(header::ALLOW, "POST")]).into_response();
    }
    let h = req.headers();
    // A mirrored header must have a single unambiguous source.
    for name in ["mcp-protocol-version", "mcp-method", "mcp-name", "origin"] {
        if h.get_all(name).iter().count() > 1 {
            return StatusCode::BAD_REQUEST.into_response();
        }
    }
    // This two-tool proof advertises no x-mcp-header parameters.
    if h.keys().any(|name| name.as_str().starts_with("mcp-param-")) {
        return StatusCode::BAD_REQUEST.into_response();
    }
    let mut hosts = h.get_all(header::HOST).iter();
    if hosts.next().and_then(|v| v.to_str().ok()) != Some(g.authority.as_str())
        || hosts.next().is_some()
    {
        return StatusCode::FORBIDDEN.into_response();
    }
    let mut auth = h.get_all(header::AUTHORIZATION).iter();
    let ok = auth
        .next()
        .is_some_and(|v| bool::from(v.as_bytes().ct_eq(&g.auth)))
        && auth.next().is_none();
    if !ok {
        return (
            StatusCode::UNAUTHORIZED,
            [(header::WWW_AUTHENTICATE, "Bearer")],
        )
            .into_response();
    }
    if h.contains_key("mcp-session-id") {
        return StatusCode::BAD_REQUEST.into_response();
    }
    let Ok(_permit) = g.slots.try_acquire() else {
        return StatusCode::TOO_MANY_REQUESTS.into_response();
    };
    next.run(req).await
}

pub(super) async fn serve(provided: PathBuf) -> Result<(), String> {
    // Capture once from an opened directory and regular single-link file.
    // Subsequent requests never refer to the caller's original pathname.
    let fixture = stage::capture(&provided)?;
    let token = std::env::var("MOTION_LOCAL_TOKEN")
        .map_err(|_| "MOTION_LOCAL_TOKEN must be set locally".to_string())?;
    if token.len() < 32 || token.len() > 128 || !token.bytes().all(|b| (33..=126).contains(&b)) {
        return Err("Set a 32–128 character ephemeral ASCII token".into());
    }
    let mut tools: Vec<Tool> =
        serde_json::from_value(media::tool_list()).map_err(|_| "Invalid tool definitions")?;
    tools.retain(|t| SAFE.contains(&t.name.as_ref()));
    if tools.len() != 2
        || SAFE
            .iter()
            .any(|name| !tools.iter().any(|t| t.name.as_ref() == *name))
    {
        return Err("Unexpected allowlist schema".into());
    }
    let server = ProofServer {
        tools: Arc::new(tools),
        work_slot: Arc::new(Semaphore::new(1)),
        fixture: Arc::new(fixture),
    };
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0")
        .await
        .map_err(|e| e.to_string())?;
    let authority = listener
        .local_addr()
        .map_err(|e| e.to_string())?
        .to_string();
    let config = StreamableHttpServerConfig::default()
        .with_legacy_session_mode(false)
        .with_json_response(true)
        .with_stateless_protocol_metadata_required(true)
        .with_max_request_body_bytes(MAX_BODY)
        .with_allowed_hosts([authority.clone()])
        .enforce_origin_validation()
        .with_allowed_origins([format!("http://{authority}")])
        .with_sse_keep_alive(None);
    let svc: StreamableHttpService<ProofServer, LocalSessionManager> =
        StreamableHttpService::new(move || Ok(server.clone()), Default::default(), config);
    let guard = Arc::new(Guard {
        auth: format!("Bearer {token}").into_bytes(),
        slots: Semaphore::new(8),
        authority: authority.clone(),
    });
    let router = Router::new()
        .route_service("/mcp", svc)
        .layer(middleware::from_fn_with_state(guard, guarded));
    eprintln!("MOTION_HTTP_READY http://{authority}/mcp");
    axum::serve(listener, router)
        .await
        .map_err(|e| e.to_string())
}

// Separate executable invocation for each bounded local job. This is process
// isolation, not a filesystem sandbox or multi-tenant deployment.
pub(super) fn worker_entry(root: PathBuf, name: &str, json: &str) -> Result<(), String> {
    use std::io::Write;
    resource_limits::apply()?;
    let args: Value = serde_json::from_str(json).map_err(|_| "Worker input invalid")?;
    let valid = args.as_object().is_some_and(|a| {
        a.len() == 1
            && match name {
                "probe_video" => a.get("path").and_then(Value::as_str) == Some("sample.mp4"),
                "search_motion_knowledge" => a
                    .get("query")
                    .and_then(Value::as_str)
                    .is_some_and(|s| !s.is_empty() && s.chars().count() <= 256),
                _ => false,
            }
    });
    if !valid {
        return Err("Worker arguments not allowed".into());
    }
    let sample = root.join("sample.mp4");
    let meta = sample
        .symlink_metadata()
        .map_err(|_| "Fixture unavailable")?;
    if !meta.file_type().is_file() || meta.len() == 0 || meta.len() > MAX_FIXTURE {
        return Err("Fixture unavailable".into());
    }
    let content = media::Engine::new(&root)?
        .call(name, args)
        .and_then(encode_output)?;
    let bytes = serde_json::to_vec(&content).map_err(|_| "Worker output invalid")?;
    if bytes.len() > isolated::MAX_OUTPUT {
        return Err("Worker output too large".into());
    }
    std::io::stdout()
        .lock()
        .write_all(&bytes)
        .map_err(|_| "Worker output failed".into())
}

mod isolated {
    use super::*;
    use std::{
        io::Read,
        process::{Command, Stdio},
        time::{Duration, Instant},
    };
    pub const MAX_OUTPUT: usize = 1024 * 1024;
    const DEADLINE: Duration = Duration::from_secs(5);

    pub fn run_worker(
        fixture: &[u8],
        name: &str,
        args: &Value,
        cancelled: impl Fn() -> bool,
    ) -> Result<Vec<ContentBlock>, String> {
        let staging = stage::Job::new(fixture)?;
        let root = staging.root();
        let mut command =
            Command::new(std::env::current_exe().map_err(|_| "Worker executable unavailable")?);
        command
            .arg("--http-proof-worker")
            .arg(root)
            .arg(name)
            .arg(args.to_string())
            .current_dir(root);
        restrict_environment(&mut command);
        let bytes = run(command, DEADLINE, cancelled)?;
        serde_json::from_slice(&bytes).map_err(|_| "Worker output invalid".into())
    }

    fn restrict_environment(command: &mut Command) {
        command
            .env_clear()
            .env("PATH", "/usr/bin:/bin")
            .env("LANG", "C.UTF-8");
    }

    #[cfg(target_os = "linux")]
    fn run(
        mut command: Command,
        deadline: Duration,
        cancelled: impl Fn() -> bool,
    ) -> Result<Vec<u8>, String> {
        use std::os::unix::process::CommandExt;
        // New process group; timeout/cancel signal covers the worker and its FFmpeg descendants.
        if cancelled() {
            return Err("Worker cancelled".into());
        }
        let mut child = command
            .process_group(0)
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| "Worker spawn failed")?;
        let pgid = child.id() as i32;
        let stdout = child.stdout.take().ok_or("Worker stdout unavailable")?;
        let (tx, rx) = std::sync::mpsc::sync_channel(1);
        let reader = std::thread::spawn(move || {
            let mut out = Vec::new();
            let r = stdout
                .take((MAX_OUTPUT + 1) as u64)
                .read_to_end(&mut out)
                .map(|_| out);
            let _ = tx.send(r);
        });
        let began = Instant::now();
        // Never block waiting for a pipe: a stopped child may retain its write end.
        let mut output = None;
        let result = loop {
            if cancelled() || began.elapsed() >= deadline {
                // The leader has not been reaped here, so its PGID cannot be reused.
                unsafe {
                    libc::kill(-pgid, libc::SIGKILL);
                }
                let _ = child.kill();
                let _ = child.wait();
                break Err(if cancelled() {
                    "Worker cancelled"
                } else {
                    "Worker deadline exceeded"
                }
                .into());
            }
            if output.is_none() {
                match rx.try_recv() {
                    Ok(Ok(bytes)) if bytes.len() <= MAX_OUTPUT => output = Some(bytes),
                    Ok(_) | Err(std::sync::mpsc::TryRecvError::Disconnected) => {
                        unsafe {
                            libc::kill(-pgid, libc::SIGKILL);
                        }
                        let _ = child.kill();
                        let _ = child.wait();
                        break Err("Worker output exceeded limit or failed".into());
                    }
                    Err(std::sync::mpsc::TryRecvError::Empty) => {}
                }
            }
            // Wait for EOF before reaping; until then the identifier stays reserved.
            if let Some(bytes) = output.take() {
                match child.try_wait() {
                    Ok(Some(status)) => {
                        break if status.success() {
                            Ok(bytes)
                        } else {
                            Err("Worker failed".into())
                        };
                    }
                    Ok(None) => output = Some(bytes),
                    Err(_) => {
                        unsafe {
                            libc::kill(-pgid, libc::SIGKILL);
                        }
                        let _ = child.kill();
                        let _ = child.wait();
                        break Err("Worker wait failed".into());
                    }
                }
            }
            std::thread::sleep(Duration::from_millis(5));
        };
        // All normal workers close stdout on exit; error paths kill the group.
        // Do not block indefinitely on a misbehaving escaped descendant; no such
        // executable is available in this restricted proof, but guard the join.
        if reader.is_finished() {
            let _ = reader.join();
        }
        result
    }
    #[cfg(not(target_os = "linux"))]
    fn run(_: Command, _: Duration, _: impl Fn() -> bool) -> Result<Vec<u8>, String> {
        Err("Isolated HTTP proof requires Linux".into())
    }

    #[cfg(all(test, target_os = "linux"))]
    mod tests {
        use super::*;
        fn shell(script: &str) -> Command {
            let mut c = Command::new("/bin/sh");
            c.args(["-c", script]);
            c
        }
        #[test]
        fn worker_environment_is_allowlisted() {
            let mut c = Command::new("/usr/bin/env");
            c.env("MOTION_LOCAL_TOKEN", "synthetic-test-only")
                .env("MOTION_TEST_SENTINEL", "synthetic-test-only");
            restrict_environment(&mut c);
            let v = run(c, Duration::from_secs(2), || false).unwrap();
            let names = String::from_utf8(v)
                .unwrap()
                .lines()
                .map(|line| line.split_once('=').unwrap().0.to_string())
                .collect::<std::collections::BTreeSet<_>>();
            assert_eq!(
                names,
                ["LANG".to_string(), "PATH".to_string()]
                    .into_iter()
                    .collect()
            );
        }
        #[test]
        fn worker_success_and_error() {
            assert_eq!(
                run(shell("printf ok"), Duration::from_secs(1), || false).unwrap(),
                b"ok"
            );
            assert!(run(shell("exit 7"), Duration::from_secs(1), || false).is_err());
        }
        #[test]
        fn worker_timeout_and_cancel() {
            let at = Instant::now();
            assert!(
                run(shell("sleep 30 & wait"), Duration::from_millis(120), || {
                    false
                })
                .unwrap_err()
                .contains("deadline")
            );
            assert!(at.elapsed() < Duration::from_secs(2));
            let at = Instant::now();
            assert!(
                run(shell("sleep 30 & wait"), Duration::from_secs(5), || at
                    .elapsed()
                    > Duration::from_millis(100))
                .unwrap_err()
                .contains("cancelled")
            );
            assert!(at.elapsed() < Duration::from_secs(2));
        }
        #[test]
        fn worker_group_terminated() {
            let nonce = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos();
            let path =
                std::env::temp_dir().join(format!("motion-group-{}-{nonce}", std::process::id()));
            std::fs::create_dir(&path).unwrap();
            let pidfile = path.join("pid");
            let mut c = shell("sleep 30 & echo $! > \"$1\"; wait");
            c.arg("motion-test").arg(&pidfile);
            let err = run(c, Duration::from_millis(300), || false).unwrap_err();
            assert!(err.contains("deadline"));
            let pid: u32 = std::fs::read_to_string(&pidfile)
                .unwrap()
                .trim()
                .parse()
                .unwrap();
            let status = format!("/proc/{pid}/stat");
            let until = Instant::now() + Duration::from_secs(2);
            loop {
                // Z/X is already terminated, even if the container init has not reaped it.
                let running = std::fs::read_to_string(&status)
                    .ok()
                    .and_then(|v| {
                        v.rsplit_once(") ").map(|(_, tail)| {
                            tail.starts_with('S')
                                || tail.starts_with('R')
                                || tail.starts_with('D')
                                || tail.starts_with('T')
                        })
                    })
                    .unwrap_or(false);
                if !running {
                    break;
                }
                assert!(Instant::now() < until, "worker descendant still executing");
                std::thread::sleep(Duration::from_millis(20));
            }
            std::fs::remove_dir_all(&path).unwrap();
        }
        #[test]
        fn worker_output_bound() {
            assert!(
                run(
                    shell("head -c 1048577 /dev/zero"),
                    Duration::from_secs(2),
                    || false
                )
                .unwrap_err()
                .contains("limit")
            );
        }
    }
}

// Linux local proof fixture capture + private per-call staging. Never expose
// the caller's original directory or hardlinked inode to a decoding worker.
#[cfg(target_os = "linux")]
mod stage {
    use super::*;
    use std::{
        fs::{self, DirBuilder, OpenOptions},
        io::{Read, Write},
        os::{
            fd::AsRawFd,
            unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt, PermissionsExt},
        },
        path::Path,
        sync::atomic::{AtomicU64, Ordering},
        time::{SystemTime, UNIX_EPOCH},
    };
    static NEXT: AtomicU64 = AtomicU64::new(0);
    fn identity(m: &fs::Metadata) -> (u64, u64, u64, u64, i64, i64, i64, i64) {
        (
            m.dev(),
            m.ino(),
            m.nlink(),
            m.len(),
            m.mtime(),
            m.mtime_nsec(),
            m.ctime(),
            m.ctime_nsec(),
        )
    }
    pub fn capture(provided: &Path) -> Result<Vec<u8>, String> {
        let dir = OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_DIRECTORY | libc::O_NOFOLLOW | libc::O_CLOEXEC)
            .open(provided)
            .map_err(|_| "Fixture directory unavailable or linked")?;
        let pinned = PathBuf::from(format!("/proc/self/fd/{}", dir.as_raw_fd()));
        let entries = pinned
            .read_dir()
            .and_then(|v| v.collect::<Result<Vec<_>, _>>())
            .map_err(|_| "Fixture directory unavailable")?;
        if entries.len() != 1 || entries[0].file_name() != "sample.mp4" {
            return Err("Fixture directory must contain only sample.mp4".into());
        }
        // O_NONBLOCK prevents waiting on a FIFO swapped into the directory.
        let mut file = OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC)
            .open(pinned.join("sample.mp4"))
            .map_err(|_| "Fixture unavailable or linked")?;
        let before = file.metadata().map_err(|_| "Fixture stat failed")?;
        if !before.is_file()
            || before.nlink() != 1
            || before.len() == 0
            || before.len() > MAX_FIXTURE
        {
            return Err("Synthetic fixture must be a single-link regular file <=100 KB".into());
        }
        let mut data = Vec::with_capacity(before.len() as usize);
        (&mut file)
            .take(MAX_FIXTURE + 1)
            .read_to_end(&mut data)
            .map_err(|_| "Fixture read failed")?;
        let after = file.metadata().map_err(|_| "Fixture stat failed")?;
        if identity(&before) != identity(&after) || data.len() != before.len() as usize {
            return Err("Fixture changed during capture".into());
        }
        Ok(data)
    }
    pub struct Job(PathBuf);
    impl Job {
        pub fn new(data: &[u8]) -> Result<Self, String> {
            if data.is_empty() || data.len() as u64 > MAX_FIXTURE {
                return Err("Invalid staged fixture".into());
            }
            let nonce = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .map_err(|_| "Clock unavailable")?
                .as_nanos();
            // Atomically create an owned, user-only directory. Unique per job;
            // never reuse a caller-controlled path or an existing directory.
            let mut path = None;
            for _ in 0..8 {
                let p = std::env::temp_dir().join(format!(
                    "motion-proof-{}-{nonce}-{}",
                    std::process::id(),
                    NEXT.fetch_add(1, Ordering::Relaxed)
                ));
                match DirBuilder::new().mode(0o700).create(&p) {
                    Ok(()) => {
                        path = Some(p);
                        break;
                    }
                    Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
                    Err(_) => return Err("Private staging unavailable".into()),
                }
            }
            let job = Self(path.ok_or("Could not allocate private staging")?);
            let mut file = OpenOptions::new()
                .write(true)
                .create_new(true)
                .mode(0o400)
                .open(job.0.join("sample.mp4"))
                .map_err(|_| "Staging file unavailable")?;
            file.write_all(data).map_err(|_| "Staging write failed")?;
            file.set_permissions(fs::Permissions::from_mode(0o400))
                .map_err(|_| "Staging permissions failed")?;
            drop(file);
            // Read-only for the worker. A same-UID attacker is not isolated by Unix mode bits.
            fs::set_permissions(&job.0, fs::Permissions::from_mode(0o500))
                .map_err(|_| "Staging permissions failed")?;
            Ok(job)
        }
        pub fn root(&self) -> &Path {
            &self.0
        }
    }
    impl Drop for Job {
        fn drop(&mut self) {
            let _ = fs::set_permissions(&self.0, fs::Permissions::from_mode(0o700));
            let _ = fs::remove_file(self.0.join("sample.mp4"));
            let _ = fs::remove_dir(&self.0);
        }
    }
    #[cfg(test)]
    mod tests {
        use super::*;
        #[test]
        fn stage_is_unique_readonly_and_cleaned() {
            let a = Job::new(b"fixture").unwrap();
            let b = Job::new(b"fixture").unwrap();
            assert_ne!(a.root(), b.root());
            let pa = a.root().to_path_buf();
            let pb = b.root().to_path_buf();
            let ma = fs::metadata(pa.join("sample.mp4")).unwrap();
            let mb = fs::metadata(pb.join("sample.mp4")).unwrap();
            assert_ne!((ma.dev(), ma.ino()), (mb.dev(), mb.ino()));
            assert_eq!(ma.nlink(), 1);
            assert_eq!(ma.mode() & 0o777, 0o400);
            assert_eq!(fs::metadata(&pa).unwrap().mode() & 0o777, 0o500);
            assert_eq!(capture(&pa).unwrap(), b"fixture");
            drop(a);
            drop(b);
            assert!(!pa.exists() && !pb.exists());
        }
    }
}
#[cfg(not(target_os = "linux"))]
mod stage {
    use super::*;
    use std::path::Path;
    pub fn capture(_: &Path) -> Result<Vec<u8>, String> {
        Err("HTTP proof requires Linux".into())
    }
    pub struct Job;
    impl Job {
        pub fn new(_: &[u8]) -> Result<Self, String> {
            Err("HTTP proof requires Linux".into())
        }
        pub fn root(&self) -> &Path {
            Path::new("")
        }
    }
}

// Per-process Linux ceilings inherited by allowed decoder subprocesses.
// These are not cgroups: memory is virtual address space, CPU is per-process,
// and PID/disk-total/network/UID containment is still outside this local proof.
#[cfg(target_os = "linux")]
mod resource_limits {
    const MIB: libc::rlim_t = 1024 * 1024;
    fn bounds() -> [(libc::__rlimit_resource_t, libc::rlim_t, libc::rlim_t); 5] {
        [
            (libc::RLIMIT_CPU, 3, 4),
            (libc::RLIMIT_AS, 1024 * MIB, 1024 * MIB),
            (libc::RLIMIT_NOFILE, 64, 64),
            (libc::RLIMIT_FSIZE, MIB, MIB),
            (libc::RLIMIT_CORE, 0, 0),
        ]
    }
    fn read(resource: libc::__rlimit_resource_t) -> Result<libc::rlimit, String> {
        let mut old = libc::rlimit {
            rlim_cur: 0,
            rlim_max: 0,
        };
        if unsafe { libc::getrlimit(resource, &mut old) } != 0 {
            return Err("Cannot read worker resource cap".into());
        }
        Ok(old)
    }
    pub fn apply() -> Result<(), String> {
        for (resource, soft, hard) in bounds() {
            let old = read(resource)?;
            // Never raise either inherited ceiling. If any cap fails, do not decode.
            let new = libc::rlimit {
                rlim_cur: old.rlim_cur.min(soft).min(old.rlim_max).min(hard),
                rlim_max: old.rlim_max.min(hard),
            };
            if unsafe { libc::setrlimit(resource, &new) } != 0 {
                return Err("Cannot set worker resource cap".into());
            }
        }
        Ok(())
    }
    #[cfg(test)]
    mod tests {
        use super::*;
        use std::{
            fs,
            process::Command,
            time::{SystemTime, UNIX_EPOCH},
        };
        #[test]
        fn limits_child_contract() {
            // Only a dedicated test subprocess lowers its own limits. The unit
            // test runner and actual server are not changed.
            if std::env::var_os("MOTION_LIMITS_TEST_CHILD").is_some() {
                let original = bounds().map(|(r, _, _)| read(r).unwrap());
                apply().unwrap();
                for ((r, soft, hard), old) in bounds().into_iter().zip(original) {
                    let now = read(r).unwrap();
                    assert!(
                        now.rlim_cur <= soft
                            && now.rlim_cur <= old.rlim_cur
                            && now.rlim_max <= hard
                            && now.rlim_max <= old.rlim_max
                    );
                }
                // A real subprocess inherits the limit: writing more than 1MiB
                // to a synthetic file fails and cannot grow past the soft bound.
                let stamp = SystemTime::now()
                    .duration_since(UNIX_EPOCH)
                    .unwrap()
                    .as_nanos();
                let folder = std::env::temp_dir()
                    .join(format!("motion-limits-{}-{stamp}", std::process::id()));
                fs::create_dir(&folder).unwrap();
                let path = folder.join("synthetic.bin");
                let status = Command::new("/usr/bin/dd")
                    .args(["if=/dev/zero", "bs=1048576", "count=2", "status=none"])
                    .arg(format!("of={}", path.display()))
                    .status()
                    .unwrap();
                assert!(!status.success());
                assert!(fs::metadata(&path).unwrap().len() <= MIB);
                fs::remove_file(path).unwrap();
                fs::remove_dir(folder).unwrap();
                // Address-space limit: anonymous *virtual* map of 2 GiB must
                // be refused; this does not allocate or touch 2 GiB RSS.
                let mem=Command::new("/usr/bin/python3").args(["-c", "import mmap,sys;\ntry: mmap.mmap(-1,2*1024**3)\nexcept OSError: sys.exit(0)\nsys.exit(1)"]).status().unwrap();
                assert!(mem.success());
                // FD ceiling inherited by subprocess, using only /dev/null.
                let fd=Command::new("/usr/bin/python3").args(["-c", "import os,errno,sys; a=[]\ntry:\n for i in range(80): a.append(os.open('/dev/null',os.O_RDONLY))\nexcept OSError as e: sys.exit(0 if e.errno==errno.EMFILE else 1)\nsys.exit(1)"]).status().unwrap();
                assert!(fd.success());
                // CPU cap actually terminates a single synthetic CPU-bound child.
                use std::os::unix::process::ExitStatusExt;
                let cpu = Command::new("/bin/sh")
                    .args(["-c", "while :; do :; done"])
                    .status()
                    .unwrap();
                assert!(matches!(
                    cpu.signal(),
                    Some(libc::SIGXCPU) | Some(libc::SIGKILL)
                ));
            } else {
                let status = Command::new(std::env::current_exe().unwrap())
                    .args([
                        "--exact",
                        "http_proof::resource_limits::tests::limits_child_contract",
                        "--nocapture",
                    ])
                    .env("MOTION_LIMITS_TEST_CHILD", "1")
                    .status()
                    .unwrap();
                assert!(status.success());
            }
        }
    }
}
#[cfg(not(target_os = "linux"))]
mod resource_limits {
    pub fn apply() -> Result<(), String> {
        Err("HTTP proof requires Linux".into())
    }
}
