# Encryption

## In transit: every hop

| From → to | Protection |
|---|---|
| Browser → website and API | HTTPS only (HSTS). `infra/nginx` offers AES-GCM only. On Railway or Cloudflare the provider's edge chooses with the browser: normally AES-GCM; some older phones choose ChaCha20, which is equally strong |
| API, worker, migrations → PostgreSQL | TLS required in staging and production; the app refuses an unencrypted connection. TLS 1.3 AES-256-GCM in our test, and CI checks for AES. Set `DB_SSLMODE=verify-full` where the server has a public certificate |
| API, worker → Redis | Answers in progress, agent notes and Google sign-in state are AES-256-GCM ciphertext before they are sent. Counters and public subject lists are not secret |
| → Paystack, email, SMS, storage, AI providers | HTTPS or TLS; production refuses an `http://` address |
| Files in storage | Uploaded over HTTPS, stored with AES-256 by the provider |
| Off-site backups | The database is read over TLS, and the dump is encrypted with AES-256 before upload |
| Website → API inside Railway | Railway's private network (WireGuard, ChaCha20). For AES here too, set `API_INTERNAL_URL` to the API's `https://` address; that needs a public API address, which edge-and-access.md advises against |
| API, worker → virus scanner | Private network only. PDFs for sale, no customer data |

Check a live database: `SELECT ssl, version, cipher FROM pg_stat_ssl JOIN pg_stat_activity USING (pid);`

# Field-level encryption

PrepZendra encrypts selected personal data **inside the application** before it reaches PostgreSQL, in addition to
disk/volume encryption and TLS. A database dump, replica, backup or a read-only SQL account therefore exposes
ciphertext for these fields.

## What is encrypted

| Column | Why | AAD context |
|---|---|---|
| `users.phone` | Contact PII | `users.phone` |
| `users.state_of_origin` | Proxy for ethnicity; treated as sensitive personal data (NDPA 2023) | `users.state_of_origin` |
| `mfa_factors.secret_encrypted` | TOTP seed: a credential | `mfa_factors.secret` |
| `notifications.recipient` | Copy of the e-mail address outside `users` | `notifications.recipient` |
| `support_requests.message`, `.resolution` | Free text routinely contains personal/payment details | `support_requests.*` |
| Outbox payloads `token_enc` | One-time verification / reset tokens in transit to the mailer | `outbox.token` |

### Deliberately **not** encrypted (and why)

* `users.email`: it is the login identifier and must be unique and searchable. Uniqueness and lookups need a
  deterministic value; encrypting it would require a blind-index design with no benefit for an address the user
  also gives to the payment provider. Protected by access control, least-privilege DB roles and audit.
* `users.full_name`: staff search by name for support. Same controls as e-mail.
* `users.region`: one of six geopolitical zones, used for aggregate reporting; low sensitivity, CHECK-constrained.
* `orders.buyer_*_snapshot` and `receipts.receipt_snapshot`: immutable financial records that must be reproducible
  for statutory retention; protected by the `receipts_immutable` trigger and DB grants.
* Passwords and bearer tokens are **hashed**, never encrypted (Argon2id / SHA-256 of 256-bit random tokens).
* Webhook payloads are **minimised** before storage (customer e-mail, card BIN/last4 and IP are dropped); the
  SHA-256 of the raw body is kept for integrity.

## Format

`enc:<key-id>:<base64url(nonce ‖ ciphertext ‖ tag)>`: AES-256-GCM with a random 96-bit nonce. The column's
context string is bound as **associated data**, so a ciphertext copied into another column (or row type) fails
authentication instead of decrypting. Per-key AES keys are derived with HKDF-SHA256 from the configured key
material. Values written by earlier releases (no key id, no AAD) still decrypt, and migration 0004 upgrades them.

Encrypted columns cannot be filtered, sorted or indexed by value. Only use them for data that is displayed back
to authorised readers.

## Configuration

`FIELD_ENCRYPTION_KEYS="k2:<base64url 32+ bytes>,k1:<...>"`: the **first** key encrypts, every listed key
decrypts. Required in staging and production (the app refuses to start without it). Store it in the secrets
manager, never in the repository or the database. Generate a key:

```
python -c "import secrets,base64;print('k2:'+base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
```

## Rotation

1. Prepend the new key: `FIELD_ENCRYPTION_KEYS="k2:<new>,k1:<old>"` and deploy (new writes use `k2`).
2. Run `python scripts/reencrypt_fields.py` (idempotent, resumable) until it reports 0 re-encrypted.
3. Remove `k1` from the setting and deploy. Destroy the old key material after the backup retention window
   (backups taken before step 2 still need it).

`tests/unit/test_encrypted_columns.py` fails if a new `EncryptedString` column is not added to the rotation script.

## Adding an encrypted column

Declare it as `mapped_column(EncryptedString("<table>.<column>"))` (stored as `TEXT`), add it to
`scripts/reencrypt_fields.py`, and, if the column already holds data, encrypt existing rows in the migration (see
`_encrypt_plaintext` in migration 0004).
