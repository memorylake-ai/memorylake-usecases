# TLS certificate rotation (admin-web)

Owner: Security engineering, Larkspur Pay. Last reviewed 2026-09-14.

The admin-web certificate is issued by harbor-ca and rotated every 60 days. To rotate it by hand, run certctl rotate --service admin-web. An expired certificate is a Sev2 incident.
