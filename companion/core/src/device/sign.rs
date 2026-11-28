//! Request signing ("Signed requests" in the protocol).

use hmac::{Hmac, KeyInit, Mac};
use sha2::{Digest, Sha256};

/// Lowercase hex SHA-256 of `bytes`.
pub fn sha256_hex(bytes: &[u8]) -> String {
    hex::encode(Sha256::digest(bytes))
}

/// `X-Tether-Sig`: HMAC-SHA256 keyed with the token as text (its 64 hex characters, as the Q2's helper does) over
/// `METHOD "\n" PATH_AND_QUERY "\n" SEQ "\n" BODY_SHA256_HEX`, with the path and query exactly as sent.
pub fn signature(token_hex: &str, method: &str, path_and_query: &str, seq: u64, body: &[u8]) -> String {
    let mut mac = Hmac::<Sha256>::new_from_slice(token_hex.as_bytes()).expect("HMAC takes any key length");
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
        // A fixed vector for both sides: the key is the token's text.
        let token: String = (0u8..32).map(|b| format!("{b:02x}")).collect();
        let sig = signature(&token, "GET", "/v1/status", 1, b"");
        let mut mac = Hmac::<Sha256>::new_from_slice(token.as_bytes()).unwrap();
        mac.update(b"GET\n/v1/status\n1\ne3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
        assert_eq!(sig, hex::encode(mac.finalize().into_bytes()));
        assert_eq!(sig, "312237f32da0205c4dff93cfb97c2ea99ada96c972bcef768871d1894f1f36c9");
    }
}
