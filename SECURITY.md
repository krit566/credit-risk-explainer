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

## What is not protected yet

- **The master key.** The demo makes one in memory. A real system needs a key service such as AWS KMS or HashiCorp Vault,
  because whoever holds the master key can open every vault.
- **The running program.** Data is readable in memory while it is being used.
- **Cutting lines off the end of the audit log.** Edits are caught, but removing the newest lines is not. The usual fix is to
  copy the latest seal to a separate system.
- **People and roles.** There is one access key per lender, with no user accounts, roles, key rotation or rate limits.
- **Backups.** Deleting a data key only works if no backup of it exists.
