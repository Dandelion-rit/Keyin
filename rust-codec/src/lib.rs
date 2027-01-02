use bigdecimal::{BigDecimal, RoundingMode, ToPrimitive};
use serde_json::{json, Map, Value};
use std::collections::BTreeMap;
use std::num::NonZeroU64;
use unicode_general_category::{get_general_category, GeneralCategory};

pub type Result<T> = std::result::Result<T, String>;

pub const NEEDS: [&str; 6] = ["food", "sleep", "explore", "social", "task", "intimacy"];

fn normalize_decimal_digit(c: char) -> char {
    if c.is_ascii() || get_general_category(c) != GeneralCategory::DecimalNumber {
        return c;
    }
    // Unicode Nd digits come in contiguous 0..9 sets. Some scripts/styles have
    // adjacent sets (e.g. mathematical digits), so take the position modulo ten.
    let codepoint = u32::from(c);
    let mut first = codepoint;
    while char::from_u32(first - 1)
        .is_some_and(|p| get_general_category(p) == GeneralCategory::DecimalNumber)
    {
        first -= 1;
    }
    char::from_digit((codepoint - first) % 10, 10).unwrap()
}

/// Offsets are whole units, steps in thousandths so even MEL (0.005) is exact.
struct Scalar {
    name: &'static str,
    bits: u32,
    offset: u16,
    step: u16,
}

impl Scalar {
    const fn new(name: &'static str, bits: u32, offset: u16, step: u16) -> Self {
        Self {
            name,
            bits,
            offset,
            step,
        }
    }

    fn real(&self, code: u8) -> f64 {
        f64::from(1000 * u32::from(self.offset) + u32::from(self.step) * u32::from(code)) / 1000.0
    }

    fn quantize(&self, input: &Value) -> Result<u8> {
        let bad = || format!("{} must be a finite decimal", self.name);
        let numeric = match input {
            Value::Number(n) => n.to_string(),
            Value::String(s) => {
                let s: String = s.trim().chars().map(normalize_decimal_digit).collect();
                // Python accepts underscores only between digits when converting to float.
                let b = s.as_bytes();
                if b.iter().enumerate().any(|(i, c)| {
                    *c == b'_'
                        && (i == 0
                            || i + 1 == b.len()
                            || !b[i - 1].is_ascii_digit()
                            || !b[i + 1].is_ascii_digit())
                }) {
                    return Err(bad());
                }
                s.replace('_', "")
            }
            _ => return Err(bad()),
        };
        let approximate: f64 = numeric.parse().map_err(|_| bad())?;
        if !approximate.is_finite() {
            return Err(bad());
        }
        let max = ((1u16 << self.bits) - 1) as u8;
        // Beyond the endpoints, the clamped answer is unambiguous. This also avoids
        // materializing enormous decimal powers for finite inputs like "1e-99999999".
        if approximate <= self.real(0) {
            return Ok(0);
        }
        if approximate >= self.real(max) {
            return Ok(max);
        }

        let value: BigDecimal = numeric.parse().map_err(|_| bad())?;
        let round = |n: BigDecimal| {
            n.with_precision_round(NonZeroU64::new(28).unwrap(), RoundingMode::HalfEven)
        };
        let relative = round(value - BigDecimal::from(self.offset));
        let units = round(relative * 1000 / BigDecimal::from(self.step));
        let half = BigDecimal::new(5.into(), 1);
        // The reference explicitly floors (units + 0.5) in Python's decimal context.
        round(units + half)
            .with_scale_round(0, RoundingMode::Floor)
            .to_u8()
            .ok_or_else(bad)
    }
}

