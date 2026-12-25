// Windows x64. Resolve this module, never the process working directory.
// The table bytes stay outside both the source archive and the native binary.
use std::{ffi::OsString, os::windows::ffi::OsStringExt, path::PathBuf};

#[link(name = "kernel32")]
unsafe extern "system" {
    fn GetModuleHandleExW(flags: u32, address: *const (), module: *mut isize) -> i32;
    fn GetModuleFileNameW(module: isize, path: *mut u16, size: u32) -> u32;
}

#[link(name = "bcrypt")]
unsafe extern "system" {
    fn BCryptOpenAlgorithmProvider(handle: *mut isize, name: *const u16, provider: *const u16, flags: u32) -> i32;
    fn BCryptHash(handle: isize, key: *const u8, key_size: u32, input: *const u8, size: u32, output: *mut u8, len: u32) -> i32;
    fn BCryptCloseAlgorithmProvider(handle: isize, flags: u32) -> i32;
}

fn table_path() -> Option<PathBuf> {
    let mut module = 0;
    let mut path = vec![0u16; 32768];
    // FROM_ADDRESS | UNCHANGED_REFCOUNT. This function lives in the loaded DLL.
    let len = unsafe {
        if GetModuleHandleExW(6, table_path as *const (), &mut module) == 0 { return None; }
        GetModuleFileNameW(module, path.as_mut_ptr(), path.len() as u32) as usize
    };
    if len == 0 || len >= path.len() { return None; }
    let mut file = PathBuf::from(OsString::from_wide(&path[..len]));
    file.set_file_name("cards.json");
    Some(file)
}

fn sha256(data: &[u8]) -> Option<[u8; 32]> {
    let mut handle = 0;
    let mut hash = [0u8; 32];
    let algorithm: Vec<_> = "SHA256\0".encode_utf16().collect();
    unsafe {
        if BCryptOpenAlgorithmProvider(&mut handle, algorithm.as_ptr(), std::ptr::null(), 0) != 0 { return None; }
        let status = BCryptHash(handle, std::ptr::null(), 0, data.as_ptr(), data.len() as u32, hash.as_mut_ptr(), 32);
        BCryptCloseAlgorithmProvider(handle, 0);
        (status == 0).then_some(hash)
    }
}

pub(super) fn read() -> Option<String> {
    use std::io::Read;
    const LENGTH: u64 = __CARD_LENGTH__;
    const DIGEST: [u8; 32] = __CARD_SHA256__;
    let mut data = Vec::new();
    std::fs::File::open(table_path()?).ok()?.take(LENGTH + 1).read_to_end(&mut data).ok()?;
    if data.len() as u64 != LENGTH || sha256(&data)? != DIGEST { return None; }
    String::from_utf8(data).ok()
}
