# 4. Access token in sessionStorage

Status: superseded by [ADR 0006](0006-refresh-token-rotation.md)

The API is a separate origin and CORS is configured without credentials, so the token is sent as a Bearer header and kept in sessionStorage (cleared with the tab). Risk is XSS; mitigations: strict CSP, no third-party scripts, React escaping, short token lifetime and a 15-minute idle timeout. httpOnly cookies behind a same-origin proxy are the alternative.