// These groups occur together on the wire, separated by OXY, ADR and the six needs.
const HORMONES: [Scalar; 4] = [
    Scalar::new("da", 5, 0, 2000),
    Scalar::new("ne", 7, 0, 10000),
    Scalar::new("serotonin", 7, 0, 5000),
    Scalar::new("cortisol", 5, 0, 500),
];
const OXY: Scalar = Scalar::new("oxytocin", 6, 0, 200);
const MEL: Scalar = Scalar::new("melatonin", 4, 0, 5);
const VITALS: [Scalar; 6] = [
    Scalar::new("heart_rate", 5, 40, 2000),
    Scalar::new("sbp", 6, 80, 2000),
    Scalar::new("dbp", 6, 40, 1000),
    Scalar::new("blood_glucose", 5, 3, 200),
    Scalar::new("spo2", 3, 93, 1000),
    Scalar::new("uric_acid", 7, 200, 5000),
];

/// Callers may attach metadata to the state object. The reference only reads its
/// known fields, so even an unrepresentable number in unrelated metadata is fine.
pub fn parse_state_json(text: &str) -> Result<Value> {
    let fields: BTreeMap<String, &serde_json::value::RawValue> =
        serde_json::from_str(text).map_err(|e| e.to_string())?;
    let mut state = Map::new();
    for (name, raw) in fields {
        if HORMONES.iter().chain(&VITALS).any(|s| s.name == name)
            || NEEDS.contains(&name.as_str())
            || matches!(
                name.as_str(),
                "oxytocin" | "melatonin" | "adrenaline" | "pressure" | "previous_mark"
            )
        {
            let value = serde_json::from_str(raw.get()).map_err(|e| format!("{name}: {e}"))?;
            state.insert(name, value);
        }
    }
    Ok(Value::Object(state))
}

fn small_integer(input: &Value) -> Option<u8> {
    match input {
        Value::Bool(b) => Some(u8::from(*b)),
        Value::Number(n) => n
            .as_f64()
            .filter(|v| (0.0..=7.0).contains(v) && v.fract() == 0.0)
            .map(|v| v as u8),
        _ => None,
    }
}

struct State {
    hormones: [u8; 4],
    oxy: u8,
    mel: u8,
    adr: u8,
    needs: [u8; 6],
    vitals: [u8; 6],
}

fn quantize_group<const N: usize>(input: &Value, specs: &[Scalar; N]) -> Result<[u8; N]> {
    let mut group = [0; N];
    for (code, spec) in group.iter_mut().zip(specs) {
        *code = spec.quantize(&input[spec.name])?;
    }
    Ok(group)
}

impl State {
    fn parse(input: &Value, overdrive: Option<&str>) -> Result<Self> {
        if !input.is_object() {
            return Err("state must be an object".into());
        }
        let hormones = quantize_group(input, &HORMONES)?;
        let vitals = quantize_group(input, &VITALS)?;
        let oxy = OXY.quantize(&input[OXY.name])?;
        let mel = MEL.quantize(&input[MEL.name])?;
        let adr = small_integer(&input["adrenaline"])
            .filter(|&n| n <= 1)
            .ok_or("adrenaline must be 0 or 1 (JSON booleans are accepted)")?;
        let mut needs = [0; 6];
        for (code, name) in needs.iter_mut().zip(NEEDS) {
            *code = small_integer(&input[name]).filter(|&n| n < 7 || Some(name) == overdrive)
                .ok_or_else(|| format!("{name}: 7 requires an approved Overdrive decision; ordinary levels are 0..6"))?;
        }
        Ok(Self {
            hormones,
            oxy,
            mel,
            adr,
            needs,
            vitals,
        })
    }

    fn checksum(&self, legacy: bool) -> u8 {
        let total: u16 = self
            .hormones
            .iter()
            .chain(&self.needs)
            .chain(&self.vitals)
            .map(|&n| u16::from(n))
            .sum();
        (total
            + u16::from(self.oxy)
            + u16::from(self.mel)
            + u16::from(self.adr)
            + 3
            + u16::from(!legacy)) as u8
    }

