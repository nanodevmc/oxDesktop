use super::verify_file;
use std::fs::{self, OpenOptions};
use std::io::{Cursor, Write};

#[test]
fn verifies_complete_file_contents() {
    let path = std::env::temp_dir().join(format!("ox-verify-{}", std::process::id()));
    let mut file = OpenOptions::new().write(true).create_new(true).open(&path).unwrap();
    let expected = vec![42; 150_000];
    file.write_all(&expected).unwrap();
    drop(file);

    assert!(verify_file(&mut Cursor::new(&expected), &path).unwrap());
    let mut changed = expected.clone();
    changed[70_000] = 43;
    assert!(!verify_file(&mut Cursor::new(&changed), &path).unwrap());
    assert!(!verify_file(&mut Cursor::new(&expected[..100]), &path).unwrap());
    assert!(verify_file(&mut Cursor::new(vec![42; 150_001]), &path).is_err());
    fs::remove_file(&path).unwrap();
    assert!(verify_file(&mut Cursor::new(&expected), &path).is_err());
}
