fn main() {
    cxx_qt_build::CxxQtBuilder::new()
        .qt_module("Gui")
        .qt_module("Widgets")
        .file("src/lib.rs")
        .file("src/bin/harness.rs")
        .cpp_file("src/bin/harness_cpp.cpp")
        .include_dir("src/bin")
        .build();

    // Cargo does not propagate a build script's `rustc-link-lib` directives to
    // a `[[bin]]` target when the package's `[lib]` is built only as
    // cdylib/staticlib (no rlib). Without these link args the harness binary
    // never links the cxx-qt generated C++ archive. Pass them to the harness
    // binary explicitly; the lib target keeps using the normal build-script
    // link directives.
    let out_dir = std::env::var("OUT_DIR").expect("OUT_DIR not set");
    let crate_name = std::env::var("CARGO_PKG_NAME").expect("CARGO_PKG_NAME not set");
    let crate_ident = crate_name.replace('-', "_");
    let link_args = [
        format!("{out_dir}/lib{crate_name}-cxxqt-generated.a"),
        "-Wl,--whole-archive".to_owned(),
        format!("{out_dir}/libcxx-qt-call-init-crate_{crate_ident}.a"),
        "-Wl,--no-whole-archive".to_owned(),
        "-lQt6Widgets".to_owned(),
        "-lQt6Gui".to_owned(),
        "-lQt6Core".to_owned(),
        "-lstdc++".to_owned(),
    ];
    for arg in link_args {
        println!("cargo::rustc-link-arg-bin=ci_status_harness={arg}");
    }
}