    fn values(&self, legacy: bool) -> Value {
        let mut values = Map::new();
        for (spec, code) in HORMONES
            .iter()
            .zip(self.hormones)
            .chain(VITALS.iter().zip(self.vitals))
        {
            values.insert(spec.name.to_owned(), json!(spec.real(code)));
        }
        values.insert(MEL.name.into(), json!(MEL.real(self.mel)));
        let oxytocin = if legacy {
            [1.0, 3.0, 5.0, 8.0][usize::from(self.oxy)]
        } else {
            OXY.real(self.oxy)
        };
        values.insert(OXY.name.into(), json!(oxytocin));
        values.insert("adrenaline".into(), json!(self.adr));
        for (name, n) in NEEDS.iter().zip(self.needs) {
            values.insert((*name).to_owned(), json!(n));
        }
        Value::Object(values)
    }

    fn pack(&self) -> [u8; 12] {
        let mut word = 0u128;
        let mut push = |q: u8, bits: u32| {
            word = (word << bits) | u128::from(q);
        };
        for (spec, q) in HORMONES.iter().zip(self.hormones) {
            push(q, spec.bits);
        }
        push(self.oxy >> 4, 2);
        push(self.mel, MEL.bits);
        push(self.adr, 1);
        for q in self.needs {
            push(q, 3);
        }
        for (spec, q) in VITALS.iter().zip(self.vitals) {
            push(q, spec.bits);
        }
        push(3, 2);
        push(self.checksum(false), 8);
        push(self.oxy & 15, 4);
        push(1, 1);
        word.to_be_bytes()[4..].try_into().unwrap()
    }

    fn unpack(bytes: &[u8; 12]) -> Result<(Self, bool, u8)> {
        let word = bytes
            .iter()
            .fold(0u128, |acc, &b| (acc << 8) | u128::from(b));
        let mut left = 96;
        let mut take = |width: u32| -> u8 {
            left -= width;
            ((word >> left) & ((1 << width) - 1)) as u8
        };
        let hormones = HORMONES.each_ref().map(|s| take(s.bits));
        let high = take(2);
        let mel = take(MEL.bits);
        let adr = take(1);
        let needs = std::array::from_fn(|_| take(3));
        let vitals = VITALS.each_ref().map(|s| take(s.bits));
        let version = take(2);
        let checksum = take(8);
        let low = take(4);
        let legacy = take(1) == 0;
        if version != 3 {
            return Err("version mismatch: expected v3".into());
        }
        if legacy && low != 0 {
            return Err("legacy v3 EXT=0 requires all trailing five bits zero".into());
        }
        // Under EXT=0 this field holds a categorical level, including for checksumming.
        let oxy = if legacy { high } else { high << 4 | low };
        let state = Self {
            hormones,
            oxy,
            mel,
            adr,
            needs,
            vitals,
        };
        if checksum != state.checksum(legacy) {
            return Err("v3 checksum mismatch".into());
        }
        Ok((state, legacy, checksum))
    }

    // Mirror codec.py's display-only decision on the same quantized values.
    fn is_sleepy(&self) -> bool {
        let [_, sleep, explore, social, task, _] = self.needs;
        if sleep <= 1 || sleep >= 5 {
            return sleep >= 5;
        }
        let [da, ne, _, _] = self.hormones;
        let hr = self.vitals[0]; // 40 + 2 * code
        let engaged = task.max(social).max(explore) >= 4;
        let active = [da >= 20, ne >= 23, hr >= 19, engaged]
            .into_iter()
            .filter(|&signal| signal)
            .count()
            >= 2;
        // MEL codes 4 and 10 correspond to 0.020 and 0.050.
        match sleep {
            2 => self.mel >= 10 && da <= 16 && ne <= 20 && hr <= 15 && !engaged,
            3 => self.mel >= 4 && !active,
            _ => self.mel >= 10 || !active, // sleep == 4
        }
    }

