use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;

const PREFIX: &[u8] = b"OXDESKTOP_GIT_REVISION_V1[";
const RECORD_LEN: usize = PREFIX.len() + 12 + 1 + 20 + 1;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Revision {
    pub hash: String,
    pub date: String,
}

impl Revision {
    fn new(hash: &str, date: &str) -> Option<Self> {
        let bytes = date.as_bytes();
        if hash.len() != 12
            || hash == "000000000000"
            || !hash
                .bytes()
                .all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase())
            || bytes.len() != 20
            || !bytes.iter().enumerate().all(|(i, c)| match i {
                4 | 7 => *c == b'-',
                10 => *c == b'T',
                13 | 16 => *c == b':',
                19 => *c == b'Z',
                _ => c.is_ascii_digit(),
            })
            || date == "0000-00-00T00:00:00Z"
        {
            return None;
        }
        Some(Self {
            hash: hash.to_owned(),
            date: date.to_owned(),
        })
    }

    fn from_record(data: &[u8]) -> Option<Self> {
        if data.len() != RECORD_LEN
            || !data.starts_with(PREFIX)
            || data[PREFIX.len() + 12] != b'|'
            || data[RECORD_LEN - 1] != b']'
        {
            return None;
        }
        let start = PREFIX.len();
        Self::new(
            std::str::from_utf8(&data[start..start + 12]).ok()?,
            std::str::from_utf8(&data[start + 13..start + 33]).ok()?,
        )
    }

    pub fn bundled() -> Option<Self> {
        Self::new(env!("OX_GIT_REVISION"), env!("OX_GIT_DATE"))
    }

    pub fn display(revision: Option<&Self>) -> String {
        revision.map_or_else(
            || "—".to_owned(),
            |r| {
                format!(
                    "{} · {} UTC",
                    r.hash,
                    r.date.trim_end_matches('Z').replace('T', " ")
                )
            },
        )
    }

    pub fn from_executable(path: &Path) -> Option<Self> {
        let mut file = File::open(path).ok()?;
        let mut buffer = vec![0; 65536 + RECORD_LEN - 1];
        let mut carry = 0;
        loop {
            let count = file.read(&mut buffer[carry..]).ok()?;
            if count == 0 {
                return None;
            }
            let size = carry + count;
            if let Some(revision) = buffer[..size]
                .windows(RECORD_LEN)
                .find_map(Self::from_record)
            {
                return Some(revision);
            }
            carry = size.min(RECORD_LEN - 1);
            buffer.copy_within(size - carry..size, 0);
        }
    }

    pub fn from_appimage(path: &Path) -> Option<Self> {
        let mut file = File::open(path).ok()?;
        file.seek(SeekFrom::End(-(RECORD_LEN as i64))).ok()?;
        let mut data = [0; RECORD_LEN];
        file.read_exact(&mut data).ok()?;
        Self::from_record(&data)
    }

    pub fn same(a: Option<&Self>, b: Option<&Self>) -> bool {
        matches!((a, b), (Some(a), Some(b)) if a.hash == b.hash)
    }

    pub fn difference_message(
        installed: Option<&Self>,
        installer: Option<&Self>,
        locale: &crate::i18n::LocaleStrings,
    ) -> Option<String> {
        let (installed, installer) = (installed?, installer?);
        if installed.hash == installer.hash {
            return None;
        }
        let message = match installed.date.cmp(&installer.date) {
            std::cmp::Ordering::Greater => locale.revision_installed_newer,
            std::cmp::Ordering::Less => locale.revision_installer_newer,
            std::cmp::Ordering::Equal => locale.revision_unordered,
        };
        Some(format!(
            "{}\n\n{}{}\n{}{}",
            message,
            locale.current,
            Self::display(Some(installed)),
            locale.revision_installer_label,
            Self::display(Some(installer))
        ))
    }

    pub fn older(a: Option<&Self>, b: Option<&Self>) -> bool {
        matches!((a, b), (Some(a), Some(b)) if a.hash != b.hash && a.date < b.date)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    fn record(hash: &str, date: &str) -> Vec<u8> {
        format!("{}{}|{}]", std::str::from_utf8(PREFIX).unwrap(), hash, date).into_bytes()
    }

    #[test]
    fn validates_and_compares() {
        let a = Revision::from_record(&record("123456789abc", "2026-12-18T12:00:00Z")).unwrap();
        let b = Revision::from_record(&record("abcdef123456", "2026-12-18T13:00:00Z")).unwrap();
        assert!(Revision::same(Some(&a), Some(&a)));
        assert!(!Revision::same(None, None));
        assert!(Revision::older(Some(&a), Some(&b)));
        assert!(!Revision::older(Some(&b), Some(&a)));
        assert!(Revision::from_record(&record("000000000000", "0000-00-00")).is_none());
        assert!(Revision::from_record(&record("ZZZZZZZZZZZZ", "2026-12-18T12:00:00Z")).is_none());
    }

    #[test]
    fn explains_different_commits_without_treating_them_as_corruption() {
        let older = Revision::from_record(&record("123456789abc", "2026-12-18T12:00:00Z")).unwrap();
        let newer = Revision::from_record(&record("abcdef123456", "2026-12-18T13:00:00Z")).unwrap();
        let tied = Revision::from_record(&record("fedcba654321", "2026-12-18T12:00:00Z")).unwrap();
        let locale = &crate::i18n::FALLBACK_LOCALE;
        assert!(Revision::difference_message(Some(&older), Some(&older), locale).is_none());
        assert!(Revision::difference_message(None, Some(&older), locale).is_none());
        for (installed, installer, expected) in [
            (&newer, &older, locale.revision_installed_newer),
            (&older, &newer, locale.revision_installer_newer),
            (&older, &tied, locale.revision_unordered),
        ] {
            let message = Revision::difference_message(Some(installed), Some(installer), locale).unwrap();
            assert!(message.starts_with(expected));
            assert!(message.contains(&installed.hash));
            assert!(message.contains(&installer.hash));
        }
    }

    #[test]
    fn reads_records_across_buffer_boundaries_and_at_image_end() {
        let path = std::env::temp_dir().join(format!("ox-revision-test-{}", std::process::id()));
        let mut file = File::create(&path).unwrap();
        file.write_all(&vec![b'x'; 65530]).unwrap();
        file.write_all(&record("123456789abc", "2026-12-18T12:00:00Z"))
            .unwrap();
        drop(file);
        let executable = Revision::from_executable(&path).unwrap();
        assert_eq!(Some(executable), Revision::from_appimage(&path));
        std::fs::remove_file(path).unwrap();
    }
}
