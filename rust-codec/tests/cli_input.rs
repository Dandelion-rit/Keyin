use std::io::Write;
use std::process::{Command, Output, Stdio};

fn encode(input: &str, args: &[&str]) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_keyin-codec"))
        .arg("encode")
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(input.as_bytes())
        .unwrap();
    child.wait_with_output().unwrap()
}

#[test]
fn ascii_information_separators_do_not_justify_overdrive() {
    for reason in ["\u{1c}", "\u{1d}", "\u{1e}", "\u{1f}"] {
        // Argument errors exit before the CLI reads stdin.
        let output = encode("", &["--overdrive", "food", "--reason", reason]);
        assert_eq!(output.status.code(), Some(2));
        assert!(output.stdout.is_empty());
    }
}

#[test]
fn unused_metadata_can_contain_an_oversized_number() {
    let state = keyin_codec::demo().to_string();
    let with_extra = state.replacen('{', "{\"other\":{\"nested\":1e400},", 1);
    let with_overflow = state.replace("\"da\":28", "\"da\":1e400");
    assert_ne!(state, with_overflow);
    let expected = encode(&state, &[]);
    let extra = encode(&with_extra, &[]);
    assert!(extra.status.success() && expected.status.success());
    assert_eq!(extra.stdout, expected.stdout);
    let overflow = encode(&with_overflow, &[]);
    assert!(!overflow.status.success());
    assert!(overflow.stdout.is_empty());
}