    fn cover(&self, context: &Value) -> &'static str {
        let [food, sleep, explore, social, task, intimacy] = self.needs;
        // Compare normalized wire codes; each threshold is exactly representable.
        let [da, ne, serotonin, cortisol] = self.hormones;
        if sleep == 7 {
            return "☾🚨";
        }
        if intimacy == 7 {
            return "💕";
        }
        if ne >= 30 || (self.adr == 1 && ne >= 28) {
            return "⚡⚡";
        }
        if food == 7 {
            return "🍽";
        }
        if explore == 7 {
            return "🧭";
        }
        if social == 7 {
            return "♕✦";
        }
        if task == 7 {
            return "⚙⇈";
        }
        if serotonin <= 20 {
            return "💧";
        }
        if self.adr == 1 || ne >= 26 {
            return "⚡";
        }
        // COR steps are 0.5. The current judgement is never inferred from the previous cover.
        if context["pressure"] == true
            && cortisol >= 13
            && (cortisol >= 16 || was_under_pressure(&context["previous_mark"]))
        {
            return "⇊";
        }
        if self.is_sleepy() {
            return "☾";
        }
        if da >= 20 {
            return "☀";
        }
        if task >= 4 {
            return "⚙";
        }
        if social >= 4 || intimacy >= 3 || self.oxy >= 31 {
            return "♕";
        }
        if social >= 3 {
            return "♪";
        }
        if da <= 16 && ne <= 20 {
            return "✿";
        }
        "❖"
    }
}

pub fn demo() -> Value {
    json!({"da":28,"ne":210,"serotonin":120,"cortisol":4,"oxytocin":4,"melatonin":0.02,
           "adrenaline":0,"food":1,"sleep":1,"explore":2,"social":2,"task":1,"intimacy":1,
           "heart_rate":70,"sbp":112,"dbp":72,"blood_glucose":5,"spo2":98,"uric_acid":300})
}

fn selector(byte: u8) -> char {
    let base = if byte < 16 { 0xfe00 } else { 0xe0100 - 16 };
    char::from_u32(base + u32::from(byte)).unwrap()
}

fn from_selector(c: char) -> Option<u8> {
    let n = u32::from(c);
    match n {
        0xfe00..=0xfe0f => Some((n - 0xfe00) as u8),
        0xe0100..=0xe01ef => Some((n - 0xe0100 + 16) as u8),
        _ => None,
    }
}

pub fn encode(input: &Value, overdrive: Option<&str>) -> Result<Value> {
    let state = State::parse(input, overdrive)?;
    let payload = state.pack();
    let mut mark = state.cover(input).to_owned();
    mark.extend(payload.into_iter().map(selector));
    // Decode through the same full text reader users invoke, including the visible cover.
    let decoded = decode(&mark)?;
    Ok(json!({"mark": mark, "values": state.values(false), "decoded": decoded}))
}

const SINGLE: &str = "⚙♕❖♪☾☀💧✿⇊⚡";
const DOUBLE: &[&str] = &["☾🚨", "♕✦", "⚙⇈"];
const HISTORIC_DOT: &[char] = &[
    '\u{0336}', '\u{0337}', '\u{0338}', '\u{0334}', '\u{0335}', '\u{0305}', '\u{0323}',
];
const HISTORIC_SYMBOL: &[char] = &[
    '\u{20d3}', '\u{0336}', '\u{0304}', '\u{0305}', '\u{030c}', '\u{0326}', '\u{0329}',
];

fn payload(input: &str) -> Result<Value> {
    let mut chars = input.chars();
    let mut bytes = [0; 12];
    let selector_error = "requires exactly 12 selector characters";
    for b in &mut bytes {
        *b = chars.next().and_then(from_selector).ok_or(selector_error)?;
    }
    if chars.next().and_then(from_selector).is_some() {
        return Err(selector_error.into());
    }
    let (state, legacy, checksum) = State::unpack(&bytes)?;
    let mut result = state.values(legacy);
    result["_codec"] = json!({"version":3, "extended":!legacy,"crc":checksum,
        "overdrive":if state.needs.contains(&7) { "unverified" } else { "none" },
        "legacy":legacy, "bytes_hex":format!("{:024x}", bytes.iter().fold(0u128, |n, &b| (n<<8) | u128::from(b)))});
    Ok(result)
}

