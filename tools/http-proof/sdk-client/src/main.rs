use rmcp::{
    ClientLifecycleMode, ClientServiceExt,
    model::{CallToolRequestParams, ClientConfig, ProtocolVersion},
    transport::{
        StreamableHttpClientTransport, streamable_http_client::StreamableHttpClientTransportConfig,
    },
};
use serde_json::json;
#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let url = std::env::var("MOTION_LOCAL_URL")?;
    let parsed = reqwest::Url::parse(&url)?;
    assert_eq!(parsed.scheme(), "http");
    assert_eq!(parsed.host_str(), Some("127.0.0.1"));
    assert!(parsed.port().is_some());
    assert_eq!(parsed.path(), "/mcp");
    assert!(
        parsed.username().is_empty()
            && parsed.password().is_none()
            && parsed.query().is_none()
            && parsed.fragment().is_none()
    );
    let token = std::env::var("MOTION_LOCAL_TOKEN")?;
    let http = reqwest::Client::builder()
        .no_proxy()
        .timeout(std::time::Duration::from_secs(8))
        .redirect(reqwest::redirect::Policy::none())
        .build()?;
    let transport = StreamableHttpClientTransport::with_client(
        http,
        StreamableHttpClientTransportConfig::with_uri(url).auth_header(token),
    );
    let client = ClientConfig::default()
        .serve_with_lifecycle(
            transport,
            ClientLifecycleMode::Discover {
                preferred_versions: vec![ProtocolVersion::V_2026_07_28],
            },
        )
        .await?;
    let list = client.list_tools(None).await?;
    assert_eq!(list.tools.len(), 2);
    assert!(list.tools.iter().any(|t| t.name == "probe_video"));
    assert!(
        list.tools
            .iter()
            .any(|t| t.name == "search_motion_knowledge")
    );
    let a = client
        .call_tool(
            CallToolRequestParams::new("probe_video")
                .with_arguments(json!({"path":"sample.mp4"}).as_object().unwrap().clone()),
        )
        .await?;
    assert_ne!(a.is_error, Some(true));
    let obj: serde_json::Value =
        serde_json::from_str(&a.content[0].as_text().ok_or("missing text")?.text)?;
    assert_eq!(obj["video"]["width"], 128);
    assert_eq!(obj["duration_s"], 1.0);
    let b = client
        .call_tool(
            CallToolRequestParams::new("search_motion_knowledge")
                .with_arguments(json!({"query":"easing"}).as_object().unwrap().clone()),
        )
        .await?;
    assert_ne!(b.is_error, Some(true));
    assert!(b.content[0].as_text().ok_or("missing text")?.text.len() > 100);
    client.cancel().await?;
    println!("Official rmcp 3.17.1 native client, 2026-07-28 discover/list/probe/search: 4/4 PASS");
    Ok(())
}
