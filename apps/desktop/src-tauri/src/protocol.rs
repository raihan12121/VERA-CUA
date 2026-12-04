//! Strict Rust types for the shared Python/Tauri runtime protocol.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

pub const PROTOCOL_VERSION: u16 = 1;
pub const MAX_FRAME_BYTES: usize = 1_048_576;

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MessageKind {
    Request,
    Response,
    Event,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
pub enum RuntimeMethod {
    #[serde(rename = "runtime.health")]
    Health,
    #[serde(rename = "windows.list")]
    ListWindows,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct RuntimeRequest {
    pub protocol_version: u16,
    pub kind: MessageKind,
    pub request_id: String,
    pub method: RuntimeMethod,
    pub params: Map<String, Value>,
}

impl RuntimeRequest {
    pub fn validate(&self) -> Result<(), &'static str> {
        if self.protocol_version != PROTOCOL_VERSION {
            return Err("unsupported_version");
        }
        if self.kind != MessageKind::Request {
            return Err("invalid_kind");
        }
        if !valid_id(&self.request_id) {
            return Err("invalid_request_id");
        }
        if !self.params.is_empty() {
            return Err("invalid_params");
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RuntimeStatus {
    Ready,
    Degraded,
    ShuttingDown,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RuntimePlatform {
    Windows,
    Linux,
    Macos,
    Other,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct RuntimeHealth {
    pub status: RuntimeStatus,
    pub runtime_version: String,
    pub platform: RuntimePlatform,
    pub desktop_control_enabled: bool,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct WindowSummary {
    pub title: String,
    pub handle: u64,
    pub process_id: Option<u32>,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct WindowsResult {
    pub windows: Vec<WindowSummary>,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(untagged)]
pub enum RuntimeResult {
    Health(RuntimeHealth),
    Windows(WindowsResult),
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct RuntimeError {
    pub code: String,
    pub message: String,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct RuntimeResponse {
    pub protocol_version: u16,
    pub kind: MessageKind,
    pub request_id: Option<String>,
    pub ok: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub result: Option<RuntimeResult>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<RuntimeError>,
}

impl RuntimeResponse {
    pub fn validate_for(&self, expected_request_id: &str) -> Result<(), &'static str> {
        if self.protocol_version != PROTOCOL_VERSION {
            return Err("unsupported_version");
        }
        if self.kind != MessageKind::Response {
            return Err("invalid_kind");
        }
        if self.request_id.as_deref() != Some(expected_request_id) {
            return Err("response_id_mismatch");
        }
        if self.ok != self.result.is_some() || self.ok == self.error.is_some() {
            return Err("invalid_response_shape");
        }
        if let Some(error) = &self.error {
            if !valid_error_code(&error.code) || error.message.len() > 240 {
                return Err("invalid_error");
            }
        }
        if let Some(RuntimeResult::Windows(windows)) = &self.result {
            if windows.windows.len() > 100
                || windows
                    .windows
                    .iter()
                    .any(|window| window.title.len() > 240)
            {
                return Err("invalid_windows_result");
            }
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RunStatus {
    Queued,
    Running,
    Paused,
    AwaitingApproval,
    Completed,
    Failed,
    Stopped,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(tag = "eventType", content = "payload", deny_unknown_fields)]
pub enum RuntimeEventPayload {
    #[serde(rename = "runtime.status")]
    Status { status: RuntimeStatus },
    #[serde(rename = "run.updated")]
    RunUpdated { run_id: String, status: RunStatus },
    #[serde(rename = "approval.required")]
    ApprovalRequired {
        run_id: String,
        approval_id: String,
        summary: String,
    },
    #[serde(rename = "error")]
    Error {
        code: String,
        message: String,
        request_id: Option<String>,
    },
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct RuntimeEvent {
    pub protocol_version: u16,
    pub kind: MessageKind,
    pub event_id: String,
    pub emitted_at: String,
    #[serde(flatten)]
    pub payload: RuntimeEventPayload,
}

impl RuntimeEvent {
    pub fn validate(&self) -> Result<(), &'static str> {
        if self.protocol_version != PROTOCOL_VERSION || self.kind != MessageKind::Event {
            return Err("invalid_event_envelope");
        }
        if !valid_id(&self.event_id) || self.emitted_at.is_empty() || self.emitted_at.len() > 64 {
            return Err("invalid_event_metadata");
        }
        Ok(())
    }
}

fn valid_id(value: &str) -> bool {
    (1..=128).contains(&value.len())
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'.' | b'_' | b':' | b'-'))
}

fn valid_error_code(value: &str) -> bool {
    let mut bytes = value.bytes();
    matches!(bytes.next(), Some(b'a'..=b'z'))
        && value.len() <= 64
        && bytes.all(|byte| byte.is_ascii_lowercase() || byte.is_ascii_digit() || byte == b'_')
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn decodes_shared_health_request_and_response_fixtures() {
        let request: RuntimeRequest = serde_json::from_str(include_str!(
            "../../../../protocol/fixtures/runtime-health.request.json"
        ))
        .expect("health request fixture should deserialize");
        assert_eq!(request.method, RuntimeMethod::Health);
        request.validate().expect("health request should validate");

        let response: RuntimeResponse = serde_json::from_str(include_str!(
            "../../../../protocol/fixtures/runtime-health.response.json"
        ))
        .expect("health response fixture should deserialize");
        response
            .validate_for("test-health-1")
            .expect("health response should match its request");
    }

    #[test]
    fn rejects_extra_fields_and_nonempty_params() {
        let extra_field = r#"{"protocolVersion":1,"kind":"request","requestId":"r1","method":"runtime.health","params":{},"extra":true}"#;
        assert!(serde_json::from_str::<RuntimeRequest>(extra_field).is_err());

        let nonempty_params = r#"{"protocolVersion":1,"kind":"request","requestId":"r1","method":"runtime.health","params":{"shell":"blocked"}}"#;
        let request: RuntimeRequest = serde_json::from_str(nonempty_params).unwrap();
        assert_eq!(request.validate(), Err("invalid_params"));
    }

    #[test]
    fn rejects_mismatched_response_ids_and_shapes() {
        let response: RuntimeResponse = serde_json::from_str(include_str!(
            "../../../../protocol/fixtures/runtime-health.response.json"
        ))
        .unwrap();
        assert_eq!(
            response.validate_for("other-request"),
            Err("response_id_mismatch")
        );

        let both = RuntimeResponse {
            protocol_version: PROTOCOL_VERSION,
            kind: MessageKind::Response,
            request_id: Some("r1".to_owned()),
            ok: true,
            result: response.result,
            error: Some(RuntimeError {
                code: "runtime_error".to_owned(),
                message: "failure".to_owned(),
            }),
        };
        assert_eq!(both.validate_for("r1"), Err("invalid_response_shape"));
    }

    #[test]
    fn decodes_shared_runtime_event_fixture() {
        let event: RuntimeEvent = serde_json::from_str(include_str!(
            "../../../../protocol/fixtures/runtime-status.event.json"
        ))
        .expect("runtime status event fixture should deserialize");
        assert_eq!(
            event.payload,
            RuntimeEventPayload::Status {
                status: RuntimeStatus::Ready
            }
        );
        event.validate().expect("event envelope should validate");
    }
}
