use keyin_codec::{decode, demo, encode, parse_state_json, resume, NEEDS};
use serde_json::Value;
use std::env;
use std::io::{self, Read, Write};
use std::process::ExitCode;

const USAGE: &str = "Usage: keyin-codec <demo|encode|decode|resume> [--overdrive NEED --reason TEXT]\n\nUse UTF-8 stdin for state JSON (encode), mark text (decode) or one trusted final reply header (resume).\nAll commands print JSON to standard output. The codec does not write files.";

struct Args {
    command: String,
    overdrive: Option<String>,
    reason: Option<String>,
}

fn arguments() -> Result<Option<Args>, String> {
    let mut command = None;
    let mut overdrive = None;
    let mut reason = None;
    let mut positional_only = false;
    let mut args = env::args().skip(1);
    while let Some(arg) = args.next() {
        if !positional_only {
            if matches!(arg.as_str(), "--help" | "-h") {
                return Ok(None);
            }
            if arg == "--" {
                positional_only = true;
                continue;
            }
            let (key, inline) = arg
                .split_once('=')
                .map_or((arg.as_str(), None), |(key, val)| (key, Some(val)));
            if matches!(key, "--overdrive" | "--reason") {
                let value = inline
                    .map(str::to_owned)
                    .or_else(|| args.next().filter(|s| !s.starts_with("--")))
                    .ok_or_else(|| format!("{key} requires a value"))?;
                if key == "--reason" {
                    // Python str.strip also counts the four ASCII information separators.
                    let reason_text = value.trim_matches(|c: char| {
                        c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)
                    });
                    reason = Some(reason_text.to_owned());
                } else if NEEDS.contains(&value.as_str()) {
                    overdrive = Some(value);
                } else {
                    return Err(format!("unknown Overdrive need: {value}"));
                }
                continue;
            }
        }
        if command.is_some() || !matches!(arg.as_str(), "demo" | "encode" | "decode" | "resume") {
            return Err(format!("unexpected argument: {arg}"));
        }
        command = Some(arg);
    }
    let command = command.ok_or("supply one of demo, encode, decode or resume")?;
    let reason = reason.filter(|s| !s.is_empty());
    if overdrive.is_some() != reason.is_some() {
        return Err("--overdrive and a nonempty --reason must be supplied together".into());
    }
    if command != "encode" && overdrive.is_some() {
        return Err("Overdrive applies only to encode".into());
    }
    Ok(Some(Args {
        command,
        overdrive,
        reason,
    }))
}

fn stdin_text() -> Result<String, String> {
    let mut s = String::new();
    io::stdin()
        .read_to_string(&mut s)
        .map_err(|e| e.to_string())?;
    Ok(s)
}

fn run(args: &Args) -> Result<Value, String> {
    match args.command.as_str() {
        "decode" => decode(&stdin_text()?),
        "resume" => resume(&stdin_text()?),
        "demo" => encode(&demo(), None),
        _ => {
            let input = parse_state_json(&stdin_text()?)?;
            let mut output = encode(&input, args.overdrive.as_deref())?;
            if let Some(reason) = &args.reason {
                output["overdrive_reason"] = Value::String(reason.clone());
            }
            Ok(output)
        }
    }
}

fn main() -> ExitCode {
    let args = match arguments() {
        Ok(Some(args)) => args,
        Ok(None) => {
            println!("keyin-codec {}\n{USAGE}", env!("CARGO_PKG_VERSION"));
            return ExitCode::SUCCESS;
        }
        Err(e) => {
            eprintln!("keyin: {e}\n{USAGE}");
            return ExitCode::from(2);
        }
    };
    match run(&args) {
        Ok(result) => {
            if let Some(need) = &args.overdrive {
                if result["values"][need] != 7 {
                    eprintln!("keyin: --overdrive must name the need at level 7");
                    return ExitCode::from(2);
                }
            }
            let mut output = io::stdout().lock();
            if let Err(e) = writeln!(output, "{result}").and_then(|_| output.flush()) {
                eprintln!("keyin: {e}");
                return ExitCode::FAILURE;
            }
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("keyin: {e}");
            ExitCode::FAILURE
        }
    }
}
