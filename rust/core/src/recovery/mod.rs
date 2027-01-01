//! Port of `src/wrench/core/recovery/` — Step 2.1 ports only
//! `recovery/transaction.py` so far. The other recovery modules
//! (`classifier.py`, `process_guard.py`, `sweeper.py`, `actions.py`,
//! `disaster_recovery.py`) and `recovery/__init__.py`'s remaining exports are
//! Step 5.2 and will be added here.

pub mod transaction;

pub use transaction::{workspace_transaction, workspace_transaction_named, WorkspaceTransaction};
