<?php
declare(strict_types=1);

ini_set('display_errors', '0');

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');

function respond(int $status, array $body): void
{
    http_response_code($status);
    echo json_encode($body, JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR);
    exit;
}

function abortRequest(int $status, string $message): void
{
    throw new DomainException($message, $status);
}

function readJson(string $file): array
{
    return json_decode(file_get_contents($file), true, 64, JSON_THROW_ON_ERROR);
}

function run(PDO $db, string $sql, array $params = []): PDOStatement
{
    $statement = $db->prepare($sql);
    $statement->execute($params);
    return $statement;
}

function decodeEdit(array $row): array
{
    return [
        'id' => (string) $row['id'],
        'actor' => $row['actor'],
        'action' => $row['action'],
        'version' => $row['source_version'],
        'before' => (object) json_decode($row['before_values'], true, 64, JSON_THROW_ON_ERROR),
        'after' => (object) json_decode($row['after_values'], true, 64, JSON_THROW_ON_ERROR),
        'note' => $row['note'],
        'commit' => $row['git_commit'],
        'created' => str_replace(' ', 'T', $row['created_at']) . 'Z',
    ];
}

function baseline(array $entry): array
{
    return array_column($entry['fields'], 'value', 'key');
}

function changes(array $before, array $after): array
{
    return array_filter($after, static fn($value, $key) => $value !== ($before[$key] ?? null),
        ARRAY_FILTER_USE_BOTH);
}

