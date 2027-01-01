//! Minimal BLAKE2b implementation matching Python's
//! `hashlib.blake2b(digest_size=16)` for the ref fingerprints and walker
//! digests used by `read_ops.py` / `read_log.py`.
//!
//! Implemented locally instead of adding a new crate dependency: only the
//! unkeyed 16-byte digest variant is needed, and RFC 7693 defines it
//! completely. Verified against Python `hashlib.blake2b` vectors in tests.

const IV: [u64; 8] = [
    0x6a09_e667_f3bc_c908,
    0xbb67_ae85_84ca_a73b,
    0x3c6e_f372_fe94_f82b,
    0xa54f_f53a_5f1d_36f1,
    0x510e_527f_ade6_82d1,
    0x9b05_688c_2b3e_6c1f,
    0x1f83_d9ab_fb41_bd6b,
    0x5be0_cd19_137e_2179,
];

const SIGMA: [[usize; 16]; 12] = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
    [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
    [11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4],
    [7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8],
    [9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13],
    [2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9],
    [12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11],
    [13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10],
    [6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5],
    [10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0],
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
    [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
];

#[inline]
fn g(v: &mut [u64; 16], a: usize, b: usize, c: usize, d: usize, x: u64, y: u64) {
    v[a] = v[a].wrapping_add(v[b]).wrapping_add(x);
    v[d] = (v[d] ^ v[a]).rotate_right(32);
    v[c] = v[c].wrapping_add(v[d]);
    v[b] = (v[b] ^ v[c]).rotate_right(24);
    v[a] = v[a].wrapping_add(v[b]).wrapping_add(y);
    v[d] = (v[d] ^ v[a]).rotate_right(16);
    v[c] = v[c].wrapping_add(v[d]);
    v[b] = (v[b] ^ v[c]).rotate_right(63);
}

fn compress(h: &mut [u64; 8], block: &[u8; 128], total_len: u128, last: bool) {
    let mut m = [0u64; 16];
    for (i, chunk) in block.chunks_exact(8).enumerate() {
        let mut word = [0u8; 8];
        word.copy_from_slice(chunk);
        m[i] = u64::from_le_bytes(word);
    }

    let mut v = [0u64; 16];
    v[..8].copy_from_slice(h);
    v[8..].copy_from_slice(&IV);
    v[12] ^= total_len as u64;
    v[13] ^= (total_len >> 64) as u64;
    if last {
        v[14] = !v[14];
    }

    for s in &SIGMA {
        g(&mut v, 0, 4, 8, 12, m[s[0]], m[s[1]]);
        g(&mut v, 1, 5, 9, 13, m[s[2]], m[s[3]]);
        g(&mut v, 2, 6, 10, 14, m[s[4]], m[s[5]]);
        g(&mut v, 3, 7, 11, 15, m[s[6]], m[s[7]]);
        g(&mut v, 0, 5, 10, 15, m[s[8]], m[s[9]]);
        g(&mut v, 1, 6, 11, 12, m[s[10]], m[s[11]]);
        g(&mut v, 2, 7, 8, 13, m[s[12]], m[s[13]]);
        g(&mut v, 3, 4, 9, 14, m[s[14]], m[s[15]]);
    }

    for i in 0..8 {
        h[i] ^= v[i] ^ v[i + 8];
    }
}

/// Unkeyed BLAKE2b with `digest_size=16`, byte-for-byte equal to Python's
/// `hashlib.blake2b(data, digest_size=16).digest()`.
pub(crate) fn blake2b_16(data: &[u8]) -> [u8; 16] {
    let mut h = IV;
    // Parameter block: digest_length=16, key_length=0, fanout=1, depth=1.
    h[0] ^= 0x0101_0000 ^ 16;

    if data.is_empty() {
        let block = [0u8; 128];
        compress(&mut h, &block, 0, true);
    } else {
        let mut offset = 0usize;
        while offset < data.len() {
            let take = (data.len() - offset).min(128);
            let last = offset + take == data.len();
            let mut block = [0u8; 128];
            block[..take].copy_from_slice(&data[offset..offset + take]);
            let t = (offset + take) as u128;
            compress(&mut h, &block, t, last);
            offset += take;
        }
    }

    let mut out = [0u8; 16];
    out[..8].copy_from_slice(&h[0].to_le_bytes());
    out[8..].copy_from_slice(&h[1].to_le_bytes());
    out
}

/// Lowercase hex encoding of a BLAKE2b digest, matching Python's `.hexdigest()`.
pub(crate) fn hex_encode(bytes: &[u8]) -> String {
    let mut out = String::with_capacity(bytes.len() * 2);
    for b in bytes {
        use std::fmt::Write as _;
        let _ = write!(&mut out, "{b:02x}");
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn matches_python_hashlib_blake2b_digest_size_16() {
        // Vectors generated with Python 3:
        // hashlib.blake2b(data, digest_size=16).hexdigest()
        let cases: [(&[u8], &str); 5] = [
            (b"", "cae66941d9efbd404e4d88758ea67670"),
            (b"abc", "cf4ab791c62b8d2b2109c90275287816"),
            (&[b'x'; 128], "874acca82a22239ec64a3e70c3ae494e"),
            (&[b'x'; 200], "a838c58b985551205df88cdbb16ec53d"),
            (
                b"HEAD:ref: refs/heads/main\n|HEAD_REF:abc|CFG:1:2:3",
                "f45d95e0251244ac291f8af5401de6fc",
            ),
        ];
        for (data, expected) in cases {
            assert_eq!(hex_encode(&blake2b_16(data)), expected);
        }
    }
}
