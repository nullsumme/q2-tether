//! Request signing ("Signed requests" in the protocol).

use hmac::{Hmac, KeyInit, Mac};
use sha2::{Digest, Sha256};

/// Lowercase hex SHA-256 of `bytes`.
pub fn sha256_hex(bytes: &[u8]) -> String {
    hex::encode(Sha256::digest(bytes))
}

/// `X-Tether-Sig`: HMAC-SHA256 keyed with the token's 32 bytes over
/// `METHOD "\n" PATH_AND_QUERY "\n" SEQ "\n" BODY_SHA256_HEX`.
pub fn signature(token_hex: &str, method: &str, path_and_query: &str, seq: u64, body: &[u8]) -> String {
    let key = hex::decode(token_hex).unwrap_or_else(|_| token_hex.as_bytes().to_vec());
    let mut mac = Hmac::<Sha256>::new_from_slice(&key).expect("HMAC takes any key length");
    mac.update(format!("{method}\n{path_and_query}\n{seq}\n{}", sha256_hex(body)).as_bytes());
    hex::encode(mac.finalize().into_bytes())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn empty_body_hash() {
        assert_eq!(sha256_hex(b""), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
    }

    #[test]
    fn known_signature() {
        // Fixed vector for the Q2 side to check against: token = 32 bytes 0x00..0x1f.
        let token: String = (0u8..32).map(|b| format!("{b:02x}")).collect();
        let sig = signature(&token, "GET", "/v1/status", 1, b"");
        let mut mac = Hmac::<Sha256>::new_from_slice(&(0u8..32).collect::<Vec<_>>()).unwrap();
        mac.update(b"GET\n/v1/status\n1\ne3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
        assert_eq!(sig, hex::encode(mac.finalize().into_bytes()));
        assert_eq!(sig.len(), 64);
    }
}