/// Gather the same combining marks as legacy hosts, in any order, each exactly once.
fn after_combining<'a>(start: &'a str, spec: &[char]) -> Result<&'a str> {
    let mut tail = start;
    let mut seen = 0u8;
    for _ in spec {
        let c = tail.chars().next().ok_or("skeleton mismatch")?;
        let i = spec
            .iter()
            .position(|&expected| expected == c)
            .ok_or("skeleton mismatch")?;
        if seen & (1 << i) != 0 {
            return Err("skeleton mismatch".into());
        }
        seen |= 1 << i;
        tail = &tail[c.len_utf8()..];
    }
    Ok(tail)
}

fn was_under_pressure(mark: &Value) -> bool {
    mark.as_str()
        .and_then(|m| m.strip_prefix('⇊'))
        .filter(|s| s.chars().count() == 12)
        .and_then(|s| payload(s).ok())
        .and_then(|v| v["cortisol"].as_f64())
        .is_some_and(|cor| cor >= 6.5)
}

/// The caller selects one trusted final reply. Never search its body for a fallback.
pub fn resume(text: &str) -> Result<Value> {
    let header = text.split('\n').next().unwrap_or_default().trim();
    let mark = header
        .split_whitespace()
        .next_back()
        .ok_or("missing Keyin header")?;
    let face = header[..header.len() - mark.len()].trim();
    // Match the entire prefix so "> T_T" and ">T_T" remain quotes.
    let paired_eyes = face
        .split_once('_')
        .is_some_and(|(left, right)| left == right && left.chars().count() == 1);
    // Letter-like arms and eyes are valid only as part of a complete face.
    let known_face = matches!(
        face,
        "ヽ(≧▽≦)ﾉ"
            | "٩(ˊᗜˋ*)و"
            | "ᕙ( •̀ ᗜ •́ )ᕗ"
            | "T^T"
            | "ಠ‿ಠ"
            | "o_O"
            | "QwQ"
    );
    if (face.starts_with(char::is_alphanumeric) && !(paired_eyes || known_face))
        || (face.starts_with('>') && face != ">_<")
        || face.starts_with(['》', '\u{60}', '「', '“', '"', '\''])
        || face.chars().filter(|&c| from_selector(c).is_some()).count() >= 12
    {
        return Err("not a Keyin header".into());
    }
    let mut result = decode_at(mark, true)?;
    result["previous_mark"] = json!(mark);
    Ok(result)
}

fn decode_at(start: &str, isolated: bool) -> Result<Value> {
    let c = start.chars().next().ok_or("no core symbol")?;
    let after_first = &start[c.len_utf8()..];
    let tail = match c {
        '●' => after_combining(after_first, HISTORIC_DOT),
        '〄' => after_combining(after_first, HISTORIC_SYMBOL),
        '◙' | '💕' | '🍽' | '🧭' => Ok(after_first),
        c if SINGLE.contains(c) => Ok(DOUBLE
            .iter()
            .find_map(|s| start.strip_prefix(s))
            .or_else(|| after_first.strip_prefix('⚡'))
            .unwrap_or(after_first)),
        _ => return Err("no core symbol".into()),
    }?;
    if isolated && tail.chars().count() != 12 {
        return Err("invalid header length".into());
    }
    payload(tail)
}

