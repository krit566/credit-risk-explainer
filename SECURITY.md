# Security: one vault per organization

This is a learning project that has not had an outside security review. Do not put real customer data in it.

## What is protected, and how

| Threat | Protection | Test |
|---|---|---|
| One lender opens another's data | Separate random access key per lender; only its hash is stored | `test_each_lender_reads_only_its_own_customers` |
| Someone copies the files | AES-256-GCM with a separate data key per lender | `test_nothing_readable_or_secret_on_disk` |
| A file is moved to another vault or renamed | Each file is bound to its lender and name | `test_attacks_are_blocked...`, `test_same_vault_file_cannot_be_renamed` |
| Data is changed quietly | Any changed byte makes the file fail to open | `test_attacks_are_blocked...` |
| The audit log is edited | Each line is sealed with a key and the line before it | `test_attacks_are_blocked...` |
| A name like `../lender-b` escapes the folder | Strict rule for names | `test_names_cannot_escape_the_folder` |
| A lender leaves | Delete its data key and its files can never be opened | `test_destroying_the_key...` |

Each lender's model is trained only on its own customers and locked in its own vault.

## Connecting a customer to a bank (`src/credit_risk/connect.py`)

| Rule | Test (`tests/test_connect.py`) |
|---|---|
| No dashboard, for the bank or the customer, until the customer says yes | `test_no_dashboard_without_a_yes` |
| A customer's key opens only their own dashboard, at their own bank | `test_a_yes_opens_that_dashboard_for_both_sides_only` |
| The yes ends after 90 days | `test_a_yes_ends_after_90_days` |
| Only the customer can stop sharing | `test_only_the_customer_can_stop_sharing` |
| Names and customer keys cannot be read on disk | `test_names_and_keys_are_not_readable_on_disk` |

The bank holds the key to its own vault, so the yes is enforced by the program and shown in the log, not by the encryption.
In these practice panels one visitor plays both sides. Separate sign-ins are below.

## Saved visits in the database (`src/credit_risk/saves.py`)

| Rule | Test (`tests/test_saves.py`) |
|---|---|
| Every file is locked again before it is sent, with a key made from the visitor's code. The code is never stored | `test_the_database_shows_no_names_keys_or_code` |
| Only the right code opens a save | `test_a_wrong_code_opens_nothing` |
| A row that was changed or swapped is refused | `test_a_changed_or_moved_file_is_refused` |
| An old copy cannot overwrite a newer one | `test_an_old_copy_cannot_overwrite_a_newer_one` |
| Saves can be deleted, and unused ones go after 90 days | `test_delete_and_clean_up` |

The code works like a password: whoever has it can open, change or delete that save, as the bank and as the customer.
These saves are for the practice panels. Real accounts are below.

## Separate sign-ins (`src/credit_risk/accounts.py`)

| Rule | Test (`tests/test_accounts.py`) |
|---|---|
| A bank lists only its own customers, and a customer opens only their own file | `test_each_side_sees_only_its_own` |
| A bank opens a file only after that customer's yes | `test_a_bank_needs_the_yes_of_its_own_customer` |
| Before the yes, the bank has no key to the file, even with a copy of the database. After a stop, the file gets a new lock | `test_the_locks_hold_even_with_the_whole_database` |
| The yes ends after 90 days | `test_a_yes_ends_after_90_days` |
| Passwords, invite codes and files cannot be read in the database | `test_the_database_shows_no_passwords_codes_or_files` |
| Five wrong passwords in a row close that account's door for five minutes | `test_five_wrong_passwords_close_the_door_for_a_while` |
| Invite codes work once, for seven days | `test_a_code_works_once_and_for_seven_days` |

How it works: each account has an X25519 key pair whose private half is locked with a key made from the password (scrypt).
Each file has its own random AES-256-GCM key, which is stored only in sealed copies for the invite, the customer and, after a
yes, the bank.

What this does not cover:

- **Who somebody is.** Anyone can make a bank account under any name, and a bank could use its own invite code and pose as the
  customer. A real system must check identity. This is one reason it is still for made-up customers only.
- **What a bank has already seen.** Stopping takes the key away, but not a screenshot.
- **Lost passwords.** There is no reset, because nobody else can open the locks. There is also no second sign-in step yet.
- **The running app and its owner.** The app holds the keys of signed-in people in memory, so whoever controls the server or its code
  could read what they open. Someone who can change the database could also swap a bank's public key before a yes.
- **Being locked out on purpose.** Someone who knows a sign-in name can keep its door closed with wrong passwords.
- **Sign-in names and dates.** Bank names, sign-in names, who belongs to which bank, and the times of looks are stored readable.

## The lender model report (`web/`)

- The CSV is read and calculated inside the browser. It is not uploaded, stored or logged.
- The site's Content-Security-Policy (`web/vercel.json`) stops the page from sending data to any other site.
- Groups under 200 customers show only their size, and columns that look like IDs or free text are refused.
- There are no accounts, so reports are not saved. Saving them would need the vaults above plus sign-in.

## What is not protected yet

- **The master key.** The demo makes one in memory. A real system needs a key service such as AWS KMS or HashiCorp Vault,
  because whoever holds the master key can open every vault.
- **The running program.** Data is readable in memory while it is being used.
- **Cutting lines off the end of the audit log.** Edits are caught, but removing the newest lines is not. The usual fix is to
  copy the latest seal to a separate system.
- **People and roles.** Each bank has one shared sign-in, with no separate staff accounts, roles or key rotation.
- **Backups.** Deleting a data key only works if no backup of it exists.
