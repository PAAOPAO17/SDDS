//! The per-sample sound work of audio_api.py: PC volume, surround to stereo, and the volume boost with its peak limiter.
//! Same maths as the Python versions, which stay in place for a PC without this library. Nothing here opens files, the network or devices.
use std::{slice, sync::OnceLock};

const TOP: f64 = 1.5; // how far a peak may go into the rounding
const KNEE: f64 = 0.6; // where the rounding begins
const STEP: usize = 128; // frames per gain step
const MAX: usize = 4; // biggest boost

fn curve() -> &'static [i16] {
    static T: OnceLock<Vec<i16>> = OnceLock::new();
    T.get_or_init(|| {
        (0..32768 * MAX + 2)
            .map(|i| {
                let u = i as f64 / 32768.0;
                (32767.0 * if u <= KNEE { u } else { KNEE + (1.0 - KNEE) * ((u - KNEE) / (1.0 - KNEE)).tanh() }) as i16
            })
            .collect()
    })
}

/// Volume, then boost, on `n` interleaved 16-bit samples in place. `g` is the boost reached by the piece before; the new one is returned.
/// # Safety
/// `p` points to `n` samples that nobody else touches during the call.
#[no_mangle]
pub unsafe extern "C" fn df_boost(p: *mut i16, n: usize, ch: usize, vol: f64, boost: f64, g: f64) -> f64 {
    if p.is_null() || n == 0 || ch == 0 { return g; }
    let a = slice::from_raw_parts_mut(p, n);
    if vol <= 0.004 { a.fill(0) } else if vol < 0.995 { for x in a.iter_mut() { *x = (*x as f64 * vol) as i16 } }
    if boost <= 1.0 && g <= 1.001 { return 1.0; }
    let (boost, t, w) = (boost.clamp(1.0, MAX as f64), curve(), STEP * ch);
    let need: Vec<f64> = a.chunks(w).map(|c| boost.min(TOP * 32768.0 / c.iter().map(|x| (*x as i32).abs()).max().unwrap_or(0).max(1) as f64)).collect();
    let mut g = g.clamp(1.0, MAX as f64);
    for (i, c) in a.chunks_mut(w).enumerate() {
        let to = need[i].min(need[(i + 1).min(need.len() - 1)]).min(g + (boost - g).max(0.0) * 0.035);
        let d = (to - g) / c.len() as f64;
        for (j, x) in c.iter_mut().enumerate() {
            let v = (*x as f64 * (g + d * j as f64)) as i32;
            let y = t[(v.unsigned_abs() as usize).min(t.len() - 1)];
            *x = if v < 0 { -y } else { y };
        }
        g = to;
    }
    g
}

/// `frames` frames of `ch` channels to stereo. `mix` holds a left and a right gain for every channel.
/// # Safety
/// `src` holds frames*ch samples, `dst` room for frames*2, `mix` 2*ch numbers.
#[no_mangle]
pub unsafe extern "C" fn df_stereo(src: *const i16, dst: *mut i16, frames: usize, ch: usize, mix: *const f64) {
    if src.is_null() || dst.is_null() || mix.is_null() || ch < 2 { return; }
    let (s, d, m) = (slice::from_raw_parts(src, frames * ch), slice::from_raw_parts_mut(dst, frames * 2), slice::from_raw_parts(mix, ch * 2));
    for (f, o) in s.chunks_exact(ch).zip(d.chunks_exact_mut(2)) {
        for (k, y) in o.iter_mut().enumerate() {
// one speaker after the other, limited each time, exactly like the Python version
            *y = f.iter().enumerate().fold(0i32, |v, (i, x)| (v + (*x as f64 * m[i * 2 + k]).floor() as i32).clamp(-32768, 32767)) as i16;
        }
    }
}

/// Bumped when the functions change, so an older library is never called wrongly.
#[no_mangle]
pub extern "C" fn df_version() -> u32 { 1 }
