//! TLS helpers (rustls). LAN / dev: optional PEM server cert; client skips verify when requested.

use std::fs::File;
use std::io::BufReader;
use std::path::Path;
use std::sync::Arc;

use rustls::pki_types::{CertificateDer, PrivateKeyDer, ServerName};
use rustls::{ClientConfig, DigitallySignedStruct, ServerConfig, SignatureScheme};
use rustls::client::danger::HandshakeSignatureValid;
use rustls_pemfile::{certs, private_key};

pub fn load_server_config(cert_pem: &Path, key_pem: &Path) -> Result<Arc<ServerConfig>, String> {
    let mut cert_rd = BufReader::new(
        File::open(cert_pem).map_err(|e| format!("open cert {:?}: {e}", cert_pem))?,
    );
    let chain: Vec<CertificateDer<'static>> = certs(&mut cert_rd)
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| format!("read cert PEM: {e}"))?;
    if chain.is_empty() {
        return Err("no certificates found in cert PEM".into());
    }

    let mut key_rd = BufReader::new(
        File::open(key_pem).map_err(|e| format!("open key {:?}: {e}", key_pem))?,
    );
    let key = private_key(&mut key_rd)
        .map_err(|e| format!("read private key PEM: {e}"))?
        .ok_or_else(|| "no private key found in key PEM".to_string())?;

    let key = match key {
        PrivateKeyDer::Pkcs8(k) => PrivateKeyDer::Pkcs8(k),
        PrivateKeyDer::Pkcs1(k) => PrivateKeyDer::Pkcs1(k),
        PrivateKeyDer::Sec1(k) => PrivateKeyDer::Sec1(k),
        _ => return Err("unsupported private key type in PEM".into()),
    };

    let mut cfg = ServerConfig::builder()
        .with_no_client_auth()
        .with_single_cert(chain, key)
        .map_err(|e| format!("rustls server config: {e}"))?;

    cfg.alpn_protocols = vec![];

    Ok(Arc::new(cfg))
}

/// Client that accepts any server certificate (LAN self-signed only).
pub fn make_insecure_client_config() -> Result<Arc<ClientConfig>, String> {
    #[derive(Debug)]
    struct SkipVerify;

    impl rustls::client::danger::ServerCertVerifier for SkipVerify {
        fn verify_server_cert(
            &self,
            _end_entity: &CertificateDer<'_>,
            _intermediates: &[CertificateDer<'_>],
            _server_name: &ServerName<'_>,
            _ocsp_response: &[u8],
            _now: rustls::pki_types::UnixTime,
        ) -> Result<rustls::client::danger::ServerCertVerified, rustls::Error> {
            Ok(rustls::client::danger::ServerCertVerified::assertion())
        }

        fn verify_tls12_signature(
            &self,
            _message: &[u8],
            _cert: &CertificateDer<'_>,
            _dss: &DigitallySignedStruct,
        ) -> Result<HandshakeSignatureValid, rustls::Error> {
            Ok(HandshakeSignatureValid::assertion())
        }

        fn verify_tls13_signature(
            &self,
            _message: &[u8],
            _cert: &CertificateDer<'_>,
            _dss: &DigitallySignedStruct,
        ) -> Result<HandshakeSignatureValid, rustls::Error> {
            Ok(HandshakeSignatureValid::assertion())
        }

        fn supported_verify_schemes(&self) -> Vec<SignatureScheme> {
            vec![
                SignatureScheme::RSA_PKCS1_SHA256,
                SignatureScheme::RSA_PKCS1_SHA384,
                SignatureScheme::RSA_PSS_SHA256,
                SignatureScheme::RSA_PSS_SHA384,
                SignatureScheme::ECDSA_NISTP256_SHA256,
                SignatureScheme::ECDSA_NISTP384_SHA384,
                SignatureScheme::ED25519,
            ]
        }
    }

    let cfg = ClientConfig::builder()
        .dangerous()
        .with_custom_certificate_verifier(Arc::new(SkipVerify))
        .with_no_client_auth();

    Ok(Arc::new(cfg))
}
