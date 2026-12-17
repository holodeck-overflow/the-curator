"""Opening web addresses reliably. Python on Windows checks secure sites against Windows' own list of
trusted certificates, and on some PCs that list is out of date ("certificate has expired"). When that
happens, try again with Mozilla's current list, shipped with the curator in certs/cacert.pem."""
import ssl
import urllib.error
import urllib.request
from pathlib import Path

# Every site the curator reads sees this name, with where to reach its maker (Wikimedia, MusicBrainz and
# Discogs ask for a contact, and turn away apps without one).
UA = "TheCurator/1.0 (personal music player; +https://github.com/holodeck-overflow)"

BUNDLE = Path(__file__).resolve().parent / "certs" / "cacert.pem"
_ctx = None


def urlopen(req, timeout=15):
    global _ctx
    if _ctx is not None:
        return urllib.request.urlopen(req, timeout=timeout, context=_ctx)
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.URLError as e:
        if isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError) and BUNDLE.is_file():
            _ctx = ssl.create_default_context(cafile=str(BUNDLE))   # from now on, use Mozilla's list
            return urllib.request.urlopen(req, timeout=timeout, context=_ctx)
        raise
