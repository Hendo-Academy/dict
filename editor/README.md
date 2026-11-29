# Browser editing on Malpan

The editor uses cPanel Directory Privacy on the existing review directory and a dedicated MariaDB database. The database keeps every saved draft, submission, decision, and publication record. GitHub keeps the master JSON.

## Set up on cPanel

1. Create a MariaDB database and dedicated user. Import [schema.sql](schema.sql) into that database through phpMyAdmin. The running application uses SELECT, INSERT, and UPDATE.
2. Deploy the repository with the existing cPanel Git deployment. It builds the JSON field index in the account home directory at `~/.malpan-editor/base.json`, outside `public_html`.
3. Use [config.example.json](config.example.json) as a template for `~/.malpan-editor/config.json`. Give the file mode 600. Add the exact Directory Privacy usernames to the editor and approver lists. Approvers can also edit. PHP 8 or newer with PDO MySQL is required. Keep the database configuration and backups outside the web root.
4. Open the existing viewer with an editor login and open **Edit entry**. Confirm approvers can also see **Download approved edits**. Check that the endpoint requires sign-in and that a reviewer outside the role lists still has the reader and browser notes.

## Review and publish

Open an entry next to its scan. **Save draft** records a version in MariaDB. **Submit for approval** sends it for review. Approvers can open **Pending edits**, approve a submission, or return it with a note. **Edit history** shows previous readings, new readings, the reviewer login, the time, and the note. The first editor covers existing headwords, text spans, inline Syriac, and abbreviation expansions. Make structural changes in the JSON such as adding a variant or resolving a gap on a Git branch.

When ready, download the approved batch and apply it in a local branch:

    git switch -c corrections/review-batch
    python3 tools/editor.py apply ~/Downloads/malpan-approved-edits.json
    git diff -- transcription/pages
    python3 tools/dictionary.py check

Commit the JSON changes and open a pull request. The importer stops before writing any JSON files if a saved entry differs from its source version or the resulting JSON fails validation.

After merging and deploying, use **Record GitHub publication** in the entry editor. The server checks that the approved readings appear in the deployed transcription before recording the deployment commit. A later correction starts a fresh draft and retains the earlier history. If a GitHub edit changes a source entry first, compare the prior revision in Edit history and start a new draft from the current transcription.

Keep database backups in the hosting account's normal backup system. The Git deployment replaces the reader and its JSON field index independently of the database.
