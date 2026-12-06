fn main() {
    println!("cargo:rustc-check-cfg=cfg(brazil_overlay)");
    println!("cargo:rerun-if-env-changed=JL_OVERLAY");
    if std::env::var("JL_OVERLAY").as_deref() == Ok("1") {
        println!("cargo:rustc-cfg=brazil_overlay");
    }
}
