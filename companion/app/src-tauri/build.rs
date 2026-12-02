fn main() {
    // The update channel and build number the workflows build for (core/src/update.rs); unset in a local build.
    println!("cargo:rerun-if-env-changed=TETHER_CHANNEL");
    println!("cargo:rerun-if-env-changed=TETHER_BUILD");
    tauri_build::build()
}
