"""Read-only PCB port review."""
import hashlib

POLICY_SHA256 = "a1eed86578ee730c8ad3adb7f6b587a9ecaaf176ff364113f695a316d4f3b6b2"


def approved_policy(path):
    # Windows checkouts can translate LF to CRLF. Preserve all other bytes.
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != POLICY_SHA256:
        raise ValueError("unreviewed OrangeCrab policy")
    return raw
