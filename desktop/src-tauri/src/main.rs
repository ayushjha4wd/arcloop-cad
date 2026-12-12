// Arcloop CAD desktop shell: starts the engine sidecar (PyInstaller build of
// `arcloop_cad.app`), waits for /api/health, then points the window at it.
// The shell holds no CAD logic: L1/L2/L3 all live in the engine.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::{sync::Mutex, thread, time::Duration};
use tauri::{Manager, RunEvent};
use tauri_plugin_shell::{process::CommandChild, ShellExt};

struct Engine(Mutex<Option<CommandChild>>);

fn free_port() -> u16 {
    std::net::TcpListener::bind("127.0.0.1:0").and_then(|l| l.local_addr()).map(|a| a.port()).unwrap_or(8765)
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(Engine(Mutex::new(None)))
        .setup(|app| {
            let port = free_port();
            let data = app.path().app_data_dir()?;
            std::fs::create_dir_all(&data).ok();
            let (_rx, child) = app
                .shell()
                .sidecar("arcloop-engine")?
                .env("ARCLOOP_PORT", port.to_string())
                .env("ARCLOOP_WORKDIR", data.to_string_lossy().to_string())
                .spawn()?;
            *app.state::<Engine>().0.lock().unwrap() = Some(child);
            let win = app.get_webview_window("main").unwrap();
            thread::spawn(move || {
                let url = format!("http://127.0.0.1:{port}/api/health");
                for _ in 0..240 {
                    if ureq::get(&url).call().is_ok() {
                        let _ = win.eval(&format!("window.location.replace('http://127.0.0.1:{port}/')"));
                        return;
                    }
                    thread::sleep(Duration::from_millis(250));
                }
                let _ = win.eval("document.body.innerHTML='<h2 style=\"font-family:sans-serif;color:#c00\">Engine failed to start. See logs.</h2>'");
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error building Arcloop CAD")
        .run(|app, ev| {
            if let RunEvent::Exit = ev {
                if let Some(c) = app.state::<Engine>().0.lock().unwrap().take() {
                    let _ = c.kill();
                }
            }
        });
}
