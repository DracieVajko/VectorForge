//! Saving finished artwork.
//!
//! The window can only choose a file name and one of a few harmless file
//! types. The folder comes from the system's save dialog or is the user's
//! Downloads folder, and an existing file is replaced only after the dialog
//! asked for it.

use std::path::{Path, PathBuf};

use base64::Engine as _;
use tauri::Manager;
use tauri_plugin_dialog::DialogExt;

const EXTENSIONS: [&str; 6] = ["svg", "pdf", "eps", "png", "html", "jsonl"];

/// A file name without folders or characters some system refuses.
fn safe_name(name: &str, extension: &str) -> String {
    let stem: String = name
        .chars()
        .map(|c| match c {
            '/' | '\\' | ':' | '*' | '?' | '"' | '<' | '>' | '|' => '-',
            c if c.is_control() => '-',
            c => c,
        })
        .take(100)
        .collect();
    let stem = stem.trim_matches(|c: char| c == '.' || c.is_whitespace());
    let stem = if stem.is_empty() { "VectorForge" } else { stem };
    format!("{stem}.{extension}")
}

/// `name.svg`, or `name (2).svg` and so on when it is taken.
fn free_path(folder: &Path, file_name: &str) -> PathBuf {
    let (stem, extension) = file_name.rsplit_once('.').unwrap_or((file_name, ""));
    let mut path = folder.join(file_name);
    let mut number = 2;
    while path.exists() {
        path = folder.join(format!("{stem} ({number}).{extension}"));
        number += 1;
    }
    path
}

/// Write `data`; returns the path, or `None` when the user cancelled.
pub fn save(
    window: &tauri::Window,
    name: &str,
    extension: &str,
    data: &str,
    title: &str,
    ask: bool,
) -> Result<Option<PathBuf>, String> {
    if !EXTENSIONS.contains(&extension) {
        return Err(format!("file type {extension:?} is not allowed"));
    }
    let bytes = base64::engine::general_purpose::STANDARD
        .decode(data)
        .map_err(|error| error.to_string())?;
    let file_name = safe_name(name, extension);
    let path = if ask {
        let chosen = window
            .dialog()
            .file()
            .set_parent(window)
            .set_title(title)
            .set_file_name(&file_name)
            .add_filter(extension.to_uppercase(), &[extension])
            .blocking_save_file();
        match chosen {
            Some(path) => path.into_path().map_err(|error| error.to_string())?,
            None => return Ok(None),
        }
    } else {
        let folder = window
            .path()
            .download_dir()
            .map_err(|error| error.to_string())?;
        std::fs::create_dir_all(&folder).map_err(|error| error.to_string())?;
        free_path(&folder, &file_name)
    };
    std::fs::write(&path, bytes).map_err(|error| format!("{}: {error}", path.display()))?;
    Ok(Some(path))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn names_cannot_leave_the_folder() {
        assert_eq!(safe_name("logo", "svg"), "logo.svg");
        assert_eq!(safe_name("Ľúbivé logo č. 1", "pdf"), "Ľúbivé logo č. 1.pdf");
        assert_eq!(safe_name("../../evil", "svg"), "-..-evil.svg");
        assert_eq!(safe_name("C:\\x\u{0}", "svg"), "C--x-.svg");
        assert_eq!(safe_name(" .. ", "svg"), "VectorForge.svg");
    }

    #[test]
    fn existing_files_are_kept() {
        let folder = std::env::temp_dir().join(format!("vf-files-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        assert_eq!(free_path(&folder, "a.svg"), folder.join("a.svg"));
        std::fs::write(folder.join("a.svg"), "1").unwrap();
        std::fs::write(folder.join("a (2).svg"), "2").unwrap();
        assert_eq!(free_path(&folder, "a.svg"), folder.join("a (3).svg"));
        std::fs::remove_dir_all(folder).ok();
    }
}
