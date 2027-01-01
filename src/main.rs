//! Local MCP server. All protocol traffic is managed by the official rmcp SDK.
#[cfg(feature = "http-proof")]
mod http_proof;
mod knowledge;
mod media;
mod scan_integrity;

use base64::{Engine as _, engine::general_purpose::STANDARD};
use rmcp::{
    ErrorData as McpError, ServerHandler, ServiceExt,
    model::{
        CallToolRequestParams, CallToolResponse, CallToolResult, ContentBlock, Implementation,
        ListToolsResult, PaginatedRequestParams, ServerCapabilities, ServerConfig, Tool,
    },
    service::{RequestContext, RoleServer},
    transport::stdio_pipes,
};
use serde_json::Value;
use std::{path::PathBuf, sync::Arc};
use tokio::sync::Semaphore;

const PNG_SIGNATURE: &[u8] = b"\x89PNG\r\n\x1a\n";
// Leave margin under rmcp's default 16 MiB wire-line limit, including JSON escaping.
const MAX_RESULT_BYTES: usize = 12 * 1024 * 1024;
const MAX_RESULT_BLOCKS: usize = 32;

#[derive(Clone)]
struct Server {
    engine: Arc<media::Engine>,
    tools: Vec<Tool>,
    work_slot: Arc<Semaphore>,
}

impl Server {
    fn new(engine: media::Engine) -> Result<Self, String> {
        let tools: Vec<Tool> = serde_json::from_value(media::tool_list())
            .map_err(|e| format!("invalid internal tool definitions: {e}"))?;
        if tools.is_empty() {
            return Err("no tools registered".into());
        }
        let mut names = std::collections::HashSet::new();
        if tools.iter().any(|tool| !names.insert(tool.name.as_ref())) {
            return Err("duplicate internal tool name".into());
        }
        Ok(Self {
            engine: Arc::new(engine),
            tools,
            work_slot: Arc::new(Semaphore::new(1)),
        })
    }
}

fn tool_failure(message: impl Into<String>) -> CallToolResponse {
    CallToolResult::error(vec![ContentBlock::text(message)]).into()
}

fn encode_output(output: Vec<media::Output>) -> Result<Vec<ContentBlock>, String> {
    if output.len() > MAX_RESULT_BLOCKS {
        return Err("result contains too many content blocks".into());
    }
    let mut total = 0usize;
    let mut blocks = Vec::with_capacity(output.len());
    for block in output {
        match block {
            media::Output::Text(s) => {
                if s.len() > MAX_RESULT_BYTES {
                    return Err("tool output exceeded result size limit".into());
                }
                let encoded_len = serde_json::to_string(&s)
                    .map_err(|_| "could not encode text output")?
                    .len();
                total = total.saturating_add(encoded_len.saturating_add(32));
                if total > MAX_RESULT_BYTES {
                    return Err("tool output exceeded result size limit".into());
                }
                blocks.push(ContentBlock::text(s));
            }
            media::Output::Image(png) => {
                if !png.starts_with(PNG_SIGNATURE) {
                    return Err("internal image is not PNG".into());
                }
                let encoded_len = png.len().div_ceil(3).saturating_mul(4);
                total = total.saturating_add(encoded_len.saturating_add(64));
                if total > MAX_RESULT_BYTES {
                    return Err("tool output exceeded result size limit".into());
                }
                blocks.push(ContentBlock::image(STANDARD.encode(png), "image/png"));
            }
        }
    }
    Ok(blocks)
}

impl ServerHandler for Server {
    fn get_info(&self) -> ServerConfig {
        let mut info = ServerConfig::new(ServerCapabilities::builder().enable_tools().build());
        info.server_info = Implementation::new(env!("CARGO_PKG_NAME"), env!("CARGO_PKG_VERSION"));
        info.instructions = Some("Local video tools scoped to the launch-time --root directory. Use tool descriptions and schemas, inspect actual decoded frames where supported by your client, and treat quantitative analysis as measurements, not semantic interpretation. No remote media downloads.".into());
        info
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
        Ok(ListToolsResult::with_all_items(self.tools.clone()))
    }

    fn get_tool(&self, name: &str) -> Option<Tool> {
        self.tools.iter().find(|t| t.name.as_ref() == name).cloned()
    }

