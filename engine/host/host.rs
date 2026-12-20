//! Same-thread session host. Framing is local to the two programs in this project.
//! No network listener or access to an installed client.
use crate::exports;
use std::{
    ffi::CString,
    io::{self, BufRead, Read, Write},
    path::Path,
    ptr,
};

const MAX: usize = 16 << 20;
const MAX_REQUEST: usize = 1100;

fn dispatch(line: &str, buffer: &mut Vec<u8>) -> Option<(i128, usize)> {
    let fields: Vec<_> = line.split(' ').collect();
    let (size, rest) = fields.split_first()?;
    let capacity = size.parse::<usize>().ok().filter(|&n| n <= MAX)?;
    buffer.resize(capacity, 0);
    let dst = if capacity == 0 {
        ptr::null_mut()
    } else {
        buffer.as_mut_ptr()
    };
    // All calls complete synchronously. The output allocation lives for this whole call.
    let status = unsafe {
        match rest {
            ["lobby_step", seed, action] => {
                exports::lobby_step(seed.parse().ok()?, action.parse().ok()?, dst, capacity)
            }
            ["board_step", seed, action] => {
                exports::board_step(seed.parse().ok()?, action.parse().ok()?, dst, capacity)
            }
            ["lobby_custom", seed, flags] => {
                exports::lobby_custom(seed.parse().ok()?, flags.parse().ok()?, dst, capacity)
            }
            ["lobby_grant", id] => exports::lobby_grant(id.parse().ok()?, dst, capacity),
            ["lobby_targets", action] => {
                exports::lobby_targets(action.parse().ok()?, dst, capacity)
            }
            ["lobby_pool"] => exports::lobby_pool(dst, capacity),
            ["lobby_history"] => exports::lobby_history(dst, capacity),
            ["lobby_replay"] => exports::lobby_replay(dst, capacity),
            ["lobby_end_steps"] => exports::lobby_end_steps(dst, capacity),
            ["lobby_activation_cost", id] if !id.is_empty() && id.len() <= 256 => {
                let id = CString::new(*id).ok()?;
                return Some((exports::lobby_activation_cost(id.as_ptr()).into(), 0));
            }
            ["lobby_time_ns", index] => {
                return Some((exports::lobby_time_ns(index.parse().ok()?).into(), 0));
            }
            _ => return None,
        }
    };
    let copied = if status > 0 && status as usize <= capacity {
        status as usize
    } else {
        0
    };
    Some((status.into(), copied))
}

fn serve(mut input: impl BufRead, mut output: impl Write) -> io::Result<()> {
    let mut line = Vec::new();
    let mut data = Vec::new();
    writeln!(output, "TAVERN/1")?;
    output.flush()?;
    loop {
        line.clear();
        let n = input
            .by_ref()
            .take(MAX_REQUEST as u64 + 1)
            .read_until(b'\n', &mut line)?;
        if n == 0 {
            return Ok(());
        }
        if n > MAX_REQUEST || line.last() != Some(&b'\n') {
            return Err(io::ErrorKind::InvalidInput.into());
        }
        let request =
            std::str::from_utf8(&line[..n - 1]).map_err(|_| io::ErrorKind::InvalidData)?;
        let request = request.strip_suffix('\r').unwrap_or(request);
        if request == "quit" {
            return Ok(());
        }
        let (status, count) = dispatch(request, &mut data).unwrap_or((-1, 0));
        writeln!(output, "{status} {count}")?;
        output.write_all(&data[..count])?;
        output.flush()?;
    }
}

pub fn start() -> Result<(), &'static str> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    let mut input = io::stdin().lock();
    match args.as_slice() {
        [flag, path] if flag == "--catalog" => tavern_catalog::from_file(Path::new(path))?,
        [flag] if flag == "--catalog-stream" => {
            let mut size = [0u8; 4];
            input
                .read_exact(&mut size)
                .map_err(|_| "missing catalog length")?;
            let mut body = input.by_ref().take(u32::from_le_bytes(size) as u64);
            tavern_catalog::install(&mut body)?;
            if body.limit() != 0 {
                return Err("invalid frame size");
            }
        }
        _ => {
            return Err(
                "Private session service. Requires --catalog <absolute local file> or --catalog-stream. No client renderer.",
            );
        }
    }
    taverngym::cards::try_db().ok_or("catalog unavailable")?;
    taverngym::WHEEL_OBSERVER.set(Some(crate::projection::wheel_step));
    serve(input, io::stdout().lock()).map_err(|_| "session stream closed")
}
