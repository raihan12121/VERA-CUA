//! Strict Rust types for the shared Python/Tauri runtime protocol.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

pub const PROTOCOL_VERSION: u16 = 1;
pub const MAX_FRAME_BYTES: usize = 1_048_576;
pub const MAX_OBSERVATION_BYTES: usize = 65_536;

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
    #[serde(rename = "windows.observe")]
    ObserveWindow,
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
        match &self.method {
            RuntimeMethod::Health | RuntimeMethod::ListWindows => {
                if !self.params.is_empty() {
                    return Err("invalid_params");
                }
            }
            RuntimeMethod::ObserveWindow => {
                if self.params.len() != 1 {
                    return Err("invalid_params");
                }
                let window_id = self.params.get("windowId").and_then(Value::as_str);
                if !window_id.is_some_and(valid_uuid) {
                    return Err("invalid_params");
                }
            }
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
    pub window_id: Option<String>,
    pub title: String,
    pub process_id: Option<u32>,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct WindowsResult {
    pub windows: Vec<WindowSummary>,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct WindowObservationControl {
    #[serde(rename = "ref")]
    pub element_ref: String,
    pub control_type: String,
    pub name: String,
    pub automation_id: String,
    pub enabled: bool,
    pub bounds: String,
    pub value: String,
    pub sensitive: bool,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct WindowObservationResult {
    pub observation_id: String,
    pub title: String,
    pub accessibility_text: String,
    pub controls: Vec<WindowObservationControl>,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(untagged)]
pub enum RuntimeResult {
    Health(RuntimeHealth),
    Windows(WindowsResult),
    Observation(WindowObservationResult),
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
                || windows.windows.iter().any(|window| {
                    window.title.len() > 240
                        || window.process_id == Some(0)
                        || (window.window_id.is_some() && window.process_id.is_none())
                        || window
                            .window_id
                            .as_deref()
                            .is_some_and(|value| !valid_uuid(value))
                })
            {
                return Err("invalid_windows_result");
            }
        }
        if let Some(RuntimeResult::Observation(observation)) = &self.result {
            if observation.observation_id.is_empty()
                || observation.observation_id.len() > 64
                || observation.title.len() > 240
                || observation.accessibility_text.len() > MAX_OBSERVATION_BYTES
                || observation.controls.len() > 120
                || observation.controls.iter().any(|control| {
                    control.element_ref.is_empty()
                        || control.element_ref.len() > 16
                        || control.control_type.is_empty()
                        || control.control_type.len() > 64
                        || control.name.len() > 240
                        || control.automation_id.len() > 120
                        || control.bounds.len() > 120
                        || control.value.len() > 1200
                        || (control.sensitive
                            && (control.name != "[redacted]"
                                || !control.automation_id.is_empty()
                                || control.value != "[redacted]"))
                })
            {
                return Err("invalid_observation_result");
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

fn valid_uuid(value: &str) -> bool {
    value.len() == 36
        && value.bytes().enumerate().all(|(index, byte)| match index {
            8 | 13 | 18 | 23 => byte == b'-',
            _ => byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte),
        })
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
    fn validates_window_observation_identity_parameters() {
        let request: RuntimeRequest = serde_json::from_str(include_str!(
            "../../../../protocol/fixtures/runtime-windows-observe.request.json"
        ))
        .expect("observation request fixture should deserialize");
        assert_eq!(request.method, RuntimeMethod::ObserveWindow);
        request
            .validate()
            .expect("observation identity should validate");

        let invalid: RuntimeRequest = serde_json::from_str(
            r#"{"protocolVersion":1,"kind":"request","requestId":"r1","method":"windows.observe","params":{"windowId":true}}"#,
        )
        .unwrap();
        assert_eq!(invalid.validate(), Err("invalid_params"));
    }

    #[test]
    fn accepts_opaque_window_tokens_without_exposing_native_handles() {
        let response: RuntimeResponse = serde_json::from_str(include_str!(
            "../../../../protocol/fixtures/runtime-windows-list.response.json"
        ))
        .expect("window list response fixture should deserialize");
        response
            .validate_for("test-windows-1")
            .expect("opaque window IDs should validate");
        let serialized = serde_json::to_string(&response).unwrap();
        assert!(!serialized.contains("handle"));
    }

    #[test]
    fn validates_bounded_window_observation_fixture() {
        let response: RuntimeResponse = serde_json::from_str(include_str!(
            "../../../../protocol/fixtures/runtime-windows-observe.response.json"
        ))
        .expect("window observation fixture should deserialize");
        response
            .validate_for("windows-observe-fixture-1")
            .expect("bounded local observation should validate");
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
