# Guard egress flap + KK keepalive (2026-12-18)

Desensitized field notes. No credentials, tokens, chat IDs, or private
message content.

## Egress flap classification

- Platform egress proxy flapped repeatedly: new-connection egress down,
  reuse tunnel usually kept send/receive working, self-recovering.
- Lesson: distinguish three states before acting — (1) new-connection
  egress down + reuse tunnel up = not a logout, do not prompt login;
  (2) tunnel down + egress down = queue sends, auto-resend on recovery;
  (3) auth logged_out with egress/tunnel/Taiwan exit all up = genuine
  logout, needs QR rescan.
- Report which exit failed by name; a vague "network down" causes wrong
  remediation (rescans, restarts) that make it worse.

## Genuine logout + keepalive

- Saved device trust was revoked server-side after ~96h since last QR
  scan; saved-device login attempts returned needs_login /
  no_usable_saved_trust. No trust-renewal API exists.
- Keepalive landed in the resident guard:
  - Login-age check hourly; warn at >=72h so a rescan is scheduled
    before the ~96h revocation, not after.
  - On trust-invalid, emit QR immediately instead of waiting through
    multi-round saved-device retries (wasted ~8 min once).
  - 60s probe classification, saved-device retry, QR emitted once,
    autoConnect retained.

## Full-scan + promise ledger

- Resident check every 6h scans all conversations (skips official /
  system accounts): unreplied private chats and group @mentions are
  re-queued once each (chat+localId claim dedupe).
- Promise ledger: outbound "will send / will watch / daily push"
  commitments auto-enter as open; delivery evidence in the same chat
  (link/file/video) closes them; open >24h is flagged overdue.
  Manual entries are never overwritten by automation.

## Media send lessons

- Caption expression-fix may trim a caption to one sentence and eat
  emoji; the landed caption can differ from the ordered caption.
  Always read back and report the landed text truthfully.
- Container /tmp is a small tmpfs (64M): large videos must be
  compressed before push (e.g. 1080x1080 74.8MB -> 540x540 ~24MB,
  H.264+AAC, faststart) or the push fails silently.
- Never resend media/text on unknown outcome; read back first.
  Media claim dedupe: same file+chat+kind claimed once per 30 min.
- A video send returning state=running is not landed; poll readback
  until the localId appears (can take minutes for long clips).

## Disk guard

- Standing rule: at 68% auto-clean intermediates older than 7 days and
  old versions keeping only the latest; finished cuts, user files and
  in-progress material untouched; report result only. 70% is the lock
  line warning. Package store: prune only, never wipe.
