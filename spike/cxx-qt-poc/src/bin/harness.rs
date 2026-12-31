//! Phase 0 cxx-qt spike: standalone native Qt harness for the `CIIconWidget`
//! state shape.
//!
//! `CiiIconStatus` mirrors the state consumed by the real Python
//! `CIIconWidget`: a normalized `state` string and a human-readable
//! `description`, both carried in a single `status` `QVariantMap` property
//! with the keys `state` and `description` (matching `CIStatus`). Writing the
//! property emits its Qt NOTIFY signal `statusChanged` (`status_changed` on
//! the Rust side) — one Q_PROPERTY, one signal.
//!
//! The two invokables exist only to drive the cross-thread test harness:
//! `start_stress_test` spawns a background Rust thread that queues property
//! mutations onto the QObject's Qt thread via `CxxQtThread::queue`, and
//! `join_stress_test` joins that worker once the Qt harness has drained the
//! queued events.
//!
//! The Qt UI surface (a `QLabel` using `QApplication` and the `offscreen` QPA
//! platform) lives in `harness_cpp.cpp`. cxx-qt-lib 0.10.0 has no
//! Widgets/QApplication bindings, so a tiny C++ helper compiled by
//! `cxx-qt-build` owns the Qt event loop while Rust owns the QObject state and
//! the cross-thread queueing logic in this file.

use std::pin::Pin;
use std::thread::JoinHandle;

use cxx_qt::{CxxQtType, Threading};
use cxx_qt_lib::{QMap, QMapPair_QString_QVariant, QString, QVariant};

#[cxx_qt::bridge(namespace = "wrench::spike")]
mod ffi {
    #[namespace = ""]
    unsafe extern "C++" {
        include!("cxx-qt-lib/qmap.h");
        type QMap_QString_QVariant = cxx_qt_lib::QMap<cxx_qt_lib::QMapPair_QString_QVariant>;
    }

    unsafe extern "C++" {
        include!("wrench-cxx-qt-poc/harness_ffi.h");
        fn run_harness(iterations: i32) -> i32;
    }

    unsafe extern "RustQt" {
        #[qobject]
        #[qproperty(QMap_QString_QVariant, status)]
        type CiiIconStatus = super::CiiIconStatusRust;

        #[qinvokable]
        fn start_stress_test(self: Pin<&mut CiiIconStatus>, iterations: i32);

        #[qinvokable]
        fn join_stress_test(self: Pin<&mut CiiIconStatus>);
    }

    impl cxx_qt::Threading for CiiIconStatus {}
}

const CI_STATES: [&str; 4] = ["success", "failure", "pending", "unknown"];

/// Rust backing state for the `CiiIconStatus` QObject.
pub struct CiiIconStatusRust {
    /// Mirrors of `CIStatus.state` and `CIStatus.description` under the keys
    /// `state` and `description`. The default matches `CIIconWidget(None)`
    /// (`CI_STATUS_CONFIG["unknown"]`).
    status: QMap<QMapPair_QString_QVariant>,
    worker: Option<JoinHandle<()>>,
}

impl Default for CiiIconStatusRust {
    fn default() -> Self {
        Self {
            status: status_map("unknown", ""),
            worker: None,
        }
    }
}

fn status_map(state: &str, description: &str) -> QMap<QMapPair_QString_QVariant> {
    let mut map = QMap::default();
    map.insert(QString::from("state"), QVariant::from(&QString::from(state)));
    map.insert(
        QString::from("description"),
        QVariant::from(&QString::from(description)),
    );
    map
}

impl ffi::CiiIconStatus {
    /// Direct analog of the real async CI fetch: a non-Qt Rust thread produces
    /// updates, then hands each one to the QObject's thread through
    /// `CxxQtThread::queue` (a queued invocation on the Qt event loop). The
    /// property write and `statusChanged` emission therefore happen on the Qt
    /// main thread, never on the worker thread.
    fn start_stress_test(mut self: Pin<&mut Self>, iterations: i32) {
        if let Some(previous) = self.as_mut().rust_mut().worker.take() {
            let _ = previous.join();
        }

        let qt_thread = self.qt_thread();
        let count = iterations.max(0) as usize;

        let worker = std::thread::spawn(move || {
            for i in 1..=count {
                let state = CI_STATES[i % CI_STATES.len()];
                let description = format!("stress {i}/{count} state {state}");

                // Safe cross-thread handoff: cxx-qt queues the closure onto the
                // QObject's Qt thread (the Qt main thread in this harness).
                let queued = qt_thread.queue(move |qobject| {
                    qobject.set_status(status_map(state, &description));
                });

                if queued.is_err() {
                    // The QObject was destroyed; nothing left to update.
                    break;
                }
            }
        });

        self.rust_mut().worker = Some(worker);
    }

    /// Join the background thread once the Qt event loop has processed every
    /// queued update. Kept separate from `statusChanged` so the QObject keeps
    /// exactly one signal.
    fn join_stress_test(self: Pin<&mut Self>) {
        if let Some(worker) = self.rust_mut().worker.take() {
            worker.join().expect("stress worker thread panicked");
        }
    }
}

const DEFAULT_STRESS_ITERATIONS: i32 = 2000;

fn main() {
    let iterations = match std::env::args().nth(1) {
        Some(arg) => match arg.parse::<i32>() {
            Ok(count) if count > 0 => count,
            _ => {
                eprintln!(
                    "ci_status_harness: usage: ci_status_harness [iterations] \
                     (iterations must be a positive integer)"
                );
                std::process::exit(2);
            }
        },
        None => DEFAULT_STRESS_ITERATIONS,
    };

    let exit_code = ffi::run_harness(iterations);
    std::process::exit(exit_code);
}
