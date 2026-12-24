use context_profiler::error::ProfilerError;
use context_profiler::measurement::{ServerCounter, ServerProtocol, TokenCounter};
use serde_json::Value;
use std::fs;
use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::PathBuf;
use std::thread;

fn fixture(relative: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("fixtures")
        .join(relative)
}

fn text_fixture(relative: &str) -> String {
    fs::read_to_string(fixture(relative)).expect("fixture is readable")
}

fn json_fixture(relative: &str) -> Value {
    serde_json::from_str(&text_fixture(relative)).expect("fixture is valid JSON")
}

fn read_request(stream: &mut TcpStream) -> (String, String) {
    let mut data: Vec<u8> = Vec::new();
    let mut chunk = [0u8; 4096];
    let header_end = loop {
        if let Some(position) = data.windows(4).position(|window| window == b"\r\n\r\n") {
            break position;
        }
        let read = stream.read(&mut chunk).expect("request bytes are readable");
        if read == 0 {
            panic!("connection closed before the request headers ended");
        }
        data.extend_from_slice(&chunk[..read]);
    };
    let headers = String::from_utf8_lossy(&data[..header_end]).into_owned();
    let length = headers
        .lines()
        .find_map(|line| {
            let lower = line.to_ascii_lowercase();
            lower.strip_prefix("content-length:").map(|value| {
                value
                    .trim()
                    .parse::<usize>()
                    .expect("content length is numeric")
            })
        })
        .unwrap_or(0);
    let body_start = header_end + 4;
    while data.len() < body_start + length {
        let read = stream.read(&mut chunk).expect("body bytes are readable");
        if read == 0 {
            break;
        }
        data.extend_from_slice(&chunk[..read]);
    }
    let end = (body_start + length).min(data.len());
    let body = String::from_utf8_lossy(&data[body_start..end]).into_owned();
    let request_line = headers.lines().next().unwrap_or("").to_owned();
    (request_line, body)
}

fn respond(stream: &mut TcpStream, body: &str) {
    let head = format!(
        "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
        body.len()
    );
    stream
        .write_all(head.as_bytes())
        .expect("response head is written");
    stream
        .write_all(body.as_bytes())
        .expect("response body is written");
    stream.flush().expect("response is flushed");
}

fn spawn_server(responses: Vec<String>) -> (String, thread::JoinHandle<Vec<(String, String)>>) {
    let listener = TcpListener::bind("127.0.0.1:0").expect("loopback port is available");
    let address = listener.local_addr().expect("listener has an address");
    let handle = thread::spawn(move || {
        let mut seen = Vec::new();
        for response in responses {
            let (mut stream, _) = listener.accept().expect("client connects");
            let exchange = read_request(&mut stream);
            respond(&mut stream, &response);
            seen.push(exchange);
        }
        seen
    });
    (format!("http://{address}"), handle)
}

#[test]
fn llamacpp_adapter_checks_the_model_and_sends_the_fixture_payload() {
    let text = json_fixture("tokenizer/input.json")["text"]
        .as_str()
        .expect("input text")
        .to_owned();
    let (base, handle) = spawn_server(vec![
        text_fixture("tokenizer/llamacpp/models_response.json"),
        text_fixture("tokenizer/llamacpp/tokenize_response.json"),
    ]);
    let counter =
        ServerCounter::connect(ServerProtocol::LlamaCpp, &base, "fixture-model").expect("connects");
    let count = counter.count(&text).expect("counts");
    let seen = handle.join().expect("server finishes");
    assert_eq!(count, 4);
    assert!(seen[0].0.starts_with("GET /v1/models"), "{}", seen[0].0);
    assert!(seen[1].0.starts_with("POST /tokenize"), "{}", seen[1].0);
    let payload: Value = serde_json::from_str(&seen[1].1).expect("payload is JSON");
    assert_eq!(
        payload,
        json_fixture("tokenizer/llamacpp/tokenize_request.json")
    );
}

#[test]
fn vllm_adapter_checks_the_model_and_sends_the_fixture_payload() {
    let text = json_fixture("tokenizer/input.json")["text"]
        .as_str()
        .expect("input text")
        .to_owned();
    let (base, handle) = spawn_server(vec![
        text_fixture("tokenizer/vllm/models_response.json"),
        text_fixture("tokenizer/vllm/tokenize_response.json"),
    ]);
    let counter =
        ServerCounter::connect(ServerProtocol::Vllm, &base, "fixture-model").expect("connects");
    let count = counter.count(&text).expect("counts");
    let seen = handle.join().expect("server finishes");
    assert_eq!(count, 4);
    assert!(seen[0].0.starts_with("GET /v1/models"), "{}", seen[0].0);
    assert!(seen[1].0.starts_with("POST /tokenize"), "{}", seen[1].0);
    let payload: Value = serde_json::from_str(&seen[1].1).expect("payload is JSON");
    assert_eq!(
        payload,
        json_fixture("tokenizer/vllm/tokenize_request.json")
    );
}

#[test]
fn unserved_model_is_refused_before_any_count_is_requested() {
    let (base, handle) = spawn_server(vec![text_fixture(
        "tokenizer/llamacpp/models_other_model.json",
    )]);
    let result = ServerCounter::connect(ServerProtocol::LlamaCpp, &base, "fixture-model");
    handle.join().expect("server finishes");
    match result {
        Err(ProfilerError::ModelNotServed { .. }) => {}
        Err(other) => panic!("unexpected error: {other}"),
        Ok(_) => panic!("an unserved model was accepted"),
    }
}