function currentEdit(PDO $db, string $entry): ?array
{
    $row = run($db, 'SELECT e.* FROM entry_edit_heads h JOIN entry_edits e ON e.id = h.latest_id
        WHERE h.entry_id = ?', [$entry])->fetch();
    return $row ? decodeEdit($row) : null;
}

function matchedPublication(?array $edit, array $entry): bool
{
    if (($edit['action'] ?? '') !== 'approved' || $edit['version'] === $entry['version']) {
        return false;
    }
    $updates = changes((array) $edit['before'], (array) $edit['after']);
    $current = baseline($entry);
    foreach ($updates as $key => $value) {
        if (($current[$key] ?? '') !== $value) {
            return false;
        }
    }
    return (bool) $updates;
}

function approvedBatch(PDO $db, array $index): array
{
    $rows = run($db, "SELECT e.* FROM entry_edit_heads h JOIN entry_edits e ON e.id = h.latest_id
        WHERE e.action = 'approved' ORDER BY e.entry_id");
    $edits = [];
    foreach ($rows as $row) {
        $entry = $row['entry_id'];
        $edit = decodeEdit($row);
        $updates = changes((array) $edit['before'], (array) $edit['after']);
        if ($updates && ($index['entries'][$entry]['version'] ?? '') === $edit['version']) {
            $edits[] = [
                'entry' => $entry,
                'version' => $edit['version'],
                'revision' => $edit['id'],
                'values' => $updates,
            ];
        }
    }
    return ['schema' => 1, 'edits' => $edits];
}

function checkValue($value, int $limit): string
{
    if (!is_string($value) || strlen($value) > $limit || !preg_match('//u', $value)
        || preg_match('/[\x00-\x08\x0B-\x1F\x7F\x{061C}\x{200E}\x{200F}\x{202A}-\x{202E}\x{2066}-\x{2069}\x{FFFD}]/u', $value)) {
        abortRequest(422, 'Enter valid Unicode text within the field limit.');
    }
    if (class_exists('Normalizer') && !Normalizer::isNormalized($value, Normalizer::FORM_C)) {
        abortRequest(422, 'The text must use normalized Unicode (NFC).');
    }
    return $value;
}

function saveEdit(PDO $db, string $id, array $entry, string $revision, string $actor,
    bool $approver, array $body): void
{
    $action = $body['action'] ?? null;
    if (!in_array($action, ['draft', 'submitted', 'approved', 'rejected', 'published'], true)) {
        abortRequest(422, 'Unknown edit action.');
    }
    if (in_array($action, ['approved', 'rejected', 'published'], true) && !$approver) {
        abortRequest(403, 'Only an approver can take that action.');
    }
    $note = checkValue($body['note'] ?? '', 4000);

    $db->beginTransaction();
    try {
        run($db, 'INSERT INTO entry_edit_heads (entry_id) VALUES (?)
            ON DUPLICATE KEY UPDATE entry_id = VALUES(entry_id)', [$id]);
        run($db, 'SELECT latest_id FROM entry_edit_heads WHERE entry_id = ? FOR UPDATE', [$id]);
        $last = currentEdit($db, $id);
        if (($body['latest'] ?? null) !== ($last['id'] ?? '0') || ($body['version'] ?? null) !== $entry['version']) {
            abortRequest(409, 'This entry has changed. Reload before saving.');
        }
        $state = ($last['version'] ?? '') === $entry['version'] ? $last['action'] : null;
        $base = baseline($entry);
        $commit = null;
        if ($action === 'published') {
            if (!matchedPublication($last, $entry)) {
                abortRequest(409, 'The deployed transcription does not contain this approved correction.');
            }
            $version = $last['version'];
            $before = (array) $last['before'];
            $after = (array) $last['after'];
            $commit = $revision;
        } elseif ($action === 'approved' || $action === 'rejected') {
            if ($state !== 'submitted') {
                abortRequest(409, 'Only a submitted correction on the current transcription can be reviewed.');
            }
            $version = $entry['version'];
            $before = (array) $last['before'];
            $after = (array) $last['after'];
        } else {
            $awaitingPublication = $state === 'approved' && changes((array) $last['before'], (array) $last['after']);
            if ($state === 'submitted' || $awaitingPublication || matchedPublication($last, $entry)) {
                abortRequest(409, 'Finish reviewing or recording the current correction first.');
            }
            if (!isset($body['values']) || !is_array($body['values']) || array_diff_key($body['values'], $base)) {
                abortRequest(422, 'Some submitted fields are unknown.');
            }
            $version = $entry['version'];
            $before = $base;
            $after = $base;
            foreach ($body['values'] as $key => $value) {
                $after[$key] = checkValue($value, 8000);
                if (str_starts_with($key, 'headword.') && !preg_match('/[\x{0710}-\x{072F}]/u', $value)) {
                    abortRequest(422, 'A headword must contain Syriac letters.');
                }
                if (str_starts_with($key, 'expansion.') && trim($value) === '') {
                    abortRequest(422, 'An abbreviation expansion must contain text.');
                }
            }
            if ($action === 'submitted' && !changes($before, $after) && trim($note) === '') {
                abortRequest(422, 'Change the transcription or add a note before submitting.');
            }
            if ($action === 'draft' && $state === 'draft'
                && (array) $last['after'] === $after && $last['note'] === $note) {
                $db->commit();
                return;
            }
        }
        run($db, 'INSERT INTO entry_edits
            (entry_id, actor, action, source_version, before_values, after_values, note, git_commit)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)', [
                $id, $actor, $action, $version,
                json_encode((object) $before, JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR),
                json_encode((object) $after, JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR),
                $note, $commit,
            ]);
        run($db, 'UPDATE entry_edit_heads SET latest_id = ? WHERE entry_id = ?', [$db->lastInsertId(), $id]);
        $db->commit();
    } finally {
        if ($db->inTransaction()) {
            $db->rollBack();
        }
    }
}

try {
    $actor = $_SERVER['REMOTE_USER'] ?? $_SERVER['REDIRECT_REMOTE_USER'] ?? '';
    if ($actor === '' || strlen($actor) > 128) {
        abortRequest(401, 'Sign in with your individual reviewer account.');
    }
    $dataDir = getenv('MALPAN_EDITOR_DIR') ?: dirname(__DIR__, 2) . '/.malpan-editor';
    if (!is_file($dataDir . '/config.json') || !is_file($dataDir . '/base.json')) {
        abortRequest(503, 'Browser editing is not configured.');
    }
    $config = readJson($dataDir . '/config.json');
    $approver = in_array($actor, $config['approvers'] ?? [], true);
    if (!$approver && !in_array($actor, $config['editors'] ?? [], true)) {
        abortRequest(403, 'Your reviewer account does not have editing access.');
    }
    $method = $_SERVER['REQUEST_METHOD'] ?? 'GET';
    if (!in_array($method, ['GET', 'POST'], true)) {
        abortRequest(405, 'Use GET or POST.');
    }
    $db = new PDO($config['dsn'], $config['user'], $config['password'], [
        PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
        PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
        PDO::ATTR_EMULATE_PREPARES => false,
    ]);
    $db->exec("SET time_zone = '+00:00'");
    $id = $_GET['entry'] ?? null;
    if ($method === 'GET' && $id === null && !isset($_GET['export']) && !isset($_GET['queue'])) {
        run($db, 'SELECT latest_id FROM entry_edit_heads LIMIT 0');
        respond(200, ['approver' => $approver]);
    }
    $index = readJson($dataDir . '/base.json');

    if ($method === 'GET' && isset($_GET['queue'])) {
        if (!$approver) {
            abortRequest(403, 'Only an approver can open the approval queue.');
        }
        $queue = [];
        $rows = run($db, "SELECT e.entry_id, e.actor, e.source_version
            FROM entry_edit_heads h JOIN entry_edits e ON e.id = h.latest_id
            WHERE e.action = 'submitted' ORDER BY e.id");
        for ($row = $rows->fetch(); $row; $row = $rows->fetch()) {
            $source = $index['entries'][$row['entry_id']] ?? null;
            if ($source) {
                $queue[] = ['entry' => $row['entry_id'], 'page' => $source['page'],
                    'actor' => $row['actor'], 'stale' => $row['source_version'] !== $source['version']];
            }
        }
        respond(200, ['queue' => $queue]);
    }
    if ($method === 'GET' && isset($_GET['export'])) {
        if (!$approver) {
            abortRequest(403, 'Only an approver can export corrections.');
        }
        header('Content-Disposition: attachment; filename="malpan-approved-edits.json"');
        respond(200, approvedBatch($db, $index));
    }
    if (!is_string($id) || !preg_match('/^p[0-9]{3}(?:-[lr])?-[0-9]{3,}$/D', $id)
        || !isset($index['entries'][$id])) {
        abortRequest(404, 'This entry could not be found.');
    }
    $entry = $index['entries'][$id];
    if ($method === 'POST') {
        if (($_SERVER['HTTP_X_MALPAN_EDIT'] ?? '') !== '1'
            || trim(explode(';', $_SERVER['CONTENT_TYPE'] ?? '', 2)[0]) !== 'application/json') {
            abortRequest(403, 'An editor request must come from this site.');
        }
        $payload = file_get_contents('php://input', false, null, 0, 65537);
        if (strlen($payload) > 65536) {
            abortRequest(413, 'The edit is too large.');
        }
        $body = json_decode($payload, true, 64, JSON_THROW_ON_ERROR);
        if (!is_array($body)) {
            abortRequest(400, 'Expected an edit object.');
        }
        saveEdit($db, $id, $entry, $index['revision'], $actor, $approver, $body);
    }
    $history = run($db, 'SELECT * FROM entry_edits WHERE entry_id = ? ORDER BY id DESC', [$id])
        ->fetchAll();
    $history = array_map('decodeEdit', $history);
    respond(200, [
        'entry' => $entry,
        'history' => $history,
        'approver' => $approver,
        'publicationReady' => matchedPublication($history[0] ?? null, $entry),
    ]);
} catch (DomainException $error) {
    respond($error->getCode(), ['error' => $error->getMessage()]);
} catch (JsonException $error) {
    error_log('Malpan editor: invalid JSON (' . $error->getCode() . ')');
    respond(400, ['error' => 'The editor could not read the request or saved data.']);
} catch (Throwable $error) {
    // Database driver errors may include connection details.
    error_log('Malpan editor: ' . get_class($error) . ' (' . $error->getCode() . ')');
    respond(503, ['error' => 'The editor is temporarily unavailable.']);
}
