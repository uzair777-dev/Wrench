//! Port of `src/wrench/core/lazy_demo.py` (Python 3.15 explicit lazy import
//! demonstration, PEP 810).
//!
//! Rust imports are compile-time, so the `lazy import math/json` declarations
//! have no runtime counterpart; the two functions preserve the actual
//! behavior. `serialize_json` matches Python `json.dumps(dict)` defaults
//! (insertion order via `serde_json`'s `preserve_order`, `", "`/`": "`
//! separators, `ensure_ascii=True`).
//!
//! Known minor formatted difference: Python's float repr uses exponent forms
//! like `1e+20`/`1e-07`; `serde_json::Number`'s Display uses `1e20`/`1e-7`.
//! Non-exponent floats and all other JSON value kinds format identically.

use serde_json::{Map, Value};

use crate::errors::CoreError;

/// Calculate square root using the Rust standard library's `f64::sqrt`.
///
/// Python's `math.sqrt` raises `ValueError("math domain error")` for negative
/// inputs (including negative infinity); preserved here. `NaN` passes through
/// as `NaN`, and `-0.0` stays negative zero, matching `math.sqrt`.
pub fn calculate_square_root(value: f64) -> Result<f64, CoreError> {
    if value < 0.0 {
        return Err(CoreError::ValueError("math domain error".to_string()));
    }
    Ok(value.sqrt())
}

fn encode_json_string(value: &str) -> String {
    let mut out = String::with_capacity(value.len() + 2);
    out.push('"');
    for ch in value.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\u{08}' => out.push_str("\\b"),
            '\u{0c}' => out.push_str("\\f"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            ch if (ch as u32) < 0x20 || (ch as u32) > 0x7e => {
                let code = ch as u32;
                if code <= 0xFFFF {
                    out.push_str(&format!("\\u{code:04x}"));
                } else {
                    let adjusted = code - 0x10000;
                    let high = 0xD800 + (adjusted >> 10);
                    let low = 0xDC00 + (adjusted & 0x3FF);
                    out.push_str(&format!("\\u{high:04x}\\u{low:04x}"));
                }
            }
            ch => out.push(ch),
        }
    }
    out.push('"');
    out
}

fn encode_json_value(value: &Value) -> String {
    match value {
        Value::Null => "null".to_string(),
        Value::Bool(true) => "true".to_string(),
        Value::Bool(false) => "false".to_string(),
        Value::Number(number) => number.to_string(),
        Value::String(string) => encode_json_string(string),
        Value::Array(items) => {
            let encoded: Vec<String> = items.iter().map(encode_json_value).collect();
            format!("[{}]", encoded.join(", "))
        }
        Value::Object(map) => {
            let encoded: Vec<String> = map
                .iter()
                .map(|(key, value)| {
                    format!("{}: {}", encode_json_string(key), encode_json_value(value))
                })
                .collect();
            format!("{{{}}}", encoded.join(", "))
        }
    }
}

/// Serialize a Python-dict-equivalent (`serde_json::Map`) using Python
/// `json.dumps` default formatting.
pub fn serialize_json(data: &Map<String, Value>) -> String {
    encode_json_value(&Value::Object(data.clone()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn square_root_matches_math_sqrt() {
        assert_eq!(calculate_square_root(25.0).unwrap(), 5.0);
        assert_eq!(calculate_square_root(0.0).unwrap(), 0.0);
        assert!((calculate_square_root(2.0).unwrap() - std::f64::consts::SQRT_2).abs() < 1e-15);

        let neg_zero = calculate_square_root(-0.0).unwrap();
        assert_eq!(neg_zero, 0.0);
        assert!(neg_zero.is_sign_negative());

        assert!(calculate_square_root(f64::NAN).unwrap().is_nan());
        assert_eq!(calculate_square_root(f64::INFINITY).unwrap(), f64::INFINITY);
    }

    #[test]
    fn negative_square_root_raises_math_domain_error() {
        match calculate_square_root(-1.0).unwrap_err() {
            CoreError::ValueError(message) => assert_eq!(message, "math domain error"),
            other => panic!("expected ValueError, got {other:?}"),
        }
        match calculate_square_root(f64::NEG_INFINITY).unwrap_err() {
            CoreError::ValueError(message) => assert_eq!(message, "math domain error"),
            other => panic!("expected ValueError, got {other:?}"),
        }
    }

    #[test]
    fn demo_dict_serializes_exactly_like_python_json_dumps() {
        let mut data = Map::new();
        data.insert("wrench".to_string(), json!("lazy_import"));
        data.insert("python".to_string(), json!("3.15"));

        assert_eq!(
            serialize_json(&data),
            r#"{"wrench": "lazy_import", "python": "3.15"}"#
        );
    }

    #[test]
    fn serializes_nested_values_and_escapes_like_python() {
        let mut inner = Map::new();
        inner.insert("x".to_string(), json!(1));
        inner.insert("y".to_string(), json!("é"));

        let mut data = Map::new();
        data.insert("b".to_string(), json!([1, 2.0, true, null]));
        data.insert("a".to_string(), json!("\u{7f}\n\"\\"));
        data.insert("c".to_string(), json!("😀"));
        data.insert("d".to_string(), Value::Object(inner));

        assert_eq!(
            serialize_json(&data),
            r#"{"b": [1, 2.0, true, null], "a": "\u007f\n\"\\", "c": "\ud83d\ude00", "d": {"x": 1, "y": "\u00e9"}}"#
        );
    }

    #[test]
    fn empty_dict_serializes_to_empty_object() {
        assert_eq!(serialize_json(&Map::new()), "{}");
    }
}