pub fn decode(text: &str) -> Result<Value> {
    let mut last_error = String::from("no core symbol");
    // Search from the end. An invalid later mark does not hide an earlier valid one.
    let mut had_error = false;
    for (index, c) in text.char_indices().rev() {
        if !SINGLE.contains(c) && !"●〄◙💕🍽🧭".contains(c) {
            continue;
        }
        let start = &text[index..];
        match decode_at(start, false) {
            Ok(v) => return Ok(v),
            Err(e) if !had_error => {
                last_error = e;
                had_error = true;
            }
            Err(_) => {}
        }
    }
    Err(format!("no valid Keyin v3 mark: {last_error}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn former_mel_boundary_never_changes_an_ordinary_cover() {
        let mut state = State::parse(&demo(), None).unwrap();
        for da in [16, 17, 19, 20] {
            for ne in [20, 21, 22, 23] {
                for hr in [15, 16, 18, 19] {
                    for task in [3, 4] {
                        for sleep in 0..=6 {
                            state.hormones = [da, ne, 40, 6];
                            state.vitals[0] = hr;
                            state.needs = [1, sleep, 2, 2, task, 1];
                            state.mel = 7;
                            let cover = state.cover(&Value::Null);
                            state.mel = 8;
                            assert_eq!(state.cover(&Value::Null), cover);
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn resume_accepts_whole_faces_but_not_quotes() {
        let record = encode(&demo(), None).unwrap();
        let mark = record["mark"].as_str().unwrap();
        for face in [
            "T_T",
            "ಠ_ಠ",
            ">_<",
            "Q_Q",
            "ヽ(≧▽≦)ﾉ",
            "٩(ˊᗜˋ*)و",
            "ᕙ( •̀ ᗜ •́ )ᕗ",
            "T^T",
            "ಠ‿ಠ",
            "o_O",
            "QwQ",
        ] {
            let state = resume(&format!("{face} {mark}")).unwrap();
            assert_eq!(state["previous_mark"], mark);
        }
        for prefix in [
            ">",
            "> T_T",
            ">T_T",
            ">_< text",
            ">ヽ(≧▽≦)ﾉ",
            "ヽ(≧▽≦)ﾉ 引用",
            "QwQx",
            "引用",
            "a_b",
        ] {
            assert!(resume(&format!("{prefix} {mark}\n{mark}")).is_err());
        }
    }

    #[test]
    fn decimal_strings_preserve_half_steps() {
        let glucose = &VITALS[3];
        assert_eq!(glucose.quantize(&json!("3.299999999999999999")).unwrap(), 1);
        assert_eq!(glucose.quantize(&json!("3.3")).unwrap(), 2);
        // Python rounds intermediate operations at 28 significant decimal digits.
        assert_eq!(
            glucose
                .quantize(&json!("3.2999999999999999999999999999999999999"))
                .unwrap(),
            2
        );
        assert_eq!(MEL.quantize(&json!("1e-99999999")).unwrap(), 0);
    }

    #[test]
    fn numeric_strings_accept_decimal_scripts_but_not_numeral_symbols() {
        for text in ["١_۲٣e-१", "１_２.３", "𝟏𝟐.𝟑"] {
            assert_eq!(HORMONES[0].quantize(&json!(text)).unwrap(), 6);
        }
        for text in ["Ⅵ", "³", "１_.２", "０x３"] {
            assert!(HORMONES[0].quantize(&json!(text)).is_err());
        }
    }

    #[test]
    fn legacy_level_and_crc_survive_a_later_broken_mark() {
        let raw = [
            0x71, 0x53, 0x08, 0x50, 0x4a, 0x44, 0xbd, 0x08, 0x15, 0x4a, 0x76, 0xa0,
        ];
        let mut text = "〄".to_owned();
        text.extend(HISTORIC_SYMBOL.iter().rev());
        text.extend(raw.map(selector));
        text.push_str(" ❖");
        let output = decode(&text).unwrap();
        assert_eq!(output["_codec"]["legacy"], true);
        assert_eq!(output["_codec"]["bytes_hex"], "715308504a44bd08154a76a0");
        assert_eq!(output["oxytocin"], 3.0);
    }
}
