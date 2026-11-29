CREATE TABLE IF NOT EXISTS entry_edits (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    entry_id VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    actor VARCHAR(128) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
    action ENUM('draft', 'submitted', 'approved', 'rejected', 'published') NOT NULL,
    source_version CHAR(64) CHARACTER SET ascii NOT NULL,
    before_values JSON NOT NULL,
    after_values JSON NOT NULL,
    note TEXT NOT NULL,
    git_commit CHAR(40) CHARACTER SET ascii DEFAULT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    INDEX history (entry_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS entry_edit_heads (
    entry_id VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL PRIMARY KEY,
    latest_id BIGINT UNSIGNED DEFAULT NULL,
    FOREIGN KEY (latest_id) REFERENCES entry_edits(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
