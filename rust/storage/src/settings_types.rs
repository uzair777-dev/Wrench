//! Port of `src/wrench/storage/settings_types.py` (step 4.1 — ported first as
//! the simplest file, per the plan's own ordering).
//!
//! Python's `SettingType`/`SettingScope`/`SettingTier` are `(str, Enum)` —
//! their *value* is the wire/storage string (e.g. `SettingType.BOOL.value ==
//! "bool"`). `as_str()`/`Display`/`from_str()` below mirror that: a Rust
//! enum variant plus its canonical string, both directions, matching
//! Python's native "str-backed enum" round-trip.

use std::fmt;
use std::str::FromStr;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum SettingType {
    Bool,
    Int,
    Str,
    Choice,
    Path,
}

impl SettingType {
    pub fn as_str(self) -> &'static str {
        match self {
            SettingType::Bool => "bool",
            SettingType::Int => "int",
            SettingType::Str => "str",
            SettingType::Choice => "choice",
            SettingType::Path => "path",
        }
    }
}

impl fmt::Display for SettingType {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

impl FromStr for SettingType {
    type Err = String;
    fn from_str(s: &str) -> Result<Self, Self::Err> {
        match s {
            "bool" => Ok(SettingType::Bool),
            "int" => Ok(SettingType::Int),
            "str" => Ok(SettingType::Str),
            "choice" => Ok(SettingType::Choice),
            "path" => Ok(SettingType::Path),
            other => Err(format!("unknown SettingType: {other:?}")),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum SettingScope {
    GlobalOnly,
    RepoOverridable,
}

impl SettingScope {
    pub fn as_str(self) -> &'static str {
        match self {
            SettingScope::GlobalOnly => "global_only",
            SettingScope::RepoOverridable => "repo_overridable",
        }
    }
}

impl fmt::Display for SettingScope {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

impl FromStr for SettingScope {
    type Err = String;
    fn from_str(s: &str) -> Result<Self, Self::Err> {
        match s {
            "global_only" => Ok(SettingScope::GlobalOnly),
            "repo_overridable" => Ok(SettingScope::RepoOverridable),
            other => Err(format!("unknown SettingScope: {other:?}")),
        }
    }
}

/// Matches Python's `scope: SettingScope = SettingScope.REPO_OVERRIDABLE`.
impl Default for SettingScope {
    fn default() -> Self {
        SettingScope::RepoOverridable
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum SettingTier {
    Normal,
    Advanced,
}

impl SettingTier {
    pub fn as_str(self) -> &'static str {
        match self {
            SettingTier::Normal => "normal",
            SettingTier::Advanced => "advanced",
        }
    }
}

impl fmt::Display for SettingTier {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

impl FromStr for SettingTier {
    type Err = String;
    fn from_str(s: &str) -> Result<Self, Self::Err> {
        match s {
            "normal" => Ok(SettingTier::Normal),
            "advanced" => Ok(SettingTier::Advanced),
            other => Err(format!("unknown SettingTier: {other:?}")),
        }
    }
}

/// Matches Python's `tier: SettingTier = SettingTier.ADVANCED`.
impl Default for SettingTier {
    fn default() -> Self {
        SettingTier::Advanced
    }
}

/// Port of Python's `default: Any` (and the string elements of `choices`).
/// Checked directly against the real `settings_defaults.py` (not assumed):
/// every entry's `default` is a plain `bool`, `int`, or `str` — this is a
/// closed enum over exactly those, not an open `Any`.
#[derive(Debug, Clone, PartialEq)]
pub enum SettingValue {
    Bool(bool),
    Int(i64),
    Str(String),
}

/// Port of `SettingSpec` (`@dataclass(frozen=True)`).
#[derive(Debug, Clone)]
pub struct SettingSpec {
    pub key: String,
    pub category: String,
    pub label: String,
    pub description: String,
    pub setting_type: SettingType,
    pub default: SettingValue,
    pub scope: SettingScope,
    pub choices: Vec<String>,
    pub min_value: Option<i64>,
    pub max_value: Option<i64>,
    pub parent_toggle_key: Option<String>,
    pub tier: SettingTier,
    pub requires_restart: bool,
}

impl SettingSpec {
    /// Constructor covering the required fields, with every optional field
    /// at Python's own dataclass default — mirrors how most real entries in
    /// `settings_defaults.py` only set a handful of fields. Builder-style
    /// `.with_*` methods below cover the rest, in place of Python's keyword
    /// arguments.
    pub fn new(
        key: impl Into<String>,
        category: impl Into<String>,
        label: impl Into<String>,
        description: impl Into<String>,
        setting_type: SettingType,
        default: SettingValue,
    ) -> Self {
        Self {
            key: key.into(),
            category: category.into(),
            label: label.into(),
            description: description.into(),
            setting_type,
            default,
            scope: SettingScope::default(),
            choices: Vec::new(),
            min_value: None,
            max_value: None,
            parent_toggle_key: None,
            tier: SettingTier::default(),
            requires_restart: false,
        }
    }

    pub fn with_scope(mut self, scope: SettingScope) -> Self {
        self.scope = scope;
        self
    }

    pub fn with_choices(mut self, choices: impl IntoIterator<Item = impl Into<String>>) -> Self {
        self.choices = choices.into_iter().map(Into::into).collect();
        self
    }

    pub fn with_min_value(mut self, min_value: i64) -> Self {
        self.min_value = Some(min_value);
        self
    }

    pub fn with_max_value(mut self, max_value: i64) -> Self {
        self.max_value = Some(max_value);
        self
    }

    pub fn with_parent_toggle_key(mut self, key: impl Into<String>) -> Self {
        self.parent_toggle_key = Some(key.into());
        self
    }

    pub fn with_tier(mut self, tier: SettingTier) -> Self {
        self.tier = tier;
        self
    }

    pub fn with_requires_restart(mut self, requires_restart: bool) -> Self {
        self.requires_restart = requires_restart;
        self
    }
}

/// Port of `SettingDelta` (`@dataclass(frozen=True)`).
#[derive(Debug, Clone)]
pub struct SettingDelta {
    pub change_id: i64,
    pub timestamp: String,
    pub repo_path: Option<String>,
    pub key: String,
    pub old_value: SettingValue,
    pub new_value: SettingValue,
    pub undone: bool,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn setting_type_round_trips_through_its_wire_string() {
        for t in [
            SettingType::Bool,
            SettingType::Int,
            SettingType::Str,
            SettingType::Choice,
            SettingType::Path,
        ] {
            assert_eq!(SettingType::from_str(t.as_str()).unwrap(), t);
        }
    }

    #[test]
    fn scope_and_tier_defaults_match_python_dataclass_defaults() {
        assert_eq!(SettingScope::default(), SettingScope::RepoOverridable);
        assert_eq!(SettingTier::default(), SettingTier::Advanced);
    }

    #[test]
    fn setting_spec_builder_matches_a_real_defaults_entry() {
        // Mirrors `merge.default_strategy` from settings_defaults.py.
        let spec = SettingSpec::new(
            "merge.default_strategy",
            "Diff & Merge",
            "Default Merge Strategy",
            "Fast-forward strategy applied when merging branches.",
            SettingType::Choice,
            SettingValue::Str("merge".into()),
        )
        .with_choices(["merge", "ff-only", "no-ff"])
        .with_tier(SettingTier::Normal);

        assert_eq!(spec.choices, vec!["merge", "ff-only", "no-ff"]);
        assert_eq!(spec.tier, SettingTier::Normal);
        assert_eq!(spec.scope, SettingScope::RepoOverridable); // untouched default
    }
}