    async fn call_tool(
        &self,
        request: CallToolRequestParams,
        context: RequestContext<RoleServer>,
    ) -> Result<CallToolResponse, McpError> {
        if self.get_tool(&request.name).is_none() {
            return Err(McpError::new(
                rmcp::model::ErrorCode::METHOD_NOT_FOUND,
                "Unknown tool",
                None,
            ));
        }
        // A single worker prevents concurrent tools monopolizing decode/encode resources.
        let permit = match self.work_slot.clone().try_acquire_owned() {
            Ok(permit) => permit,
            Err(_) => {
                return Ok(tool_failure(
                    "Server busy: wait for the current tool to finish.",
                ));
            }
        };
        let engine = self.engine.clone();
        let name = request.name.into_owned();
        let args = Value::Object(request.arguments.unwrap_or_default());
        // SDK cancellation is cooperative: keep the actual request token
        // scoped to this blocking job, even if the async response is dropped.
        // Media checks terminate a running child and prevent pre-commit publish.
        let ct = context.ct;
        let result = tokio::task::spawn_blocking(move || {
            let _permit = permit;
            media::with_cancellation(
                move || ct.is_cancelled(),
                || engine.call(&name, args).and_then(encode_output),
            )
        })
        .await;
        Ok(match result {
            Ok(Ok(content)) => CallToolResult::success(content).into(),
            Ok(Err(err)) => tool_failure(err),
            Err(_) => tool_failure("Media worker failed"),
        })
    }
}

fn parse_root() -> Result<PathBuf, String> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    if args.len() != 2 || args[0] != "--root" {
        return Err("Usage: motion-mcp --root <existing local directory>".into());
    }
    let input = PathBuf::from(&args[1]);
    let root = input
        .canonicalize()
        .map_err(|e| format!("invalid root: {e}"))?;
    if !root.is_dir() {
        return Err("--root must designate an existing directory".into());
    }
    Ok(root)
}

fn main() {
    if let Err(e) = entry() {
        // stdout is reserved for MCP JSON-RPC messages, never diagnostics.
        eprintln!("{e}");
        std::process::exit(1);
    }
}

fn entry() -> Result<(), String> {
    #[cfg(feature = "http-proof")]
    {
        let args: Vec<_> = std::env::args_os().skip(1).collect();
        if args.first().is_some_and(|x| x == "--http-proof-worker") {
            if args.len() != 4 {
                return Err("Invalid worker invocation".into());
            }
            // No Tokio runtime or worker threads are created before resource caps.
            return http_proof::worker_entry(
                PathBuf::from(&args[1]),
                args[2].to_str().ok_or("Invalid worker name")?,
                args[3].to_str().ok_or("Invalid worker arguments")?,
            );
        }
    }
    run()
}

#[tokio::main]
async fn run() -> Result<(), String> {
    #[cfg(feature = "http-proof")]
    {
        let args: Vec<_> = std::env::args_os().skip(1).collect();
        if args.first().is_some_and(|x| x == "--http-proof") {
            if args.len() != 2 {
                return Err("Usage: motion-mcp --http-proof <synthetic fixture directory>".into());
            }
            return http_proof::serve(PathBuf::from(&args[1])).await;
        }
    }
    let root = parse_root()?;
    let engine = media::Engine::new(&root)?;
    let server = Server::new(engine)?;
    let service = server
        .serve(stdio_pipes())
        .await
        .map_err(|e| format!("MCP startup failed: {e}"))?;
    service
        .waiting()
        .await
        .map_err(|e| format!("MCP transport failed: {e}"))?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn text_output_is_serialized() {
        let v = encode_output(vec![media::Output::Text("тест «motion»\n".into())]).unwrap();
        assert_eq!(
            serde_json::to_value(v).unwrap()[0]["text"],
            "тест «motion»\n"
        );
    }
    #[test]
    fn png_blocks_have_mime_and_base64() {
        // Signature only exercises adapter encoding; real media fixtures test full decoding.
        let v = encode_output(vec![media::Output::Image(PNG_SIGNATURE.to_vec())]).unwrap();
        let j = serde_json::to_value(v).unwrap();
        assert_eq!(j[0]["mimeType"], "image/png");
        assert_eq!(
            STANDARD.decode(j[0]["data"].as_str().unwrap()).unwrap(),
            PNG_SIGNATURE
        );
    }
    #[test]
    fn non_png_and_result_limits_fail() {
        assert!(encode_output(vec![media::Output::Image(b"not PNG".to_vec())]).is_err());
        assert!(
            encode_output(
                (0..MAX_RESULT_BLOCKS + 1)
                    .map(|_| media::Output::Text(String::new()))
                    .collect()
            )
            .is_err()
        );
        // Quotes are escaped so wire size is greater than raw text size.
        assert!(
            encode_output(vec![media::Output::Text(
                "\"".repeat(MAX_RESULT_BYTES / 2 + 1)
            )])
            .is_err()
        );
    }
}
